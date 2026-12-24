package com.event.contract;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import org.apache.avro.SchemaCompatibility;
import org.apache.avro.SchemaCompatibility.SchemaCompatibilityType;
import org.junit.jupiter.api.Test;

class AvroContractsTest {
    private static SchemaCompatibilityType check(String reader, String writer) {
        return SchemaCompatibility.checkReaderWriterCompatibility(
                AvroContracts.schema(reader), AvroContracts.schema(writer)).getType();
    }

    /** The premise of the study: a structural checker sees nothing wrong with the semantic changes. */
    @Test
    void releasedReviewVersionsAreFullyAvroCompatible() {
        var versions = List.of("task.review.v1", "task.review.v2", "task.review.v3");
        for (String reader : versions) {
            for (String writer : versions) {
                assertEquals(SchemaCompatibilityType.COMPATIBLE, check(reader, writer), reader + " <- " + writer);
            }
        }
    }

    @Test
    void droppingARequiredFieldIsStructurallyIncompatible() {
        assertEquals(SchemaCompatibilityType.INCOMPATIBLE,
                check("task.review.v1", "task.review.invalid-missing-decision"));
    }
}
