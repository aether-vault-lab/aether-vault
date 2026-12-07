"""Manifest/ledger chain helpers shared by the guards. Every path is a parameter so tests use temp files."""
from __future__ import annotations
import datetime, fcntl, hashlib, json, os, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "prereg-registry" / "MANIFEST.jsonl"
HEX64 = re.compile(r"^[0-9a-f]{64}$")


class GuardError(RuntimeError):
    pass


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def raw_lines(path) -> list:
    return [l for l in Path(path).read_bytes().splitlines() if l.strip()]


def records(path) -> list:
    return [json.loads(l) for l in raw_lines(path)]


def body_hash(rec: dict, key: str) -> str:
    return sha_bytes(json.dumps({k: v for k, v in rec.items() if k != key}, sort_keys=True).encode())


def verify_chain(path, hash_key="manifest_hash") -> list:
    """Chain-only check (prev link + own hash per line); returns a list of error strings. File content vs disk is NOT checked here."""
    errs = []
    try:
        lines = raw_lines(path)
        recs = [json.loads(l) for l in lines]
    except Exception as e:
        return [f"unreadable: {e}"]
    for i, (l, r) in enumerate(zip(lines, recs)):
        if r.get("prev_line_sha256") != (sha_bytes(lines[i - 1]) if i else "GENESIS"):
            errs.append(f"line {i + 1}: prev_line_sha256 mismatch")
        if body_hash(r, hash_key) != r.get(hash_key):
            errs.append(f"line {i + 1}: {hash_key} mismatch")
    return errs


def append_record(path, rec: dict, hash_key="manifest_hash", genesis_ok=False) -> tuple:
    """Same format as quant-notes/manifest_append.py: prev_line_sha256, ts, hash over sorted JSON; chmod 644 -> append -> 444.
    Chain is verified first; an exclusive lock serialises writers. Returns (new_line_number, hash, line_sha256)."""
    p = Path(path)
    with open(p, "rb") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        errs = verify_chain(p, hash_key)
        if errs:
            raise GuardError("refusing to append to a broken chain: " + "; ".join(errs[:3]))
        lines = raw_lines(p)
        if not lines and not genesis_ok:
            raise GuardError("empty chain")
        rec = dict(rec, prev_line_sha256=sha_bytes(lines[-1]) if lines else "GENESIS",
                   ts=datetime.datetime.now().astimezone().isoformat(timespec="seconds"))
        rec[hash_key] = body_hash(rec, hash_key)
        line = json.dumps(rec, sort_keys=True).encode()
        os.chmod(p, 0o644)
        try:
            with open(p, "ab") as f:
                f.write(line + b"\n")
        finally:
            os.chmod(p, 0o444)
        return len(lines) + 1, rec[hash_key], sha_bytes(line)


def find(recs, pattern):
    """Indices of records whose entry matches the regex (re.search)."""
    rx = re.compile(pattern)
    return [i for i, r in enumerate(recs) if rx.search(str(r.get("entry", "")))]


def rel(p, root=ROOT) -> str:
    p = Path(p)
    try:
        return str(p.resolve().relative_to(Path(root).resolve()))
    except ValueError:
        return str(p)
