"""Replay the authored cases through Kafka, Schema Registry and the running coordinator.

The coordinator stores the verdict of all three configurations for the same input, so results are paired.
Start only the broker, registry, database and coordinator, with a short REVIEW_TIMEOUT (see README).
"""

import argparse
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from pathlib import Path

from confluent_kafka import Producer
from confluent_kafka.schema_registry import Schema, SchemaRegistryClient
from contract_agents.contracts import AvroCodec, OutEvent, schema_text

from .pilot import MODES, ROOT, load_cases, score, summarise, write_csv

CONTRACTS = ROOT / "contracts"


def plan_event(plan_id: str, task: str, revision: int) -> OutEvent:
    value = {
        "eventId": plan_id, "source": "agent://planner", "schemaVersion": 1, "taskId": task,
        "planRevision": revision, "causationId": "study", "goal": "study fixture", "steps": ["none"], "context": {},
        "rationale": "study fixture", "modelId": "none", "promptVersion": "fixture", "decisionMode": "SCRIPTED",
        "occurredAt": int(time.time() * 1000),
    }  # fmt: skip
    return OutEvent("task.plan", task, "task.plan.v1", value)


def publish_case(case: dict, codec: AvroCodec, registry: SchemaRegistryClient, producer: Producer) -> str:
    """Gives every run its own task and event IDs while preserving the relations the case is about."""
    run = uuid.uuid4().hex[:12]
    task = f"study-{run}"
    ids = {"plan-T1-r2": f"{task}-r2", "plan-T1-r1": f"{task}-r1", "T1": task}
    events = [plan_event(ids["plan-T1-r1"], task, 1), plan_event(ids["plan-T1-r2"], task, 2)]
    for review in case["reviews"]:
        value = {k: ids.get(v, v) if isinstance(v, str) else v for k, v in review.items()}
        value["eventId"] = f"{task}-{review['agentRole']}"
        if "decision" not in value:
            invalid = Schema(schema_text(CONTRACTS, "task.review.invalid-missing-decision"), "AVRO")
            if registry.test_compatibility("task.review-value", invalid):
                raise RuntimeError("registry accepted a schema that drops a required field; check compatibility mode")
            continue  # structurally rejected before publication, so the coordinator never receives it
        version = min(review["schemaVersion"], 3) if review["schemaVersion"] != 9 else 1
        events.append(OutEvent("task.review", task, f"task.review.v{version}", value))
    for event in events:
        producer.produce(event.topic, key=event.key, value=codec.encode(event))
        # Plans must be known first: this replay targets contract meaning, not arrival order.
        if producer.flush(30):
            raise RuntimeError("event was not acknowledged")
    return task


def http_verdicts(base: str, api_key: str) -> Callable[[str], list[dict]]:
    def fetch(task: str) -> list[dict]:
        request = urllib.request.Request(f"{base}/api/workflows/{task}", headers={"X-API-Key": api_key})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.load(response)["verdicts"]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            raise

    return fetch


def replay(codec, registry, producer, fetch, timeout: float, repeats: int = 1) -> list[dict]:
    pending = [
        (c, n, publish_case(c, codec, registry, producer)) for n in range(repeats) for c in load_cases()["cases"]
    ]
    rows, deadline = [], time.monotonic() + timeout
    for case, repeat, task in pending:
        found: dict[str, dict] = {}
        while time.monotonic() < deadline and len(found) < len(MODES):
            found = {v["mode"]: v for v in fetch(task) if v["planRevision"] == 2}
            if len(found) < len(MODES):
                time.sleep(0.5)
        for mode in MODES:
            verdict = found.get(mode)
            observed = "" if verdict is None else "allow" if verdict["outcome"] == "ALLOWED" else "hold"
            rows.append(
                {
                    "case": case["id"],
                    "repeat": repeat,
                    "configuration": mode,
                    "oracle": case["oracle"],
                    "observed": observed,
                    "result": score(case["oracle"], observed) if observed else "indeterminate",
                    "outcome": verdict["outcome"] if verdict else "",
                    "reasons": ";".join(verdict["reasons"]) if verdict else "",
                    "evaluation_nanos": verdict["evaluationNanos"] if verdict else "",
                }  # fmt: skip
            )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap", default="localhost:9092")
    parser.add_argument("--registry", default="http://localhost:8081")
    parser.add_argument("--coordinator", default="http://localhost:8080")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    registry = SchemaRegistryClient({"url": args.registry})
    producer = Producer({"bootstrap.servers": args.bootstrap, "enable.idempotence": True})
    fetch = http_verdicts(args.coordinator, os.environ["API_KEY"])
    rows = replay(AvroCodec(registry, CONTRACTS), registry, producer, fetch, args.timeout, args.repeats)
    write_csv(Path("study/results/live_verdicts.csv"), rows)
    for mode, counts in summarise(rows).items():
        print(mode, dict(counts))


if __name__ == "__main__":
    main()
