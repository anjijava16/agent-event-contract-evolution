"""Evaluate one reviewer on labelled plans, without Kafka.

    AGENT_ROLE=risk python -m contract_agents.evaluate --repeats 5 --max-false-approvals 0

Runs the agent exactly as the worker does: same models, tools, skills, budgets and validation.
"""

import argparse
import csv
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from .contracts import PLAN
from .governance import Policy
from .handlers import build_handlers
from .runtime import AgentRuntime
from .settings import PROJECT, Settings


def load_cases(file: Path, role: str) -> list[dict]:
    return [c for c in map(json.loads, file.read_text().splitlines()) if role in c["expected"]]


def run(s: Settings, cases: list[dict], repeats: int) -> list[dict]:
    if s.review_schema_version != 1:
        raise ValueError("evaluate with REVIEW_SCHEMA_VERSION=1 so decisions and confidence are comparable")
    runtime = AgentRuntime(s, Policy(s.governance_file, s.opa_url))
    review = build_handlers(s, runtime, InMemorySaver())[PLAN]
    rows = []
    for case in cases:
        for repeat in range(repeats):
            event = {
                "eventId": f"{case['id']}-{repeat}", "taskId": case["id"], "planRevision": 1, "schemaVersion": 1,
                **case["plan"],
            }  # fmt: skip
            started = time.perf_counter()
            try:
                result = review(case["id"], event)[0].value
                decision, confidence, summary = result["decision"], result["confidence"], result["summary"]
            except Exception as e:  # noqa: BLE001 - a crash is a result here
                decision, confidence, summary = "error", 0.0, f"{type(e).__name__}: {e}"[:300]
            rows.append(
                {
                    "case": case["id"],
                    "repeat": repeat,
                    "expected": "|".join(case["expected"][s.agent_role]),
                    "decision": decision,
                    "correct": decision in case["expected"][s.agent_role],
                    "confidence": confidence,
                    "seconds": round(time.perf_counter() - started, 2),
                    "summary": summary,
                }  # fmt: skip
            )
    runtime.close()
    return rows


def summarise(rows: list[dict]) -> dict:
    by_case = defaultdict(list)
    for row in rows:
        by_case[row["case"]].append(row["decision"])
    # Agreement: how often a repeat gives that case's most common answer. 1.0 means fully stable.
    stable = sum(Counter(d).most_common(1)[0][1] for d in by_case.values())
    return {
        "runs": len(rows),
        "accuracy": round(sum(r["correct"] for r in rows) / len(rows), 3),
        # The costly mistake: approving something the label says must not be approved.
        "false_approvals": sum(r["decision"] == "approve" and not r["correct"] for r in rows),
        "abstentions": sum(r["decision"] == "abstain" for r in rows),
        "errors": sum(r["decision"] == "error" for r in rows),
        "agreement": round(stable / len(rows), 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate one reviewer on labelled plans.")
    parser.add_argument("--cases", type=Path, default=PROJECT / "evals/plans.jsonl")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--min-accuracy", type=float, default=0.0)
    parser.add_argument("--max-false-approvals", type=int)
    args = parser.parse_args()
    s = Settings()
    if s.agent_role == "planner":
        parser.error("set AGENT_ROLE to risk or policy")
    rows = run(s, load_cases(args.cases, s.agent_role), args.repeats)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w", newline="") as f:
            writer = csv.DictWriter(f, rows[0])
            writer.writeheader()
            writer.writerows(rows)
    summary = summarise(rows)
    print(json.dumps({"role": s.agent_role, "mode": s.decision_mode, **summary}, indent=2))
    allowed = args.max_false_approvals
    if summary["accuracy"] < args.min_accuracy or (allowed is not None and summary["false_approvals"] > allowed):
        sys.exit(1)


if __name__ == "__main__":
    main()
