package com.event.contract.coordination;

import java.util.List;

public record Verdict(
        Outcome outcome, List<String> reasons, List<String> inputEventIds, List<String> appliedAdapters) {
    public Verdict {
        reasons = List.copyOf(reasons);
        inputEventIds = List.copyOf(inputEventIds);
        appliedAdapters = List.copyOf(appliedAdapters);
    }
}
