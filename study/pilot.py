"""Reference model of the three configurations, run over the authored handoff cases.

Written separately from the Java coordinator on purpose. The two must agree with each other and are both
judged against oracle labels that neither of them computes.
"""

import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parents[1]
MODES = ("SHAPE_ONLY", "VERSION_ADAPTER", "VERSION_AND_LINEAGE")
REQUIRED = {
    "eventId": str, "source": str, "schemaVersion": int, "taskId": str, "planRevision": int,
    "causationId": str, "agentRole": str, "decision": str, "confidence": float,
}  # fmt: skip
APPROVALS = {1: ("approve", 1), 2: ("approve", 100), 3: ("approved", 100)}


def load_cases() -> dict:
    return json.loads((ROOT / "contracts/fixtures/handoff_cases.json").read_text())


def approves(review: dict, mode: str, plan: dict, threshold: float) -> bool:
    if any(not isinstance(review.get(name), kind) for name, kind in REQUIRED.items()):
        return False
    version = 1 if mode == "SHAPE_ONLY" else review["schemaVersion"]
    if version not in APPROVALS:
        return False
    word, scale = APPROVALS[version]
    if review["decision"] != word or review["confidence"] / scale < threshold:
        return False
    if mode != "VERSION_AND_LINEAGE":
        return True
    return (review["taskId"], review["planRevision"], review["causationId"]) == (
        plan["taskId"],
        plan["planRevision"],
        plan["eventId"],
    ) and review["source"] == f"agent://{review['agentRole']}-review"


def decide(case: dict, mode: str, fixture: dict) -> str:
    roles = {r["agentRole"] for r in case["reviews"] if approves(r, mode, fixture["plan"], fixture["minConfidence"])}
    return "allow" if roles >= set(fixture["requiredRoles"]) else "hold"


def score(oracle: str, observed: str) -> str:
    return "correct" if oracle == observed else f"false_{observed}"


def run() -> list[dict]:
    fixture = load_cases()
    return [
        {"case": c["id"], "configuration": m, "oracle": c["oracle"], "observed": d, "result": score(c["oracle"], d)}
        for m in MODES
        for c in fixture["cases"]
        for d in [decide(c, m, fixture)]
    ]


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0])
        writer.writeheader()
        writer.writerows(rows)


def summarise(rows: list[dict]) -> dict[str, Counter]:
    summary = {m: Counter() for m in MODES}
    for row in rows:
        summary[row["configuration"]][row["result"]] += 1
    return summary


if __name__ == "__main__":
    traces = run()
    write_csv(ROOT / "study/results/pilot_traces.csv", traces)
    for name, counts in summarise(traces).items():
        print(
            f"{name:22} correct={counts['correct']} "
            f"false_allow={counts['false_allow']} false_hold={counts['false_hold']}"
        )
