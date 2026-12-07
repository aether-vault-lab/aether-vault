"""Append-only hash-chained trial ledger. N for the deflated-Sharpe bar is read from here, never typed.
Record types: INIT, SEED (historical count; explicit argument; UNCONFIRMED until SEED_CONFIRM), SEED_CONFIRM (Auditor),
TRIAL (n=1; kind trial|variant|grid_point|scheme|abandoned — a never-firing candidate still counts),
PROCEDURE (n=1 in read_N; one walk-forward procedure per frozen spec; carries its spec, spec_hash and grid_size),
GRID (n=0; an extra grid size, n_points), CONSIDERED (n=0 in read_N; n = cut-alternative count, added to the official N).
Official N (Auditor 2026-12-06 4:57 PM CT) = max(BASE, TEAM_FLOOR=56) + GRID + CONSIDERED where
  BASE  = confirmed seed + TRIAL rows (PROCEDURE rows are NOT added before the floor);
  GRID  = max( sum over PROCEDURE rows of max(grid_size, size of the spec's search_space), sum of GRID rows' n_points );
  CONSIDERED = sum of CONSIDERED rows' n.
  Per-block refits never count. official_breakdown(path) returns every component, so N is reproducible from the rows.
A change after a run to search_space, objective, block_length, start_date, costs or tie_break is a new PROCEDURE trial
(detectable via spec_hash). All-data-tuned final weights get no statistical claim (dsr.NO_STATISTICAL_CLAIM). Nothing here edits or deletes a line."""
from __future__ import annotations
import json, os, re
from math import prod
from pathlib import Path
from .dsr import TEAM_FLOOR, official_N
from .manifest import ROOT, GuardError, append_record, raw_lines, records, sha, sha_bytes, verify_chain

LEDGER = ROOT / "prereg-registry" / "TRIAL_LEDGER.jsonl"
KEY = "ledger_hash"
KINDS = {"trial", "variant", "grid_point", "scheme", "abandoned"}
PROCEDURE_FIELDS = ("search_space", "objective", "block_length", "start_date", "costs", "tie_break")


