"""In-repo manifest append (F19–F21). Lock + chain check via manifest.append_record.
Restricted record_types and typeless restricted entries, and AUDITOR_* records, are routed
through guards.gate.guarded_append (validated before they land)."""
from __future__ import annotations
import json
from pathlib import Path
from .manifest import ROOT, MANIFEST, GuardError, append_record, sha
from .types import RECORD_TYPES, AUDITOR_TYPES, is_effectively_restricted, is_type
import os, datetime


MAN = MANIFEST


def mtime(p):
    return datetime.datetime.fromtimestamp(os.stat(p).st_mtime).astimezone().isoformat(timespec="seconds")


def fentry(rel):
    p = Path(rel) if str(rel).startswith("/") else ROOT / rel
    return {"sha256": sha(p), "mtime": mtime(p)}


def _needs_guard(rec: dict) -> bool:
    rt = rec.get("record_type") or ""
    e = str(rec.get("entry", ""))
    if rt in AUDITOR_TYPES or e.startswith("AUDITOR"):
        return True
    if is_effectively_restricted(rec) or is_type(rec, "AUDITOR_PHASE1_OK") or is_type(rec, "AUDITOR_FREEZE_OK"):
        return True
    return False


def append(rec, manifest=None, root=None, prefix="", ledger=None):
    """Append one record. Restricted / AUDITOR records go through guarded_append.
    Optional manifest/root/prefix/ledger are for tests; production calls omit them.
    Returns (n_lines_before, manifest_hash, line_sha256, ts) — same contract as the old helper."""
    rt0 = rec.get("record_type")
    if rt0 is not None and rt0 not in RECORD_TYPES:      # B9: free-text / unknown record_type strings are refused
        raise GuardError(f"unknown record_type {rt0!r}; allowed: {sorted(RECORD_TYPES)}")
    man = Path(manifest) if manifest else MANIFEST
    rt = Path(root) if root else ROOT
    if _needs_guard(rec):
        from .gate import guarded_append
        kw = dict(manifest=man, root=rt, prefix=prefix)
        if ledger is not None:
            kw["ledger"] = ledger
        n, h, line_sha = guarded_append(rec, **kw)
        line = man.read_bytes().splitlines()[n - 1]
        ts = json.loads(line).get("ts")
        return n - 1, h, line_sha, ts
    n, h, line_sha = append_record(man, rec, genesis_ok=not man.exists() or man.stat().st_size == 0)
    line = man.read_bytes().splitlines()[n - 1]
    ts = json.loads(line).get("ts")
    return n - 1, h, line_sha, ts
