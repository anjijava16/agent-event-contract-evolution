package com.event.contract.coordination;

/** Identity of the plan a review must be bound to: e_p, t and r in the paper. */
public record PlanRef(String eventId, String taskId, int revision) {}
