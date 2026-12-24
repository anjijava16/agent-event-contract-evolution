package com.event.contract.coordination;

public enum Outcome {
    /** Not enough evidence yet. Never published. */
    PENDING,
    ALLOWED,
    HELD,
    REVISION_REQUIRED
}
