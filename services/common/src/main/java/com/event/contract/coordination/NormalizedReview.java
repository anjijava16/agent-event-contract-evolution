package com.event.contract.coordination;

/** A review after shape checking and, depending on the mode, version adaptation. */
public record NormalizedReview(
        String eventId,
        String source,
        String taskId,
        int planRevision,
        String causationId,
        String role,
        Decision decision,
        double confidence,
        String adapter) {}
