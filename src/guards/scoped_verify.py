"""Scoped manifest verify (Auditor ruling b, 2026-12-06 4:37 PM CT).

Does not modify src/verify_manifest_v63.py. Chain integrity is required from that verifier
(check_files=False). Pin-vs-disk checks are recomputed here so a mismatch can be classified:
  - cited by this run's plan or its CODE FROZEN record: hard fail
  - any other pin: WARNING (returned in the result; the gate puts it in evidence)
Record-order failures stay a hard fail in the gate itself.
"""
from __future__ import annotations
import sys
from pathlib import Path
from .manifest import ROOT, sha, records

WARNING_PREFIX = "UNRELATED PIN DRIFT"
DIGEST_SUFFIX = "/cb_*.csv (combined digest: sha256 of sorted 'name  sha256' lines)"


def _ensure_src():
    src = str(Path(__file__).resolve().parents[1])
    if src not in sys.path:
        sys.path.insert(0, src)
    return src


def chain_verify(manifest) -> tuple:
    """Hash-chain integrity only, from verify_manifest_v63.verify (no pin checks)."""
    _ensure_src()
    from verify_manifest_v63 import verify
    return verify(path=Path(manifest), check_files=False)


def norm_path(k, root=ROOT) -> str:
    k = str(k)
    if k.endswith(DIGEST_SUFFIX):
        return k
    p = Path(k)
    base = Path(root).resolve()
    try:
        rp = (p if p.is_absolute() else base / p).resolve()
        return str(rp.relative_to(base))
    except Exception:
        return k


def latest_pins(manifest) -> dict:
    """Latest files-map entry per path, after later 'retired' maps, same rule as verify_manifest_v63."""
    recs = records(manifest)
    files = {}
    for r in recs:
        for k, v in (r.get("files") or {}).items():
            files[k] = v
        for k in (r.get("retired") or {}):
            files.pop(k, None)
    return files


def cited_set(cited_paths, root=ROOT) -> set:
    return {norm_path(p, root) for p in cited_paths if p}


def is_cited(k, cited, root=ROOT) -> bool:
    """B8: exact match of resolved, repo-relative paths. A pin at other/src/code.py is not the cited src/code.py."""
    return norm_path(k, root) in cited


def _pin_error(k, v, root) -> str | None:
    want = (v or {}).get("sha256") if isinstance(v, dict) else v
    if k.endswith(DIGEST_SUFFIX):
        _ensure_src()
        from verify_manifest_v63 import universe_digest
        n, d = universe_digest(k[: -len(DIGEST_SUFFIX)])
        if d != want or (isinstance(v, dict) and n != v.get("n_files", n)):
            return f"{k}: digest mismatch (n={n})"
        return None
    p = Path(k) if str(k).startswith("/") else Path(root) / k
    if not p.exists():
        return f"{k}: missing on disk"
    got = sha(p)
    if got != want:
        return f"{k}: sha256 mismatch (disk {got[:12]} vs manifest {want[:12]})"
    return None


def scoped_verify(manifest, cited_paths=(), root=ROOT) -> dict:
    """Classify pin drift. {ok, chain_ok, chain_msg, errors, warnings, message}. Does not raise."""
    chain_ok, chain_msg = chain_verify(manifest)
    errors, warnings = [], []
    if not chain_ok:
        return {"ok": False, "chain_ok": False, "chain_msg": chain_msg, "errors": [chain_msg],
                "warnings": [], "message": chain_msg}
    cited = cited_set(cited_paths, root)
    for k, v in sorted(latest_pins(manifest).items()):
        err = _pin_error(k, v, root)
        if not err:
            continue
        if cited and is_cited(k, cited, root):
            errors.append(err)
        else:
            warnings.append(f"{WARNING_PREFIX}: {err}")
    ok = not errors
    parts = []
    if errors:
        parts.append("CITED PIN DRIFT:\n  " + "\n  ".join(errors))
    if warnings:
        parts.append("\n".join(warnings))
    msg = ("MANIFEST CHAIN OK" + ("; " + str(len(warnings)) + " unrelated-pin warning(s)" if warnings else "") if ok
           else "MANIFEST SCOPED VERIFY FAILED:\n  " + "\n  ".join(errors))
    return {"ok": ok, "chain_ok": True, "chain_msg": chain_msg, "errors": errors,
            "warnings": warnings, "message": msg if not parts else (msg if not ok else "MANIFEST CHAIN OK\n" + "\n".join(warnings))}
