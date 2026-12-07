"""Run-time manifest-vs-disk verifier for v6.3 (addendum C, C8). Read-only.
Checks prereg-registry/MANIFEST.jsonl: hash chain (prev_line_sha256), each line's manifest_hash, and that every file
listed (latest record for that path wins; a path named in a later record's "retired" map is dropped) has the
recorded sha256 on disk. Combined-digest keys "<dir>/cb_*.csv (combined digest...)" are checked for any <dir>. Exit code 1 on any mismatch.
  python3 src/verify_manifest_v63.py [--require-code-frozen]"""
from __future__ import annotations
import hashlib, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "prereg-registry" / "MANIFEST.jsonl"
DIGEST_SUFFIX = "/cb_*.csv (combined digest: sha256 of sorted 'name  sha256' lines)"
UNIVERSE_KEY = "history/universe" + DIGEST_SUFFIX     # r2 key (live dir; retired by the r3 DATA SNAPSHOT record)
RUN_CODE = ["src/data_v63.py", "src/signals_v63.py", "src/strategy_v63.py", "src/run_v63.py", "src/verify_manifest_v63.py"]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def universe_digest(d="history/universe"):
    fs = sorted((ROOT / d).glob("cb_*.csv"))
    return len(fs), hashlib.sha256("".join(f"{f.name}  {sha(f)}\n" for f in fs).encode()).hexdigest()


def records(path=MANIFEST):
    lines = Path(path).read_bytes().splitlines()
    return lines, [json.loads(l) for l in lines]


def verify(require_code_frozen=False, path=MANIFEST, check_files=True, ignore=()):
    """ignore: paths whose disk hash is not compared (tests use it for the code set being re-recorded; never the runner)."""
    errs = []
    try:
        lines, recs = records(path)
    except Exception as e:
        return False, f"MANIFEST unreadable: {e}"
    files = {}
    for i, (l, r) in enumerate(zip(lines, recs)):
        exp_prev = hashlib.sha256(lines[i - 1]).hexdigest() if i else "GENESIS"
        if r.get("prev_line_sha256") != exp_prev:
            errs.append(f"line {i}: prev_line_sha256 mismatch")
        body = {k: v for k, v in r.items() if k != "manifest_hash"}
        if hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() != r.get("manifest_hash"):
            errs.append(f"line {i}: manifest_hash mismatch")
        for k, v in (r.get("files") or {}).items():
            files[k] = v
        for k in (r.get("retired") or {}):        # r3: a later record may retire a path (no longer an input; not verified)
            files.pop(k, None)
    if check_files:
        for k, v in sorted(files.items()):
            if k in ignore:
                continue
            if k.endswith(DIGEST_SUFFIX):
                n, d = universe_digest(k[: -len(DIGEST_SUFFIX)])
                if d != v["sha256"] or n != v.get("n_files", n):
                    errs.append(f"{k}: digest mismatch (n={n})")
                continue
            p = Path(k) if k.startswith("/") else ROOT / k
            if not p.exists():
                errs.append(f"{k}: missing on disk")
            elif sha(p) != v["sha256"]:
                errs.append(f"{k}: sha256 mismatch (disk {sha(p)[:12]} vs manifest {v['sha256'][:12]})")
    if require_code_frozen:
        cf = [r for r in recs if str(r.get("entry", "")).startswith("CODE FROZEN")]
        if not cf:
            errs.append("no CODE FROZEN record")
        else:
            missing = [c for c in RUN_CODE if c not in cf[-1].get("files", {})]
            if missing:
                errs.append(f"CODE FROZEN record lacks {missing}")
    ok = not errs
    msg = (f"MANIFEST OK: {len(recs)} records, {len(files)} file entries verified against disk" if ok
           else "MANIFEST MISMATCH:\n  " + "\n  ".join(errs))
    return ok, msg


def frozen(path=MANIFEST):
    """The prereg FROZEN record (entry starting 'FROZEN'), or None."""
    _, recs = records(path)
    fr = [r for r in recs if str(r.get("entry", "")).startswith("FROZEN")]
    return fr[-1] if fr else None


if __name__ == "__main__":
    ok, msg = verify(require_code_frozen="--require-code-frozen" in sys.argv)
    print(msg)
    sys.exit(0 if ok else 1)
