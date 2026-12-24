"""Summaries that keep missing evidence visible. Reads the manifest and the human annotations."""

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

OUTCOMES = {"structural_incompatible", "accepted_preserved", "accepted_violated", "indeterminate"}


def conditional_violation(outcomes: list[str]) -> dict:
    """q-hat from section 7, with bounds that assume every indeterminate case went one way or the other."""
    unknown = set(outcomes) - OUTCOMES
    if unknown:
        raise ValueError(f"unknown outcomes: {sorted(unknown)}")
    n = Counter(outcomes)
    violated, preserved, missing = n["accepted_violated"], n["accepted_preserved"], n["indeterminate"]
    known, everything = violated + preserved, violated + preserved + missing
    return {
        "q_hat": violated / known if known else None,
        "low": violated / everything if everything else None,
        "high": (violated + missing) / everything if everything else None,
        **{o: n[o] for o in sorted(OUTCOMES)},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("study/results/manifest.csv"))
    parser.add_argument("--annotations", type=Path, default=Path("study/annotations.csv"))
    args = parser.parse_args()
    if args.manifest.exists():
        with args.manifest.open() as f:
            rows = list(csv.DictReader(f))
        if any(r["smoke_test"] == "True" for r in rows):
            print("WARNING: smoke-test rows present. These are not study observations.")
        table: dict = defaultdict(Counter)
        for r in rows:
            table[(r["stratum"], r["repository"])][(r["change_class"], f"WIRE={r['wire']}")] += 1
        for (stratum, repository), counts in sorted(table.items()):
            print(f"\n{stratum}: {repository}")
            for key, count in counts.most_common():
                print(f"  {count:4} {' '.join(key)}")
    with args.annotations.open() as f:
        labels = list(csv.DictReader(f))
    if not labels:
        print("\nNo annotations yet: RQ2 results are pending.")
        return
    by_repository = defaultdict(list)
    for row in labels:
        by_repository[row["repository"]].append(row["outcome"])
    for repository, outcomes in sorted(by_repository.items()):
        print(repository, conditional_violation(outcomes))


if __name__ == "__main__":
    main()
