"""Run gate and guarded manifest append.

AUDITOR FREEZE OK / AUDITOR SIGNOFF scope=FREEZE binds plan, FROZEN line, CODE FROZEN line, ledger tip;
required before phase1 and walkforward. AUDITOR PHASE1 OK also satisfies that (it binds those plus SUMS).
AUDITOR PHASE1 OK binds five shas: plan, FROZEN line, CODE FROZEN line, phase-1 SUMS, ledger tip.
author must be exactly "AV Auditor" or "AV Auditor (role)". Chain and record-order failures are hard.
Pin drift is hard only for the plan, FROZEN, CODE FROZEN and SUMS-bound files; other drift is ev['warnings'].
prefix is a required whole token ('WF' does not match 'WF10'). Phases include walkforward and final.
"""
from __future__ import annotations
import os, sys
from pathlib import Path
from .manifest import (MANIFEST, ROOT, GuardError, append_record, raw_lines, records, sha, sha_bytes, verify_chain)
from .types import (RECORD_TYPES, RESTRICTED_TYPES, AUDITOR_TYPES, RESTRICTED_ENTRY,
                    author_is_auditor, is_effectively_restricted, is_restricted, is_type)
from .ledger import LEDGER, tip_sha
from .scoped_verify import scoped_verify


class GateError(GuardError):
    pass


NEEDS_PHASE1_OK = {"phase2", "decision", "holdout", "report", "final"}
NEEDS_FREEZE_OK = {"phase1", "walkforward"}
PHASES = NEEDS_FREEZE_OK | NEEDS_PHASE1_OK


def _src_path() -> str:
    return str(Path(__file__).resolve().parents[1])


def _chain_verify(manifest) -> str:
    src = _src_path()
    if src not in sys.path:
        sys.path.insert(0, src)
    from verify_manifest_v63 import verify
    ok, msg = verify(path=Path(manifest), check_files=False)
    if not ok:
        raise GateError("manifest chain failed: " + msg)
    return msg


def _token_prefix(entry, prefix) -> bool:
    e = str(entry)
    return e == prefix or e.startswith(prefix + " ")


def _plan_sha_of(r):
    return (r.get("plan") or {}).get("sha256") if isinstance(r.get("plan"), dict) else r.get("plan_sha256")


def _indices(recs, typ, prefix=""):
    out = []
    for i, r in enumerate(recs):
        if not is_type(r, typ):
            continue
        e = str(r.get("entry", ""))
        if prefix and typ in ("FROZEN", "CODE_FROZEN") and not _token_prefix(e, prefix):
            continue
        out.append(i)
    return out


def _cited_paths(fr_rec, cf_rec, plan_path, ok_rec=None, root=ROOT) -> list:
    paths = []
    if plan_path:
        paths.append(str(plan_path))
    for rec in (fr_rec, cf_rec, ok_rec):
        if not rec:
            continue
        paths.extend((rec.get("files") or {}).keys())
        plan = rec.get("plan")
        if isinstance(plan, dict) and plan.get("path"):
            paths.append(plan["path"])
    if ok_rec and ok_rec.get("phase1_sha256sums_path"):
        sp = ok_rec["phase1_sha256sums_path"]
        sp = Path(sp) if str(sp).startswith("/") else Path(root) / sp
        paths.append(str(sp))
        if sp.is_file():
            for ln in sp.read_text().splitlines():
                if not ln.strip():
                    continue
                _, _, name = ln.partition("  ")
                name = name.strip().lstrip("*")
                if name and "/" not in name and ".." not in name:
                    paths.append(str(sp.parent / name))
    return paths


def _scoped(manifest, cited, root) -> dict:
    ev = scoped_verify(manifest, cited, root)
    if not ev["chain_ok"]:
        raise GateError("manifest chain failed: " + ev["chain_msg"])
    if ev["errors"]:
        raise GateError("cited pin drift: " + "; ".join(ev["errors"]))
    for w in ev["warnings"]:
        print(f"WARNING: {w}", file=sys.stderr)
    return ev


