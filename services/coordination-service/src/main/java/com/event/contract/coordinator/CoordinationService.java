package com.event.contract.coordinator;

import com.event.contract.AvroContracts;
import com.event.contract.Topics;
import com.event.contract.coordination.CoordinationGate;
import com.event.contract.coordination.CoordinationMode;
import com.event.contract.coordination.Outcome;
import com.event.contract.coordination.PlanRef;
import com.event.contract.coordination.Verdict;
import com.event.contract.outbox.OutboxStore;
import java.nio.charset.StandardCharsets;
import java.sql.Timestamp;
import java.time.Clock;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.apache.avro.Schema;
import org.apache.avro.generic.GenericData;
import org.apache.avro.generic.GenericRecord;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Durable join of a plan with its reviews.
 *
 * <p>State change, verdict and outgoing event commit together. The workflow row is locked first, so
 * two reviews arriving on different instances cannot both miss each other.
 */
public class CoordinationService {
    static final String SOURCE = "service://coordinator";

    private record Current(PlanRef plan, String traceparent) {}

    public record StoredVerdict(int planRevision, String planEventId, String mode, String outcome, boolean active,
            List<String> reasons, List<String> inputEventIds, long evaluationNanos, Instant decidedAt) {}

    private final JdbcTemplate jdbc;
    private final TransactionTemplate tx;
    private final OutboxStore outbox;
    private final CoordinationGate gate;
    private final CoordinationSettings settings;
    private final Clock clock;

    public CoordinationService(JdbcTemplate jdbc, TransactionTemplate tx, OutboxStore outbox,
            CoordinationGate gate, CoordinationSettings settings, Clock clock) {
        this.jdbc = jdbc;
        this.tx = tx;
        this.outbox = outbox;
        this.gate = gate;
        this.settings = settings;
        this.clock = clock;
    }

    public void onPlan(String joinKey, GenericRecord event, String traceparent) {
        Map<String, Object> plan = AvroContracts.toMap(event);
        int version = (Integer) plan.get("schemaVersion");
        if (version != 1) {
            throw new IllegalArgumentException("Unsupported plan version " + version);
        }
        if (!joinKey.equals(plan.get("taskId"))) {
            throw new IllegalArgumentException("Plan taskId does not match its record key");
        }
        int revision = (Integer) plan.get("planRevision");
        tx.execute(status -> {
            lock(joinKey);
            // Older or repeated revisions change nothing; the first plan of a revision wins.
            int updated = jdbc.update("UPDATE workflow SET plan_event_id = ?, plan_revision = ?, goal = ?,"
                            + " status = 'AWAITING_REVIEWS', deadline = ?, finalized = false, traceparent = ?,"
                            + " updated_at = now() WHERE join_key = ? AND coalesce(plan_revision, 0) < ?",
                    plan.get("eventId"), revision, plan.get("goal"),
                    Timestamp.from(clock.instant().plus(settings.reviewTimeout())), traceparent, joinKey, revision);
            if (updated == 1) {
                evaluate(joinKey, false);
            }
            return null;
        });
    }

    public void onReview(String joinKey, GenericRecord event) {
        Object source = event.hasField("source") ? event.get("source") : null;
        Object eventId = event.hasField("eventId") ? event.get("eventId") : null;
        if (source == null || eventId == null) {
            throw new IllegalArgumentException("Review has no identity");
        }
        tx.execute(status -> {
            lock(joinKey);
            int inserted = jdbc.update("INSERT INTO review_inbox(source, event_id, join_key, writer_schema, payload)"
                            + " VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
                    source.toString(), eventId.toString(), joinKey, event.getSchema().toString(),
                    AvroContracts.encode(event));
            if (inserted == 1) {
                evaluate(joinKey, false);
            }
            return null;
        });
    }

    /** Bounded waiting: plans past their deadline are decided with whatever evidence exists. */
    public int closeExpired() {
        List<String> expired = jdbc.queryForList(
                "SELECT join_key FROM workflow WHERE NOT finalized AND deadline < ? ORDER BY deadline LIMIT 200",
                String.class, Timestamp.from(clock.instant()));
        for (String joinKey : expired) {
            tx.execute(status -> {
                lock(joinKey);
                // A newer plan may have moved the deadline between the scan and the lock.
                Boolean due = jdbc.queryForObject("SELECT NOT finalized AND deadline < ? FROM workflow WHERE join_key = ?",
                        Boolean.class, Timestamp.from(clock.instant()), joinKey);
                if (Boolean.TRUE.equals(due)) {
                    evaluate(joinKey, true);
                }
                return null;
            });
        }
        return expired.size();
    }

