package com.event.contract.coordinator;

import com.event.contract.coordination.CoordinationMode;
import java.time.Duration;

public record CoordinationSettings(CoordinationMode activeMode, Duration reviewTimeout, int maxRevisions) {
    public CoordinationSettings {
        if (maxRevisions < 1 || reviewTimeout.isNegative() || reviewTimeout.isZero()) {
            throw new IllegalArgumentException("maxRevisions and reviewTimeout must be positive");
        }
    }
}