def verify_sums(sums_path, root=None) -> None:
    """Plain basenames only, no traversal, no symlinks (file or any parent below the root); SHA256SUMS and every listed file are
    0444; the directory listing (dotfiles and subdirectories included) equals the SUMS listing."""
    sp = Path(sums_path)
    if not sp.is_file():
        raise GateError(f"phase-1 SHA256SUMS missing on disk: {sp}")
    if sp.is_symlink():
        raise GateError("phase-1 SHA256SUMS must not be a symlink")
    if root is not None:
        try:
            rel_parts = sp.absolute().relative_to(Path(root).absolute()).parts
        except ValueError:
            rel_parts = ()
        cur = Path(root).absolute()
        for part in rel_parts[:-1]:
            cur = cur / part
            if cur.is_symlink():
                raise GateError(f"phase-1 directory path contains a symlink: {cur}")
    elif sp.parent.is_symlink():
        raise GateError("phase-1 directory must not be a symlink")
    d = sp.resolve().parent
    if os.stat(sp).st_mode & 0o777 != 0o444:
        raise GateError(f"phase-1 SHA256SUMS mode {os.stat(sp).st_mode & 0o777:04o}, must be 0444")
    listed = []
    for ln in sp.read_text().splitlines():
        if not ln.strip():
            continue
        h, sep, name = ln.partition("  ")
        name = name.strip().lstrip("*")
        if not sep or not name or "/" in name or name in (".", "..") or ".." in name:
            raise GateError(f"phase-1 SHA256SUMS name is not a plain basename: {name!r}")
        if name in listed:
            raise GateError(f"phase-1 SHA256SUMS lists {name} twice")
        f = d / name
        if f.is_symlink() or os.path.islink(f):
            raise GateError(f"phase-1 SHA256SUMS entry is a symlink: {name}")
        try:
            if f.resolve().parent != d:
                raise GateError(f"phase-1 SHA256SUMS entry escapes the phase-1 dir: {name}")
        except GateError:
            raise
        except Exception:
            raise GateError(f"phase-1 SHA256SUMS entry is not resolvable inside the phase-1 dir: {name}")
        if not f.is_file() or sha(f) != h.strip():
            raise GateError(f"phase-1 SHA256SUMS entry does not match disk: {name}")
        if os.stat(f).st_mode & 0o777 != 0o444:
            raise GateError(f"phase-1 file {name} mode {os.stat(f).st_mode & 0o777:04o}, must be 0444")
        listed.append(name)
    if not listed:
        raise GateError("phase-1 SHA256SUMS lists no files")
    on_disk = sorted(p.name for p in d.iterdir() if p.name != sp.name)   # B1: dotfiles and subdirectories count
    missing = [n for n in listed if n not in on_disk]
    extra = [n for n in on_disk if n not in listed]
    if missing or extra:
        raise GateError(f"phase-1 directory listing does not equal SHA256SUMS (extra={extra or []}, missing={missing or []})")


def _check_author(rec, what):
    if not author_is_auditor(rec.get("author")):
        raise GateError(f"{what} record is not authored by the Auditor (author must be exactly 'AV Auditor' or 'AV Auditor (role)')")


def _check_freeze_bindings(ok, plan, fr_line_sha, cf_line_sha, ledger) -> dict:
    _check_author(ok, "AUDITOR FREEZE OK")
    if ok.get("plan_sha256") != plan:
        raise GateError("AUDITOR FREEZE OK does not cite the frozen plan sha")
    if ok.get("frozen_line_sha256") != fr_line_sha:
        raise GateError("AUDITOR FREEZE OK does not cite the FROZEN line sha")
    if ok.get("code_frozen_line_sha256") != cf_line_sha:
        raise GateError("AUDITOR FREEZE OK does not cite the CODE FROZEN line sha")
    tip = ok.get("ledger_tip_sha256")
    if not tip:
        raise GateError("AUDITOR FREEZE OK lacks ledger_tip_sha256")
    lp = Path(ledger)
    if not lp.is_file():
        raise GateError(f"ledger missing on disk: {lp}")
    now = tip_sha(lp)
    if now != tip:
        raise GateError(f"ledger tip on disk {now[:12]} != cited {tip[:12]} (N is no longer the signed-off value)")
    return {"ledger_tip_sha256": tip, "frozen_line_sha256": fr_line_sha, "code_frozen_line_sha256": cf_line_sha}