    public List<StoredVerdict> verdicts(String joinKey) {
        return jdbc.query("SELECT plan_revision, plan_event_id, mode, outcome, active, reasons, input_event_ids,"
                        + " evaluation_nanos, decided_at FROM verdict WHERE join_key = ? ORDER BY plan_revision, mode",
                (rs, n) -> new StoredVerdict(rs.getInt(1), rs.getString(2), rs.getString(3), rs.getString(4),
                        rs.getBoolean(5), split(rs.getString(6)), split(rs.getString(7)), rs.getLong(8),
                        rs.getTimestamp(9).toInstant()), joinKey);
    }

    public List<Map<String, Object>> workflow(String joinKey) {
        return jdbc.queryForList("SELECT join_key AS \"taskId\", goal, plan_revision AS \"planRevision\", status,"
                + " deadline::text AS deadline FROM workflow WHERE join_key = ?", joinKey);
    }

    private void lock(String joinKey) {
        jdbc.update("INSERT INTO workflow(join_key) VALUES (?) ON CONFLICT DO NOTHING", joinKey);
        jdbc.queryForObject("SELECT join_key FROM workflow WHERE join_key = ? FOR UPDATE", String.class, joinKey);
    }

    private void evaluate(String joinKey, boolean deadlineReached) {
        List<Current> found = jdbc.query("SELECT plan_event_id, plan_revision, traceparent FROM workflow"
                        + " WHERE join_key = ? AND plan_event_id IS NOT NULL",
                (rs, n) -> new Current(new PlanRef(rs.getString(1), joinKey, rs.getInt(2)), rs.getString(3)), joinKey);
        if (found.isEmpty()) {
            return;
        }
        Current current = found.get(0);
        PlanRef plan = current.plan();
        List<Map<String, Object>> events = jdbc.query(
                "SELECT writer_schema, payload FROM review_inbox WHERE join_key = ? ORDER BY seq",
                (rs, n) -> AvroContracts.toMap(AvroContracts.decode(
                        new Schema.Parser().parse(rs.getString(1)), rs.getBytes(2))), joinKey);
        List<String> decided = jdbc.queryForList(
                "SELECT mode FROM verdict WHERE plan_event_id = ?", String.class, plan.eventId());
        int open = 0;
        for (CoordinationMode mode : CoordinationMode.values()) {
            if (decided.contains(mode.name())) {
                continue;
            }
            long start = System.nanoTime();
            Verdict verdict = gate.evaluate(mode, plan, events, deadlineReached);
            long nanos = System.nanoTime() - start;
            if (verdict.outcome() == Outcome.PENDING) {
                open++;
                continue;
            }
            store(plan, mode, limitRevisions(plan, verdict), nanos, current.traceparent());
        }
        if (open == 0) {
            jdbc.update("UPDATE workflow SET finalized = true, updated_at = now() WHERE join_key = ?", joinKey);
        }
    }

    private Verdict limitRevisions(PlanRef plan, Verdict verdict) {
        if (verdict.outcome() != Outcome.REVISION_REQUIRED || plan.revision() < settings.maxRevisions()) {
            return verdict;
        }
        var reasons = new ArrayList<>(verdict.reasons());
        reasons.add("REVISION_LIMIT");
        return new Verdict(Outcome.HELD, reasons, verdict.inputEventIds(), verdict.appliedAdapters());
    }

    private void store(PlanRef plan, CoordinationMode mode, Verdict verdict, long nanos, String traceparent) {
        boolean active = mode == settings.activeMode();
        jdbc.update("INSERT INTO verdict(plan_event_id, mode, join_key, plan_revision, outcome, active, reasons,"
                        + " input_event_ids, applied_adapters, evaluation_nanos) VALUES (?,?,?,?,?,?,?,?,?,?)",
                plan.eventId(), mode.name(), plan.taskId(), plan.revision(), verdict.outcome().name(), active,
                String.join(",", verdict.reasons()), String.join(",", verdict.inputEventIds()),
                String.join(",", verdict.appliedAdapters()), nanos);
        if (!active) {
            return;
        }
        jdbc.update("UPDATE workflow SET status = ?, updated_at = now() WHERE join_key = ?",
                verdict.outcome().name(), plan.taskId());
        var event = new GenericData.Record(AvroContracts.schema("task.outcome.v1"));
        event.put("eventId", UUID.nameUUIDFromBytes(
                ("outcome|" + plan.eventId()).getBytes(StandardCharsets.UTF_8)).toString());
        event.put("source", SOURCE);
        event.put("schemaVersion", 1);
        event.put("taskId", plan.taskId());
        event.put("planRevision", plan.revision());
        event.put("causationId", plan.eventId());
        event.put("outcome", verdict.outcome().name());
        event.put("coordinationMode", mode.name());
        event.put("reasons", verdict.reasons());
        event.put("inputEventIds", verdict.inputEventIds());
        event.put("appliedAdapters", verdict.appliedAdapters());
        event.put("occurredAt", clock.millis());
        outbox.append(Topics.OUTCOME, plan.taskId(), "task.outcome.v1", event, traceparent);
    }

    private static List<String> split(String value) {
        return value.isEmpty() ? List.of() : List.of(value.split(","));
    }
}
