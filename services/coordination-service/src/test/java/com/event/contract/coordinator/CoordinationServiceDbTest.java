package com.event.contract.coordinator;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.event.contract.AvroContracts;
import com.event.contract.coordination.CoordinationGate;
import com.event.contract.coordination.CoordinationMode;
import com.event.contract.outbox.OutboxStore;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import org.apache.avro.generic.GenericData;
import org.apache.avro.generic.GenericRecord;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.transaction.support.TransactionTemplate;

/** Runs against a disposable PostgreSQL database. Set TEST_DB_URL to enable. */
@EnabledIfEnvironmentVariable(named = "TEST_DB_URL", matches = "jdbc:.+")
class CoordinationServiceDbTest {
    private JdbcTemplate jdbc;
    private CoordinationService service;
    private CoordinationService later;

    @BeforeEach
    void setUp() throws Exception {
        var dataSource = new DriverManagerDataSource(System.getenv("TEST_DB_URL"));
        jdbc = new JdbcTemplate(dataSource);
        jdbc.execute("DROP SCHEMA public CASCADE");
        jdbc.execute("CREATE SCHEMA public");
        try (var in = getClass().getResourceAsStream("/db/migration/V1__coordination.sql")) {
            jdbc.execute(new String(in.readAllBytes(), StandardCharsets.UTF_8));
        }
        var tx = new TransactionTemplate(new DataSourceTransactionManager(dataSource));
        service = service(tx, Clock.systemUTC());
        later = service(tx, Clock.fixed(Instant.now().plusSeconds(3600), ZoneOffset.UTC));
    }

    private CoordinationService service(TransactionTemplate tx, Clock clock) {
        var gate = new CoordinationGate(List.of("risk", "policy"), 0.70,
                Map.of("risk", "agent://risk-review", "policy", "agent://policy-review"));
        return new CoordinationService(jdbc, tx, new OutboxStore(jdbc), gate,
                new CoordinationSettings(CoordinationMode.VERSION_AND_LINEAGE, Duration.ofMinutes(5), 3), clock);
    }

    @Test
    void reviewsMayArriveBeforeThePlanAndRedeliveryIsHarmless() {
        service.onReview("T1", review("risk", "p1", 1, "approve"));
        service.onReview("T1", review("policy", "p1", 1, "approve"));
        assertEquals(0, outcomes().size());
        service.onPlan("T1", plan("p1", 1), "trace-1");
        service.onPlan("T1", plan("p1", 1), "trace-1");
        service.onReview("T1", review("risk", "p1", 1, "approve"));
        assertEquals(List.of("ALLOWED"), outcomes());
        assertEquals("trace-1", jdbc.queryForObject("SELECT traceparent FROM outbox", String.class));
        assertEquals(3, service.verdicts("T1").size());
    }

    @Test
    void concurrentReviewsProduceExactlyOneOutcome() {
        for (int i = 0; i < 20; i++) {
            String task = "C" + i;
            service.onPlan(task, plan(task, "p-" + task, 1), null);
            CompletableFuture.allOf(
                    CompletableFuture.runAsync(() -> service.onReview(task, review(task, "risk", "p-" + task, 1, "approve"))),
                    CompletableFuture.runAsync(() -> service.onReview(task, review(task, "policy", "p-" + task, 1, "approve"))))
                    .join();
        }
        assertEquals(20, outcomes().size());
        assertTrue(outcomes().stream().allMatch("ALLOWED"::equals));
    }

    @Test
    void approvalOfASupersededPlanOnlyFoolsTheWeakerConfigurations() {
        service.onPlan("T1", plan("p1", 1), null);
        service.onPlan("T1", plan("p2", 2), null);
        service.onReview("T1", review("risk", "p1", 1, "approve"));
        service.onReview("T1", review("policy", "p2", 2, "approve"));
        assertEquals(0, outcomes().size());
        assertEquals(1, later.closeExpired());
        assertEquals(List.of("HELD"), outcomes());
        var byMode = new java.util.HashMap<String, String>();
        service.verdicts("T1").forEach(v -> byMode.put(v.mode(), v.outcome()));
        assertEquals(Map.of("SHAPE_ONLY", "ALLOWED", "VERSION_ADAPTER", "ALLOWED", "VERSION_AND_LINEAGE", "HELD"), byMode);
        assertEquals(0, later.closeExpired());
    }

    @Test
    void denialRequestsRevisionUntilTheLimit() {
        for (int revision = 1; revision <= 3; revision++) {
            service.onPlan("T1", plan("p" + revision, revision), null);
            service.onReview("T1", review("risk", "p" + revision, revision, "deny"));
            service.onReview("T1", review("policy", "p" + revision, revision, "approve"));
        }
        assertEquals(List.of("REVISION_REQUIRED", "REVISION_REQUIRED", "HELD"), outcomes());
    }

    private List<String> outcomes() {
        return jdbc.query("SELECT payload FROM outbox ORDER BY id", (rs, n) ->
                AvroContracts.decode(AvroContracts.schema("task.outcome.v1"), rs.getBytes(1)).get("outcome").toString());
    }

    private static GenericRecord plan(String eventId, int revision) {
        return plan("T1", eventId, revision);
    }

    private static GenericRecord plan(String task, String eventId, int revision) {
        var event = common("task.plan.v1", eventId, "agent://planner", task, revision, "request-1");
        event.put("goal", "goal");
        event.put("steps", List.of("step"));
        event.put("context", Map.of());
        event.put("rationale", "because");
        return event;
    }

    private static GenericRecord review(String role, String planId, int revision, String decision) {
        return review("T1", role, planId, revision, decision);
    }

    private static GenericRecord review(String task, String role, String planId, int revision, String decision) {
        var event = common("task.review.v1", role + "-" + planId, "agent://" + role + "-review", task, revision, planId);
        event.put("agentRole", role);
        event.put("decision", decision);
        event.put("confidence", 0.9);
        event.put("summary", "s");
        return event;
    }

    private static GenericRecord common(
            String contract, String id, String source, String task, int revision, String causation) {
        var event = new GenericData.Record(AvroContracts.schema(contract));
        event.put("eventId", id);
        event.put("source", source);
        event.put("schemaVersion", 1);
        event.put("taskId", task);
        event.put("planRevision", revision);
        event.put("causationId", causation);
        event.put("modelId", "none");
        event.put("promptVersion", "test");
        event.put("decisionMode", "SCRIPTED");
        event.put("occurredAt", 0L);
        return event;
    }
}