def _check_five(ok, plan, fr_line_sha, cf_line_sha, root, ledger) -> dict:
    _check_author(ok, "AUDITOR PHASE1 OK")
    ev = _check_freeze_bindings({**ok, "author": ok.get("author")}, plan, fr_line_sha, cf_line_sha, ledger)
    # _check_freeze_bindings already checked author via "AUDITOR FREEZE OK" label; re-check is fine
    if ok.get("plan_sha256") != plan:
        raise GateError("AUDITOR PHASE1 OK does not cite the frozen plan sha")
    if ok.get("frozen_line_sha256") != fr_line_sha:
        raise GateError("AUDITOR PHASE1 OK does not cite the FROZEN line sha")
    if ok.get("code_frozen_line_sha256") != cf_line_sha:
        raise GateError("AUDITOR PHASE1 OK does not cite the CODE FROZEN line sha")
    sp = ok.get("phase1_sha256sums_path"); cited = ok.get("phase1_sha256sums_sha256")
    if not sp or not cited:
        raise GateError("AUDITOR PHASE1 OK lacks phase1_sha256sums_path / phase1_sha256sums_sha256")
    sp = Path(sp) if str(sp).startswith("/") else Path(root) / sp
    if not sp.is_file():
        raise GateError(f"phase-1 SHA256SUMS missing on disk: {sp}")
    if sha(sp) != cited:
        raise GateError(f"phase-1 SHA256SUMS on disk {sha(sp)[:12]} != cited {cited[:12]}")
    verify_sums(sp, root)
    ev["phase1_sha256sums_sha256"] = cited
    return ev


def _early_restricted(recs, i_ok, plan):
    """Any restricted (or restricted-entry) record before the OK, unless it names a different plan."""
    early = []
    for i, r in enumerate(recs[:i_ok]):
        if not is_effectively_restricted(r):
            continue
        if str(r.get("entry", "")).startswith("AUDITOR"):
            continue
        named = r.get("plan_sha256") or _plan_sha_of(r)
        if named and named != plan:
            continue
        early.append(i + 1)
    return early


