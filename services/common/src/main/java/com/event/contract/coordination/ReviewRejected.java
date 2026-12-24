package com.event.contract.coordination;

/** The event cannot be used as evidence. {@link #reason()} is a stable machine-readable code. */
public final class ReviewRejected extends Exception {
    private static final long serialVersionUID = 1L;
    private final String reason;

    public ReviewRejected(String reason) {
        super(reason, null, false, false);
        this.reason = reason;
    }

    public String reason() {
        return reason;
    }
}
