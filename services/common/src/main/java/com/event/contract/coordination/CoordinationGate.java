package com.event.contract.coordination;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeSet;

/**
 * Deterministic implementation of the paper's {@code Proceed(p, Q)} predicate.
 *
 * <p>Pure function: no clock, no I/O and no model call. Agent output reaches it only as typed events,
 * so generated text can never bypass it.
 */
public final class CoordinationGate {
    private final List<String> requiredRoles;
    private final double minConfidence;
    private final Map<String, String> authorizedSources;

    /** @param authorizedSources role to the only publisher identity accepted for that role */
    public CoordinationGate(
            List<String> requiredRoles, double minConfidence, Map<String, String> authorizedSources) {
        if (requiredRoles.isEmpty() || !authorizedSources.keySet().containsAll(requiredRoles)) {
            throw new IllegalArgumentException("Every required role needs an authorized source");
        }
        this.requiredRoles = List.copyOf(requiredRoles);
        this.minConfidence = minConfidence;
        this.authorizedSources = Map.copyOf(authorizedSources);
    }

    /**
     * @param events reviews in arrival order, exactly as written
     * @param deadlineReached when true, missing evidence becomes HELD instead of PENDING
     */
    public Verdict evaluate(
            CoordinationMode mode, PlanRef plan, List<Map<String, Object>> events, boolean deadlineReached) {
        var reasons = new TreeSet<String>();
        var inputs = new ArrayList<String>();
        var adapters = new TreeSet<String>();
        var byRole = new LinkedHashMap<String, NormalizedReview>();
        boolean conflict = false;

        for (Map<String, Object> event : events) {
            inputs.add(String.valueOf(event.get("eventId")));
            try {
                NormalizedReview review = mode == CoordinationMode.SHAPE_ONLY
                        ? ReviewReader.legacy(event) : ReviewReader.versionAware(event);
                if (mode == CoordinationMode.VERSION_AND_LINEAGE) {
                    requireLineage(plan, review);
                }
                if (!"none".equals(review.adapter())) {
                    adapters.add(review.adapter());
                }
                NormalizedReview previous = byRole.put(review.role(), review);
                if (mode == CoordinationMode.VERSION_AND_LINEAGE && previous != null
                        && previous.decision() != review.decision()) {
                    conflict = true;
                }
            } catch (ReviewRejected e) {
                reasons.add(e.reason());
            }
        }
        if (conflict) {
            // Two different answers for the same plan and role: hold, whatever order they arrived in.
            reasons.add("CONFLICTING_DUPLICATE");
            return new Verdict(Outcome.HELD, List.copyOf(reasons), inputs, List.copyOf(adapters));
        }
        for (String role : requiredRoles) {
            if (!byRole.containsKey(role)) {
                reasons.add("MISSING_REVIEW:" + role);
            }
        }
        if (!byRole.keySet().containsAll(requiredRoles)) {
            Outcome outcome = deadlineReached ? Outcome.HELD : Outcome.PENDING;
            return new Verdict(outcome, List.copyOf(reasons), inputs, List.copyOf(adapters));
        }
        Outcome outcome = Outcome.ALLOWED;
        for (String role : requiredRoles) {
            NormalizedReview review = byRole.get(role);
            Outcome step = switch (review.decision()) {
                case APPROVE -> review.confidence() >= minConfidence ? Outcome.ALLOWED : Outcome.HELD;
                case ABSTAIN -> Outcome.HELD;
                case DENY, REVISE -> Outcome.REVISION_REQUIRED;
            };
            if (step == Outcome.HELD) {
                reasons.add((review.decision() == Decision.ABSTAIN ? "ABSTAINED:" : "LOW_CONFIDENCE:") + role);
            } else if (step == Outcome.REVISION_REQUIRED) {
                reasons.add(review.decision() + ":" + role);
            }
            // A denial outranks a hold: the planner can act on it.
            if (step.ordinal() > outcome.ordinal()) {
                outcome = step;
            }
        }
        return new Verdict(outcome, List.copyOf(reasons), inputs, List.copyOf(adapters));
    }

    private void requireLineage(PlanRef plan, NormalizedReview review) throws ReviewRejected {
        if (!plan.taskId().equals(review.taskId())) {
            throw new ReviewRejected("WRONG_TASK");
        }
        if (plan.revision() != review.planRevision()) {
            throw new ReviewRejected("WRONG_REVISION");
        }
        if (!plan.eventId().equals(review.causationId())) {
            throw new ReviewRejected("WRONG_CAUSATION");
        }
        if (!review.source().equals(authorizedSources.get(review.role()))) {
            throw new ReviewRejected("UNAUTHORIZED_SOURCE");
        }
    }
}
