package com.event.contract;

public final class Topics {
    public static final String REQUESTS = "task.requests";
    public static final String PLAN = "task.plan";
    public static final String REVIEW = "task.review";
    public static final String OUTCOME = "task.outcome";

    private Topics() {}

    public static String deadLetter(String topic) {
        return topic + ".dlq";
    }
}