def gate(phase: str, manifest=MANIFEST, root=ROOT, prefix: str = "", plan_path=None, ledger=LEDGER) -> dict:
    """Raise GateError unless the phase may run. The plan sha is read from the latest matching FROZEN record, never typed."""
    if phase not in PHASES:
        raise GateError(f"unknown phase {phase!r}")
    if not prefix or not str(prefix).strip():
        raise GateError("prefix is required (empty prefix is ambiguous)")
    _chain_verify(manifest)
    errs = verify_chain(manifest)
    if errs:
        raise GateError("manifest chain broken: " + "; ".join(errs[:3]))
    lines = raw_lines(manifest); recs = records(manifest)
    fr = _indices(recs, "FROZEN", prefix)
    if not fr:
        raise GateError(f"no FROZEN record (prefix {prefix!r}) citing a plan sha")
    i_fr = fr[-1]
    plan = _plan_sha_of(recs[i_fr])
    if not plan:
        raise GateError("FROZEN record cites no plan sha")
    plan_obj = recs[i_fr].get("plan")
    pp = plan_path or (plan_obj.get("path") if isinstance(plan_obj, dict) else None)
    if not pp:
        raise GateError("plan path unknown: FROZEN record has no plan.path and none was given")
    pp = Path(pp) if str(pp).startswith("/") else Path(root) / pp
    if not pp.is_file() or sha(pp) != plan:
        raise GateError(f"plan on disk does not match frozen sha {plan[:12]}")
    cf = [i for i in _indices(recs, "CODE_FROZEN", prefix) if recs[i].get("plan_sha256") == plan]
    if not cf:
        raise GateError(f"no CODE FROZEN record citing plan sha {plan[:12]}")
    i_cf = cf[-1]
    if i_cf < i_fr:
        raise GateError("out of order: CODE FROZEN precedes FROZEN")
    files = recs[i_cf].get("files") or {}
    if not files:
        raise GateError("CODE FROZEN record lists no files")
    for f, v in files.items():
        fp = Path(f) if str(f).startswith("/") else Path(root) / f
        if not fp.is_file() or sha(fp) != v["sha256"]:
            raise GateError(f"code drift vs CODE FROZEN: {f}")
    fr_line_sha = sha_bytes(lines[i_fr]); cf_line_sha = sha_bytes(lines[i_cf])
    p1oks = [i for i in _indices(recs, "AUDITOR_PHASE1_OK") if recs[i].get("plan_sha256") == plan]
    freezes = [i for i in _indices(recs, "AUDITOR_FREEZE_OK") if recs[i].get("plan_sha256") == plan]
    # A PHASE1 OK also counts as the pre-run freeze sign-off (it binds a superset of the freeze shas).
    freeze_ids = sorted(set(freezes + p1oks))
    ok_rec_for_pins = recs[p1oks[-1]] if p1oks else None
    scoped = _scoped(manifest, _cited_paths(recs[i_fr], recs[i_cf], pp, ok_rec_for_pins, root), root)
    ev = {"phase": phase, "plan_sha256": plan, "frozen_line": i_fr + 1, "code_frozen_line": i_cf + 1,
          "frozen_line_sha256": fr_line_sha, "code_frozen_line_sha256": cf_line_sha,
          "auditor_phase1_ok_line": None, "auditor_freeze_ok_line": None,
          "warnings": list(scoped["warnings"])}

    if phase in NEEDS_FREEZE_OK or phase in NEEDS_PHASE1_OK:
        if not freeze_ids:
            raise GateError(f"no pre-run Auditor sign-off (AUDITOR FREEZE OK or AUDITOR PHASE1 OK) citing plan sha {plan[:12]}")
        i_fz = freeze_ids[-1]
        if i_fz < i_cf:
            raise GateError("out of order: Auditor sign-off precedes CODE FROZEN")
        sign = recs[i_fz]
        # Ruling 3: a PHASE1 OK can stand in for the freeze sign-off only if it re-validates (all five bindings, SUMS on disk).
        # The latest sign-off record is the one that counts; a stale or forged one is refused, never skipped.
        if is_type(sign, "AUDITOR_PHASE1_OK"):
            ev.update(_check_five(sign, plan, fr_line_sha, cf_line_sha, root, ledger))
        else:
            ev.update(_check_freeze_bindings(sign, plan, fr_line_sha, cf_line_sha, ledger))
        ev["auditor_freeze_ok_line"] = i_fz + 1

    if phase in NEEDS_FREEZE_OK and phase not in NEEDS_PHASE1_OK:
        return ev

    # later phases need AUDITOR PHASE1 OK (five shas)
    if not p1oks:
        raise GateError(f"no 'AUDITOR PHASE1 OK' record citing plan sha {plan[:12]}")
    i_ok = p1oks[-1]
    if i_ok < i_cf:
        raise GateError("out of order: AUDITOR PHASE1 OK precedes CODE FROZEN")
    ev.update(_check_five(recs[i_ok], plan, fr_line_sha, cf_line_sha, root, ledger))
    early = _early_restricted(recs, i_ok, plan)
    if early:
        raise GateError(f"out of order: restricted record(s) at manifest line(s) {early} precede AUDITOR PHASE1 OK (line {i_ok + 1})")
    ev["auditor_phase1_ok_line"] = i_ok + 1
    return ev