def init(path=LEDGER, created_by: str = "") -> str:
    """Create an empty ledger (INIT record only). Refuses to overwrite. Run once, by hand, when the Auditor agrees."""
    p = Path(path)
    if p.exists():
        raise GuardError(f"ledger already exists: {p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"")
    try:
        return append_record(p, {"type": "INIT", "created_by": created_by, "n": 0}, KEY, genesis_ok=True)[1]
    except Exception:
        p.unlink(); raise


def _recs(path):
    errs = verify_chain(path, KEY)
    if errs:
        raise GuardError("ledger chain broken: " + "; ".join(errs[:3]))
    r = records(path)
    if not r or r[0].get("type") != "INIT":
        raise GuardError("ledger does not start with INIT")
    return r


_SHA_IN_TEXT = re.compile(r"(?<![0-9a-f])[0-9a-f]{8,64}(?![0-9a-f])", re.I)
_HEX64 = re.compile(r"[0-9a-f]{64}")
SOURCE_DIRS = ("research", "audits", "prereg-registry")


def _repo_file(rel, root):
    """B6: repo-relative, no absolute path, no '..' or '.', no symlink in the chain, resolves inside the root, is a regular file."""
    s = str(rel)
    parts = s.split("/")
    if not s or s.startswith(("/", "~")) or "\\" in s or "\x00" in s or any(x in ("", ".", "..") for x in parts):
        raise GuardError(f"seed source path must be repo-relative with no '..': {s!r}")
    base = Path(root).resolve()
    cur = base
    for x in parts:
        cur = cur / x
        if cur.is_symlink():
            raise GuardError(f"seed source path uses a symlink: {s}")
    try:
        cur.resolve().relative_to(base)
    except ValueError:
        raise GuardError(f"seed source resolves outside the repo: {s}")
    if not cur.is_file():
        raise GuardError(f"seed source missing on disk: {s}")
    return cur


def _resolve_string(text, root):
    """Legacy string form, accepted ONLY if its 8+ hex tokens resolve unambiguously to exactly one real file under
    research/, audits/ or prereg-registry/ (one path, that file's full sha). An ambiguous prefix (one token matching
    more than one file) or two tokens resolving to two files is refused; use the list form. It is stored as the
    normalised {path, sha256} list. Free text never passes."""
    toks = {t.lower() for t in _SHA_IN_TEXT.findall(text)}
    base = Path(root).resolve()
    found = {}
    if toks:
        for d in SOURCE_DIRS:
            for fp in sorted((base / d).rglob("*")) if (base / d).is_dir() else []:
                if fp.is_symlink() or not fp.is_file() or fp.stat().st_size > 200_000_000:
                    continue
                h = sha(fp)
                if any(h.startswith(t) for t in toks):
                    found[fp.relative_to(base).as_posix()] = h
    if not found:
        raise GuardError("seed source string names no sha that matches a real repo file; use a list of {path, sha256}")
    if len(found) != 1:
        raise GuardError("seed source string is ambiguous (matches more than one file); use a list of {path, sha256}")
    return [{"path": k, "sha256": v} for k, v in sorted(found.items())]


def _valid_source(source, root=ROOT):
    """Seed source = a non-empty list of exactly {path, sha256}, repo-relative, verified on disk (B6).
    A string is accepted only through _resolve_string (a hex token that resolves to a real repo file); it is stored as a list."""
    if isinstance(source, str):
        return _resolve_string(source, root)
    if not isinstance(source, list) or not source:
        raise GuardError("seed source must be a non-empty list of {path, sha256}")
    out, seen = [], set()
    for item in source:
        if not isinstance(item, dict) or set(item) != {"path", "sha256"}:
            raise GuardError("each seed source must be exactly {path, sha256}")
        if not isinstance(item["path"], str) or not isinstance(item["sha256"], str) or not _HEX64.fullmatch(item["sha256"]):
            raise GuardError("seed source path must be a string and sha256 a 64-hex string")
        fp = _repo_file(item["path"], root)
        if sha(fp) != item["sha256"]:
            raise GuardError(f"seed source sha mismatch: {item['path']}")
        if item["path"] in seen:
            raise GuardError(f"duplicate seed source: {item['path']}")
        seen.add(item["path"])
        out.append({"path": item["path"], "sha256": item["sha256"]})
    return out


def seed(n: int, source, by: str, path=LEDGER, root=ROOT) -> tuple:
    """Historical cumulative count as an EXPLICIT argument (no default). Once only, before any trial."""
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise GuardError("seed n must be a non-negative int")
    if not by:
        raise GuardError("seed needs source and by (who)")
    src = _valid_source(source, root)
    r = _recs(path)
    if any(x["type"] == "SEED" for x in r):
        raise GuardError("ledger already seeded")
    if len(r) != 1:
        raise GuardError("seed must come before any trial")
    return append_record(path, {"type": "SEED", "n": n, "source": src, "by": by, "status": "UNCONFIRMED"}, KEY)


def confirm_seed(confirmed_n: int, auditor: str, note: str, path=LEDGER) -> tuple:
    """Auditor confirms (or corrects) the seed. Cites the SEED line sha. The confirmed n replaces the seed n in N."""
    r = _recs(path); lines = raw_lines(path)
    si = [i for i, x in enumerate(r) if x["type"] == "SEED"]
    if not si:
        raise GuardError("no SEED to confirm")
    if any(x["type"] == "SEED_CONFIRM" for x in r):
        raise GuardError("seed already confirmed")
    if "auditor" not in auditor.lower() or not note:
        raise GuardError("confirm_seed needs the Auditor's name and a note")
    return append_record(path, {"type": "SEED_CONFIRM", "n": int(confirmed_n), "seed_line_sha256": sha_bytes(lines[si[0]]),
                                "auditor": auditor, "note": note}, KEY)


def log_trial(plan_sha256: str, trial_id: str, kind: str = "trial", params=None, path=LEDGER) -> tuple:
    r = _recs(path)
    if kind not in KINDS:
        raise GuardError(f"kind must be one of {sorted(KINDS)}")
    if any(x.get("type") == "TRIAL" and x.get("plan_sha256") == plan_sha256 and x.get("trial_id") == trial_id for x in r):
        raise GuardError(f"trial already logged: {trial_id}")
    return append_record(path, {"type": "TRIAL", "plan_sha256": plan_sha256, "trial_id": trial_id, "kind": kind,
                                "params": params or {}, "n": 1}, KEY)


def log_grid(plan_sha256: str, grid_id: str, n_points: int, spec=None, path=LEDGER) -> tuple:
    """Record an extra grid size (n_points). n=0: not a trial. The official N adds max(sum of PROCEDURE grids, sum of GRID rows). Per-block refits are not logged here."""
    r = _recs(path)
    if not isinstance(n_points, int) or n_points < 1:
        raise GuardError("n_points must be a positive int")
    if any(x.get("type") == "GRID" and x.get("plan_sha256") == plan_sha256 and x.get("grid_id") == grid_id for x in r):
        raise GuardError(f"grid already logged: {grid_id}")
    return append_record(path, {"type": "GRID", "plan_sha256": plan_sha256, "grid_id": grid_id, "n_points": n_points,
                                "grid_size": n_points, "spec": spec or {}, "n": 0}, KEY)


def _check_search_space(ss):
    """N1: refuse a string or a range-dict (a dict with a non-list value). An enumerated list, a dict of lists
    (product), or an int is accepted. grid_size, when declared, is the official size and may not fall below this floor."""
    if isinstance(ss, str):
        raise GuardError("search_space must be an enumerated list, a dict of lists, or an int; a string is refused")
    if isinstance(ss, dict) and not all(isinstance(v, (list, tuple)) for v in ss.values()):
        raise GuardError("search_space dict values must be lists (an enumerated product); a range-dict is refused")


def search_space_size(ss) -> int:
    """B4: number of options the spec's search_space offers. dict -> product of its values' sizes (list/tuple/set/dict = len,
    int >= 1 = itself, anything else 1); list/tuple = number of enumerated options; int = itself; else 1."""
    def one(v):
        if isinstance(v, bool) or v is None:
            return 1
        if isinstance(v, int):
            return max(v, 1)
        if isinstance(v, (list, tuple, set, frozenset, dict)):
            return max(len(v), 1)
        return 1
    if isinstance(ss, dict):
        return prod(one(v) for v in ss.values()) if ss else 1
    return one(ss)


def procedure_grid(row_or_spec, grid_size=None) -> int:
    """Grid a PROCEDURE adds to the official N: max(declared grid_size, derived search_space size); a one-point space adds 0."""
    spec = row_or_spec.get("spec", row_or_spec) if isinstance(row_or_spec, dict) else {}
    if grid_size is None and isinstance(row_or_spec, dict):
        grid_size = row_or_spec.get("grid_size")
    derived = search_space_size((spec or {}).get("search_space"))
    declared = int(grid_size or 0)
    return max(declared, derived if derived > 1 else 0)


def procedure_spec_hash(spec: dict) -> str:
    missing = [f for f in PROCEDURE_FIELDS if f not in (spec or {})]
    if missing:
        raise GuardError(f"procedure spec missing {missing}")
    body = {k: spec[k] for k in PROCEDURE_FIELDS}
    return sha_bytes(json.dumps(body, sort_keys=True, default=str).encode())


def log_procedure(plan_sha256: str, trial_id: str, spec: dict, grid_size=None, by: str = "", path=LEDGER) -> tuple:
    """One walk-forward procedure = 1 trial. A string or range-dict search_space is refused (N1). When grid_size is
    declared it must be a positive int and may not understate the derived search_space size (the derived size is only a
    floor). The official N adds max(grid_size, derived size). Production rows should pass an explicit grid_size equal to
    the true candidate count; omission is still allowed for an enumerable space so the frozen r1/r2 suites stay valid.
    A later call with a different spec_hash is a new trial (use a new trial_id)."""
    h = procedure_spec_hash(spec)
    _check_search_space(spec.get("search_space"))
    if grid_size is not None and (not isinstance(grid_size, int) or isinstance(grid_size, bool) or grid_size < 1):
        raise GuardError("grid_size must be a positive int")
    derived = search_space_size(spec.get("search_space"))
    if grid_size is not None and derived > 1 and grid_size < derived:
        raise GuardError(f"grid_size {grid_size} understates the spec's search_space size {derived}")
    r = _recs(path)
    for x in r:
        if x.get("type") != "PROCEDURE" or x.get("plan_sha256") != plan_sha256:
            continue
        if x.get("trial_id") == trial_id:
            raise GuardError(f"procedure already logged: {trial_id}"
                             + ("" if x.get("spec_hash") == h else f" (existing spec_hash {x.get('spec_hash')[:12]} differs; this is a new trial — use a new trial_id)"))
        if x.get("spec_hash") == h:
            raise GuardError(f"identical procedure spec already logged as {x.get('trial_id')}")
    rec = {"type": "PROCEDURE", "plan_sha256": plan_sha256, "trial_id": trial_id,
           "spec": {k: spec[k] for k in PROCEDURE_FIELDS}, "spec_hash": h, "n": 1, "by": by}
    if grid_size is not None:
        rec["grid_size"] = grid_size
    return append_record(path, rec, KEY)


def log_considered(plan_sha256: str, considered_id: str, n: int, note: str = "", path=LEDGER) -> tuple:
    """Cut / considered-then-dropped alternatives (Auditor 4:57 PM ruling). n adds to the official N after the floor."""
    r = _recs(path)
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        raise GuardError("considered n must be a positive int")
    if any(x.get("type") == "CONSIDERED" and x.get("plan_sha256") == plan_sha256 and x.get("considered_id") == considered_id for x in r):
        raise GuardError(f"considered row already logged: {considered_id}")
    return append_record(path, {"type": "CONSIDERED", "plan_sha256": plan_sha256, "considered_id": considered_id,
                                "note": note, "n_considered": n, "n": 0}, KEY)


def tip_sha(path=LEDGER) -> str:
    lines = raw_lines(path)
    if not lines:
        raise GuardError("empty ledger")
    return sha_bytes(lines[-1])


def official_breakdown(path=LEDGER, upto_tip: str | None = None) -> dict:
    """Every component of the official N, recomputed from the rows (D-6). If upto_tip is given, rows after that tip are ignored."""
    r, lines = _recs(path), raw_lines(path)
    if upto_tip:
        idx = [i for i, l in enumerate(lines) if sha_bytes(l) == upto_tip]
        if not idx:
            raise GuardError("tip is not in the ledger")
        r = r[:idx[0] + 1]
    seed_ = next((x for x in r if x["type"] == "SEED"), None)
    conf = next((x for x in r if x["type"] == "SEED_CONFIRM"), None)
    seed_n = (conf["n"] if conf else seed_["n"]) if seed_ else 0
    trials = sum(x["n"] for x in r if x["type"] == "TRIAL")
    procs = [x for x in r if x["type"] == "PROCEDURE"]
    base = seed_n + trials
    grid_proc = sum(procedure_grid(x) for x in procs)
    grid_rows = sum(int(x.get("n_points") or x.get("grid_size") or 0) for x in r if x["type"] == "GRID")
    grid = max(grid_proc, grid_rows)
    considered = sum(int(x.get("n_considered") or 0) for x in r if x["type"] == "CONSIDERED")
    n_bar = official_N(base, grid, considered) if seed_ else None
    return {"seeded": bool(seed_), "seed_confirmed": bool(conf), "seed": seed_n, "trials": trials, "procedures": len(procs),
            "base": base, "floor": TEAM_FLOOR, "floored_base": max(base, TEAM_FLOOR), "grid_procedures": grid_proc,
            "grid_rows": grid_rows, "grid": grid, "considered": considered, "N_bar": n_bar,
            "N_raw": base + len(procs)}


def ledger_grid_size(path=LEDGER) -> int:
    return official_breakdown(path)["grid"]


def require_procedure(spec: dict, path=LEDGER, tip: str | None = None) -> dict:
    """F13/B5: the runner computes procedure_spec_hash of the spec it actually uses and asserts a PROCEDURE row with that hash
    exists at or before the signed-off tip. The tip is mandatory; rows after it are ignored."""
    if not tip:
        raise GuardError("require_procedure needs the signed-off ledger tip")
    h = procedure_spec_hash(spec)
    r, lines = _recs(path), raw_lines(path)
    idx = [i for i, l in enumerate(lines) if sha_bytes(l) == tip]
    if not idx:
        raise GuardError("signed-off ledger tip is not in the ledger")
    for x in r[:idx[0] + 1]:
        if x.get("type") == "PROCEDURE" and x.get("spec_hash") == h:
            return x
    raise GuardError(f"no PROCEDURE row with spec_hash {h[:12]} at or before the signed-off tip")


def summary(path=LEDGER) -> dict:
    b = official_breakdown(path)
    return {"N": b["N_raw"] if b["seeded"] else 0, "grid_size": b["grid"], "considered": b["considered"], "N_bar": b["N_bar"],
            "seed": b["seed"], "seed_confirmed": b["seed_confirmed"], "seeded": b["seeded"], "base": b["base"],
            "logged": b["trials"] + b["procedures"], "team_floor": TEAM_FLOOR, "records": len(_recs(path)),
            "tip_sha256": tip_sha(path), "breakdown": b}


def read_N(path=LEDGER, require_confirmed: bool = True) -> int:
    """Ledger N = seed + TRIAL + PROCEDURE rows (trial count only: not floored, no grid, no considered). Refuses an unseeded
    ledger, and (default) an unconfirmed seed. This is NOT the bar N; use read_N_bar."""
    s = summary(path)
    if not s["seeded"]:
        raise GuardError("ledger not seeded: N would silently ignore history")
    if require_confirmed and not s["seed_confirmed"]:
        raise GuardError("seed not confirmed by the Auditor (SEED_CONFIRM missing)")
    return s["N"]


def read_N_bar(path=LEDGER, require_confirmed: bool = True) -> int:
    """Official bar N = max(base, 56) + grid + considered, all read from the rows. There is no override parameter (B3) and no
    unconfirmed escape hatch: confirmation is always required, even if require_confirmed=False is passed."""
    read_N(path, require_confirmed=True)
    return official_breakdown(path)["N_bar"]
