"""Extract first-parent contract revisions with immutable commit and blob identifiers."""

import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

from . import checkers

FIELDS = [
    "manifest_id", "repository", "stratum", "path", "commit", "parent", "committed_at", "status",
    "old_blob", "new_blob", "change_class", "wire", "wire_json", "file", "rules", "smoke_test",
]  # fmt: skip


def git(repo: Path, *args: str, binary: bool = False):
    result = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    return result.stdout if binary else result.stdout.decode("utf-8", "replace").strip()


def clone(url: str, target: Path) -> None:
    if not url.startswith("https://"):
        raise ValueError("only https repositories are supported")
    if target.exists():
        git(target, "fetch", "--quiet", "origin")
    else:
        subprocess.run(["git", "clone", "--quiet", "--no-checkout", "--", url, str(target)], check=True)


def blob(repo: Path, commit: str | None, path: str) -> str | None:
    if commit is None:
        return None
    line = git(repo, "ls-tree", commit, "--", path)
    return line.split()[2] if line else None


def without_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"(?<!:)//[^\n]*", "", text)).strip()


def classify(repo: Path, old: str | None, new: str | None) -> str:
    if old is None:
        return "ADDED"
    if new is None:
        return "REMOVED"
    before, after = (git(repo, "cat-file", "blob", b) for b in (old, new))
    # Documentation can redefine meaning without touching structure, so these stay in the sample.
    return "COMMENT_ONLY" if without_comments(before) == without_comments(after) else "STRUCTURAL"


def export(repo: Path, commit: str, root: str, target: Path) -> Path:
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(git(repo, "archive", commit, "--", root, binary=True))) as archive:
        archive.extractall(target, filter="data")
    return target / root


def keep_import_closure(root: Path, path: str) -> None:
    """Drop unrelated protos: a broken sibling file must not make this contract unbuildable."""
    keep, queue = set(), [path]
    while queue:
        name = queue.pop()
        if name in keep or not (root / name).exists():
            continue
        keep.add(name)
        queue += re.findall(r'^\s*import\s+(?:public\s+|weak\s+)?"([^"]+)"', (root / name).read_text(), re.M)
    for file in root.rglob("*.proto"):
        if str(file.relative_to(root)) not in keep:
            file.unlink()


def mine(entry: dict, work: Path, smoke_test: bool, limit: int | None) -> list[dict]:
    repo = work / "repos" / entry["id"]
    clone(entry["url"], repo)
    ref = entry["ref"]
    head = git(repo, "rev-parse", ref if re.fullmatch(r"[0-9a-f]{40}", ref) else f"origin/{ref}")
    rows = []
    for path in entry["paths"]:
        log = git(repo, "log", "--first-parent", "-m", "--format=%H %P|%cI", head, "--", path)
        commits = [line for line in log.splitlines() if line]
        for line in commits[:limit]:
            shas, committed_at = line.split("|")
            commit, *parents = shas.split()
            parent = parents[0] if parents else None
            old, new = blob(repo, parent, path), blob(repo, commit, path)
            if old == new:
                continue
            change = classify(repo, old, new)
            verdicts = {p: checkers.Verdict("NOT_APPLICABLE", []) for p in ("WIRE", "WIRE_JSON", "FILE")}
            if change in ("STRUCTURAL", "COMMENT_ONLY") and path.endswith(".proto"):
                before = export(repo, parent, entry["root"], work / "old")
                after = export(repo, commit, entry["root"], work / "new")
                relative = str(Path(path).relative_to(entry["root"]))
                keep_import_closure(before, relative)
                keep_import_closure(after, relative)
                verdicts = {p: checkers.buf_breaking(before, after, relative, p) for p in verdicts}
            identity = f"{entry['url']}|{path}|{commit}"
            rows.append(
                {
                    "manifest_id": hashlib.sha256(identity.encode()).hexdigest()[:16],
                    "repository": entry["url"],
                    "stratum": entry["stratum"],
                    "path": path,
                    "commit": commit,
                    "parent": parent or "",
                    "committed_at": committed_at,
                    "status": "added" if old is None else "removed" if new is None else "modified",
                    "old_blob": old or "",
                    "new_blob": new or "",
                    "change_class": change,
                    "wire": verdicts["WIRE"].status,
                    "wire_json": verdicts["WIRE_JSON"].status,
                    "file": verdicts["FILE"].status,
                    "rules": ";".join(sorted({r for v in verdicts.values() for r in v.rules})),
                    "smoke_test": smoke_test,
                }
            )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("study/results/manifest.csv"))
    parser.add_argument("--smoke-test", action="store_true", help="allow an unfrozen corpus; rows are marked")
    parser.add_argument("--limit", type=int, help="newest revisions per path (smoke tests only)")
    args = parser.parse_args()
    corpus = json.loads(args.corpus.read_text())
    if not corpus["frozen"] and not args.smoke_test:
        parser.error("corpus is not frozen; review it first or pass --smoke-test")
    if args.limit and not args.smoke_test:
        parser.error("--limit would bias a study sample; it is only allowed with --smoke-test")
    rows = [row for entry in corpus["repositories"] for row in mine(entry, args.work, args.smoke_test, args.limit)]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} revisions -> {args.out}")


if __name__ == "__main__":
    main()
