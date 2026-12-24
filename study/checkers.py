"""Native structural checkers. Each verdict is specific to one tool, profile and direction."""

import io
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import NamedTuple

import fastavro


class Verdict(NamedTuple):
    status: str  # COMPATIBLE | INCOMPATIBLE | INDETERMINATE | NOT_APPLICABLE
    rules: list[str]


def buf_breaking(old: Path, new: Path, path: str, profile: str) -> Verdict:
    """profile: FILE (generated source), WIRE_JSON (binary and JSON) or WIRE (binary only)."""
    buf = os.environ.get("BUF") or shutil.which("buf")
    if not buf:
        return Verdict("INDETERMINATE", ["BUF_NOT_INSTALLED"])
    config = json.dumps({"version": "v2", "breaking": {"use": [profile]}})
    command = [buf, "breaking", str(new), "--against", str(old), "--config", config, "--against-config", config]
    command += ["--error-format", "json"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return Verdict("INDETERMINATE", ["TIMEOUT"])
    if result.returncode == 0:
        return Verdict("COMPATIBLE", [])
    try:
        findings = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        rules = sorted({f["type"] for f in findings if f.get("path", "").endswith(path)})
        everywhere = {f["type"] for f in findings}
    except (ValueError, KeyError):
        rules, everywhere = [], set()
    # A tree that does not build says nothing about compatibility.
    if result.returncode != 100 or not everywhere or "COMPILE" in everywhere:
        remote = "remote" in result.stderr
        return Verdict("INDETERMINATE", ["DEPENDENCY_UNAVAILABLE" if remote else "BUILD_FAILED"])
    return Verdict("INCOMPATIBLE", rules) if rules else Verdict("COMPATIBLE", [])


def avro_resolves(writer: dict, reader: dict, value: dict) -> dict | None:
    """Actual Avro resolution of one value; None when the reader cannot decode it."""
    buffer = io.BytesIO()
    fastavro.schemaless_writer(buffer, writer, value)
    buffer.seek(0)
    try:
        return fastavro.schemaless_reader(buffer, writer, reader)
    except (fastavro.read.SchemaResolutionError, KeyError):
        return None
