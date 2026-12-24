package com.event.contract.coordination;

import java.util.Locale;
import java.util.Map;

/** Turns a raw review event into a {@link NormalizedReview}, with or without version awareness. */
final class ReviewReader {
    private static final Map<String, Decision> V1 = Map.of(
            "approve", Decision.APPROVE, "deny", Decision.DENY,
            "revise", Decision.REVISE, "abstain", Decision.ABSTAIN);
    private static final Map<String, Decision> V3 = Map.of(
            "approved", Decision.APPROVE, "rejected", Decision.DENY,
            "revision_requested", Decision.REVISE, "abstained", Decision.ABSTAIN);

    private ReviewReader() {}

    /** What an un-upgraded v1 consumer does: any version is read with v1 meaning. */
    static NormalizedReview legacy(Map<String, Object> event) throws ReviewRejected {
        // An unknown word is not an approval to a legacy reader, so it falls through to ABSTAIN.
        Decision decision = V1.getOrDefault(text(event, "decision"), Decision.ABSTAIN);
        return build(event, decision, number(event, "confidence"), "none");
    }

    static NormalizedReview versionAware(Map<String, Object> event) throws ReviewRejected {
        int version = integer(event, "schemaVersion");
        Map<String, Decision> vocabulary;
        double scale;
        switch (version) {
            case 1 -> { vocabulary = V1; scale = 1.0; }
            case 2 -> { vocabulary = V1; scale = 100.0; }
            case 3 -> { vocabulary = V3; scale = 100.0; }
            default -> throw new ReviewRejected("UNSUPPORTED_SCHEMA_VERSION");
        }
        Decision decision = vocabulary.get(text(event, "decision").toLowerCase(Locale.ROOT));
        if (decision == null) {
            throw new ReviewRejected("UNKNOWN_DECISION_VALUE");
        }
        double confidence = number(event, "confidence") / scale;
        if (!(confidence >= 0.0 && confidence <= 1.0)) {
            throw new ReviewRejected("CONFIDENCE_OUT_OF_RANGE");
        }
        return build(event, decision, confidence, "task.review.v" + version);
    }

    private static NormalizedReview build(
            Map<String, Object> event, Decision decision, double confidence, String adapter)
            throws ReviewRejected {
        return new NormalizedReview(
                text(event, "eventId"), text(event, "source"), text(event, "taskId"),
                integer(event, "planRevision"), text(event, "causationId"), text(event, "agentRole"),
                decision, confidence, adapter);
    }

    private static String text(Map<String, Object> event, String field) throws ReviewRejected {
        if (event.get(field) instanceof String value && !value.isBlank()) {
            return value;
        }
        throw new ReviewRejected("SHAPE_INVALID:" + field);
    }

    private static int integer(Map<String, Object> event, String field) throws ReviewRejected {
        if (event.get(field) instanceof Integer value) {
            return value;
        }
        throw new ReviewRejected("SHAPE_INVALID:" + field);
    }

    private static double number(Map<String, Object> event, String field) throws ReviewRejected {
        if (event.get(field) instanceof Number value && Double.isFinite(value.doubleValue())) {
            return value.doubleValue();
        }
        throw new ReviewRejected("SHAPE_INVALID:" + field);
    }
}