def guarded_append(rec: dict, manifest=MANIFEST, root=ROOT, prefix: str = "", ledger=LEDGER) -> tuple:
    """Append through the gates. Restricted records and restricted entry text (even with type INFO) need the gate.
    AUDITOR_* records are validated before they land."""
    e = str(rec.get("entry", ""))
    rt = rec.get("record_type")
    if rt and rt not in RECORD_TYPES:
        raise GateError(f"unknown record_type {rt!r}")
    # F7: restricted entry text with a non-restricted type (e.g. INFO) is refused
    if rt and rt not in RESTRICTED_TYPES and rt not in AUDITOR_TYPES and RESTRICTED_ENTRY.search(e):
        raise GateError(f"entry text is restricted but record_type is {rt!r}; use a restricted record_type")
    if is_type(rec, "AUDITOR_PHASE1_OK") or (not rt and e.startswith("AUDITOR PHASE1 OK")):
        if rt and rt not in ("AUDITOR_PHASE1_OK", "AUDITOR_SIGNOFF"):
            raise GateError("AUDITOR PHASE1 OK record must have record_type='AUDITOR_PHASE1_OK'")
        if not rt:
            raise GateError("AUDITOR PHASE1 OK record must carry record_type")
        recs = records(manifest); lines = raw_lines(manifest)
        plan = rec.get("plan_sha256")
        fr = [i for i in _indices(recs, "FROZEN", prefix) if _plan_sha_of(recs[i]) == plan] if prefix else [i for i in _indices(recs, "FROZEN") if _plan_sha_of(recs[i]) == plan]
        cf = [i for i in _indices(recs, "CODE_FROZEN", prefix) if recs[i].get("plan_sha256") == plan] if prefix else [i for i in _indices(recs, "CODE_FROZEN") if recs[i].get("plan_sha256") == plan]
        if not plan or not fr or not cf:
            raise GateError("AUDITOR PHASE1 OK must cite a plan_sha256 that has FROZEN and CODE FROZEN records")
        _check_five(rec, plan, sha_bytes(lines[fr[-1]]), sha_bytes(lines[cf[-1]]), root, ledger)
        rec = dict(rec, record_type=rt or "AUDITOR_PHASE1_OK")
    elif is_type(rec, "AUDITOR_FREEZE_OK") or (not rt and (e.startswith("AUDITOR FREEZE OK") or rec.get("scope") == "FREEZE")):
        if not rt:
            raise GateError("AUDITOR FREEZE OK record must carry record_type")
        recs = records(manifest); lines = raw_lines(manifest)
        plan = rec.get("plan_sha256")
        fr = [i for i in _indices(recs, "FROZEN", prefix) if _plan_sha_of(recs[i]) == plan] if prefix else [i for i in _indices(recs, "FROZEN") if _plan_sha_of(recs[i]) == plan]
        cf = [i for i in _indices(recs, "CODE_FROZEN", prefix) if recs[i].get("plan_sha256") == plan] if prefix else [i for i in _indices(recs, "CODE_FROZEN") if recs[i].get("plan_sha256") == plan]
        if not plan or not fr or not cf:
            raise GateError("AUDITOR FREEZE OK must cite a plan_sha256 that has FROZEN and CODE FROZEN records")
        _check_freeze_bindings(rec, plan, sha_bytes(lines[fr[-1]]), sha_bytes(lines[cf[-1]]), ledger)
        rec = dict(rec, record_type=rt or "AUDITOR_FREEZE_OK")
    elif is_type(rec, "AUDITOR_RESULTS_OK") or (rt in AUDITOR_TYPES):
        _check_author(rec, rt or "AUDITOR")
    elif is_restricted(rec) or is_effectively_restricted(rec):
        if not rt:
            raise GateError(f"restricted record {e!r} must carry record_type")
        if rt not in RESTRICTED_TYPES:
            raise GateError(f"record_type {rt!r} is not a restricted type the gate will append")
        plan = rec.get("plan_sha256")
        if not plan:
            raise GateError(f"restricted record {e!r} must carry plan_sha256")
        ev = gate("decision", manifest, root, prefix, ledger=ledger)
        if ev["plan_sha256"] != plan:
            raise GateError("restricted record cites a plan sha that is not the gated frozen plan")
    return append_record(manifest, rec)
