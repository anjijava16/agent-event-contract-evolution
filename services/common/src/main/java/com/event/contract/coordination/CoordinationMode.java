package com.event.contract.coordination;

/** The three configurations compared in the paper. */
public enum CoordinationMode {
    /** Required fields and types only, read with the original v1 meaning. */
    SHAPE_ONLY,
    /** Shape plus per-version normalisation of decision and confidence. */
    VERSION_ADAPTER,
    /** Version adaptation plus the task / revision / causation / publisher join. */
    VERSION_AND_LINEAGE
}
