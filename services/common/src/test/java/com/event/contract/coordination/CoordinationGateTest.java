package com.event.contract.coordination;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class CoordinationGateTest {
    private static final PlanRef PLAN = new PlanRef("plan-T1-r2", "T1", 2);
    private final CoordinationGate gate = new CoordinationGate(List.of("risk", "policy"), 0.70,
            Map.of("risk", "agent://risk-review", "policy", "agent://policy-review"));

    @Test
    void fixtureCountsMatchTheTableInThePaper() throws Exception {
        JsonNode root;
        try (var in = getClass().getResourceAsStream("/fixtures/handoff_cases.json")) {
            root = new ObjectMapper().readTree(in);
        }
        var expected = Map.of(
                CoordinationMode.SHAPE_ONLY, List.of(4, 5, 1),
                CoordinationMode.VERSION_ADAPTER, List.of(7, 3, 0),
                CoordinationMode.VERSION_AND_LINEAGE, List.of(10, 0, 0));
        for (var mode : CoordinationMode.values()) {
            int correct = 0;
            int falseAllow = 0;
            int falseHold = 0;
            for (JsonNode test : root.get("cases")) {
                var events = new ArrayList<Map<String, Object>>();
                for (JsonNode review : test.get("reviews")) {
                    @SuppressWarnings("unchecked")
                    Map<String, Object> event = new ObjectMapper().convertValue(review, Map.class);
                    events.add(event);
                }
                boolean allowed = gate.evaluate(mode, PLAN, events, true).outcome() == Outcome.ALLOWED;
                boolean shouldAllow = "allow".equals(test.get("oracle").asText());
                correct += allowed == shouldAllow ? 1 : 0;
                falseAllow += allowed && !shouldAllow ? 1 : 0;
                falseHold += !allowed && shouldAllow ? 1 : 0;
            }
            assertEquals(expected.get(mode), List.of(correct, falseAllow, falseHold), mode.name());
        }
    }

    @Test
    void missingRoleIsPendingUntilTheDeadlineAndThenHeld() {
        var events = List.of(review("risk", "r1", "approve"));
        assertEquals(Outcome.PENDING, strict(events, false).outcome());
        Verdict late = strict(events, true);
        assertEquals(Outcome.HELD, late.outcome());
        assertEquals(List.of("MISSING_REVIEW:policy"), late.reasons());
    }

    @Test
    void conflictingDuplicatesHoldInEitherOrder() {
        var yes = review("risk", "r1", "approve");
        var no = review("risk", "r2", "deny");
        var policy = review("policy", "p1", "approve");
        assertEquals(Outcome.HELD, strict(List.of(yes, no, policy), false).outcome());
        assertEquals(Outcome.HELD, strict(List.of(no, yes, policy), false).outcome());
    }

    @Test
    void publisherMustBeAuthorizedForItsRole() {
        var forged = review("risk", "r1", "approve");
        forged.put("source", "agent://policy-review");
        Verdict verdict = strict(List.of(forged, review("policy", "p1", "approve")), true);
        assertEquals(Outcome.HELD, verdict.outcome());
        assertTrue(verdict.reasons().contains("UNAUTHORIZED_SOURCE"));
    }

    @Test
    void denialAsksForRevisionAndOutranksAbstention() {
        assertEquals(Outcome.REVISION_REQUIRED,
                strict(List.of(review("risk", "r1", "abstain"), review("policy", "p1", "deny")), false).outcome());
    }

    private Verdict strict(List<Map<String, Object>> events, boolean deadline) {
        return gate.evaluate(CoordinationMode.VERSION_AND_LINEAGE, PLAN, events, deadline);
    }

    private static Map<String, Object> review(String role, String id, String decision) {
        var event = new HashMap<String, Object>();
        event.put("eventId", id);
        event.put("source", "agent://" + role + "-review");
        event.put("schemaVersion", 1);
        event.put("taskId", "T1");
        event.put("planRevision", 2);
        event.put("causationId", "plan-T1-r2");
        event.put("agentRole", role);
        event.put("decision", decision);
        event.put("confidence", 0.9);
        return event;
    }
}
