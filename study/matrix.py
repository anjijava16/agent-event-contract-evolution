"""Mixed-version matrix: every review writer version against every reader version.

Structure is tested by real Avro resolution. Behaviour is tested by letting a reader that only knows its own
version act on the decoded value, then comparing with what the writer meant.
"""

import itertools
import json
from collections import Counter

from .checkers import avro_resolves
from .pilot import APPROVALS, ROOT, write_csv

THRESHOLD = 0.70
WORDS = {"approve": "approved", "deny": "rejected", "revise": "revision_requested", "abstain": "abstained"}


def schema(version: int) -> dict:
    return json.loads((ROOT / f"contracts/avro/task.review.v{version}.avsc").read_text())


def emit(version: int, decision: str, confidence: float) -> dict:
    return {
        "eventId": "e", "source": "agent://risk-review", "schemaVersion": version, "taskId": "T", "planRevision": 1,
        "causationId": "p", "agentRole": "risk", "decision": WORDS[decision] if version == 3 else decision,
        "confidence": confidence * APPROVALS[version][1], "summary": "s", "modelId": "none", "promptVersion": "m",
        "decisionMode": "SCRIPTED", "occurredAt": 0,
    }  # fmt: skip


def run() -> list[dict]:
    rows = []
    inputs = list(itertools.product(WORDS, (0.0, 0.005, 0.35, 0.69, 0.70, 0.95, 1.0)))
    for writer, reader in itertools.product(APPROVALS, repeat=2):
        outcomes: Counter = Counter()
        for decision, confidence in inputs:
            decoded = avro_resolves(schema(writer), schema(reader), emit(writer, decision, confidence))
            if decoded is None:
                outcomes["structural_incompatible"] += 1
                continue
            word, scale = APPROVALS[reader]
            acts = decoded["decision"] == word and decoded["confidence"] / scale >= THRESHOLD - 1e-9
            intended = decision == "approve" and confidence >= THRESHOLD
            outcomes["preserved" if acts == intended else "false_allow" if acts else "false_hold"] += 1
        violated = outcomes["false_allow"] + outcomes["false_hold"]
        accepted = violated + outcomes["preserved"]
        rows.append(
            {
                "writer": writer,
                "reader": reader,
                "exposure": "control" if writer == reader else "forward" if writer > reader else "backward",
                "tested": len(inputs),
                "structural_incompatible": outcomes["structural_incompatible"],
                "preserved": outcomes["preserved"],
                "false_allow": outcomes["false_allow"],
                "false_hold": outcomes["false_hold"],
                "q_hat": round(violated / accepted, 4) if accepted else "",
            }  # fmt: skip
        )
    return rows


if __name__ == "__main__":
    result = run()
    write_csv(ROOT / "study/results/version_matrix.csv", result)
    for r in result:
        print(r)
