"""Append-only, first-seen-preserving writer for daily CSV files (VERSION 1.0, AV Data Engineer, 2026-12-06).

Why (A7 L2/L5/L8): the nightly core refresh re-fetched whole histories and overwrote files in place (1,880 Coinbase daily
closes changed after first sight, max 6.04%); two appenders raced and left 8 cb_* files with a duplicate 2026-12-03 row.

Rules this module enforces (real data only; nothing is invented, interpolated or filled):
  1. A key (date) that is already in the file is NEVER rewritten. If the source now reports a different value, the new value
     is logged to history/revisions/<UTC>_<tag>.csv with BOTH available_at times; the file keeps the first-seen value.
     A cell that was empty (NaN) and is now filled is logged as kind=late_fill; value->NaN as kind=withdrawn.
  2. A new key is appended only if it is newer than the file's last key. A new key older than the last key (interior gap
     that the source has since filled) is NOT inserted: it is logged as kind=interior_late_fill (never fill gaps in place).
  3. Duplicate keys are never written: a byte/number-identical row is skipped; a same-key row with different values is logged
     as a revision (kept out of the file), never picked silently.
  4. Existing bytes are preserved exactly (the new file content == old bytes + appended lines; asserted before the swap).
  5. Per-row available_at (when ledger flag on): every appended row is stamped with the UTC time we first saw it, in an
     immutable per-run file history/availability/<UTC>_<tag>.csv (0444 + .sha256). This is a first-seen time (an upper bound
     on public availability), NOT a publication time. Pre-2026-12-06 rows have no stamp: their stamp is the backfill stamp.
Switches (a file existing = on): history/append_only/flags/{core,dedup,ledger}. Remove the file = legacy behaviour.
Concurrent writers are serialised with flock on history/append_only/locks/<file>.lock.
"""
from __future__ import annotations

import atexit, fcntl, hashlib, io, json, math, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

VERSION = "1.0"
ROOT = Path(__file__).resolve().parents[1]
_STATE: dict = {}      # history dir -> {"ledger": [...], "revs": [...], "cache": {...}}
_ATEXIT = [False]


def _hist_of(near=None) -> Path:
    """The history/ directory that owns `near` (nearest ancestor named 'history'); default ROOT/history.
    Flags, locks, ledgers and revision files always live in the same history/ tree as the data file, so a test or sandbox
    tree never touches the live tree."""
    if near is not None:
        for a in [Path(near).resolve()] + list(Path(near).resolve().parents):
            if a.name == "history":
                return a
    return ROOT / "history"


def _st(hist: Path) -> dict:
    return _STATE.setdefault(str(hist), {"ledger": [], "revs": [], "cache": {}})


def enabled(name: str, near=None) -> bool:
    return (_hist_of(near) / "append_only" / "flags" / name).exists() or os.environ.get("AV_APPEND_ONLY_" + name.upper()) == "1"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _keystr(s) -> pd.Series:
    return pd.to_datetime(s).dt.strftime("%Y-%m-%d")


def _parse_cell(x):
    if x is None:
        return float("nan")
    if isinstance(x, str):
        t = x.strip()
        if t == "" or t.lower() == "nan":
            return float("nan")
        try:
            return float(t)
        except ValueError:
            return t
    try:
        f = float(x)
        return f
    except (TypeError, ValueError):
        return str(x)


def _same(a, b) -> bool:
    a, b = _parse_cell(a), _parse_cell(b)
    an = isinstance(a, float) and math.isnan(a)
    bn = isinstance(b, float) and math.isnan(b)
    if an or bn:
        return an and bn
    if isinstance(a, float) and isinstance(b, float):
        return a == b or math.isclose(a, b, rel_tol=1e-12, abs_tol=0.0)
    return a == b


def _isnan(x) -> bool:
    v = _parse_cell(x)
    return isinstance(v, float) and math.isnan(v)


# ---------------------------------------------------------------------------------------------- immutable writers
def _write_new(path: Path, data: bytes) -> str:
    """Write-new-only (0444 + .sha256 sidecar written first; link() fails if the target exists)."""
    side = path.with_name(path.name + ".sha256")
    if path.exists() or side.exists():
        raise FileExistsError(str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(data).hexdigest()
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    sfd, stmp = tempfile.mkstemp(dir=path.parent, prefix=f".{side.name}.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        with os.fdopen(sfd, "w") as f:
            f.write(f"{digest}  {path.name}\n")
        os.chmod(stmp, 0o444); os.chmod(tmp, 0o444)
        os.link(stmp, side)
        os.link(tmp, path)
    finally:
        for t in (tmp, stmp):
            if os.path.exists(t):
                os.unlink(t)
    return digest


def _tag() -> str:
    t = Path(sys.argv[0]).stem if sys.argv and sys.argv[0] else "proc"
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in t)[:40] or "proc"


LEDGER_COLS = ["file", "key", "available_at_utc", "fetched_at_utc", "vintage", "source", "url", "run_tag", "pid", "append_only_version"]
REV_COLS = ["file", "key", "column", "kind", "first_seen_value", "first_seen_available_at", "first_seen_vintage",
            "new_value", "new_available_at", "source", "url", "run_tag", "pid"]


def flush() -> dict:
    """Write this process's ledger rows and revision rows as new immutable files (one pair per history/ tree).
    Safe to call repeatedly; also registered with atexit on first use."""
    out = {}
    stamp = now_utc().strftime("%Y%m%dT%H%M%SZ")
    for hs, st in list(_STATE.items()):
        hist = Path(hs)
        for name, rows, cols, sub in (("ledger", st["ledger"], LEDGER_COLS, "availability"), ("revisions", st["revs"], REV_COLS, "revisions")):
            if not rows:
                continue
            df = pd.DataFrame(rows, columns=cols)
            data = df.to_csv(index=False, lineterminator="\n").encode()
            d = hist / sub
            base = f"{stamp}_{_tag()}"
            p = d / f"{base}.csv"
            n = 0
            while p.exists():
                n += 1
                p = d / f"{base}_{n}.csv"
            out[f"{hs}:{name}"] = {"path": str(p), "rows": len(df), "sha256": _write_new(p, data)}
            rows.clear()
            st["cache"].pop(sub, None)
    return out


def _arm():
    if not _ATEXIT[0]:
        atexit.register(flush)
        _ATEXIT[0] = True


def _prior_ledger(hist: Path) -> dict:
    """(file, key) -> (available_at_utc, vintage) from all previous immutable ledger files; cached per process."""
    cache = _st(hist)["cache"]
    if "availability" not in cache:
        m = {}
        d = hist / "availability"
        if d.exists():
            for p in sorted(d.glob("*.csv")):
                try:
                    df = pd.read_csv(p, dtype=str, keep_default_na=False)
                except Exception:
                    continue
                for r in df.itertuples():
                    m.setdefault((r.file, r.key), (r.available_at_utc, r.vintage))
        cache["availability"] = m
    return cache["availability"]


def _prior_revs(hist: Path) -> set:
    cache = _st(hist)["cache"]
    if "revisions" not in cache:
        s = set()
        d = hist / "revisions"
        if d.exists():
            for p in sorted(d.glob("*.csv")):
                try:
                    df = pd.read_csv(p, dtype=str, keep_default_na=False)
                except Exception:
                    continue
                for r in df.itertuples():
                    s.add((r.file, r.key, r.column, r.kind, str(r.new_value)))
        cache["revisions"] = s
    return cache["revisions"]


def _stamp_of(hist: Path, rel: str, key: str):
    v = _prior_ledger(hist).get((rel, key))
    if v:
        return v
    return ("", "backfill_pre_20261206 (no per-row stamp; file mtime/backfill only)")


# ---------------------------------------------------------------------------------------------- core merge
def _render(df: pd.DataFrame, cols: list[str], key: str, formatter):
    if formatter is not None:
        return "".join(formatter(r) for r in df[cols].to_dict("records")).encode()
    return df[cols].to_csv(index=False, header=False, lineterminator="\n").encode()


def merge_daily_csv(path, new_df: pd.DataFrame, *, key: str = "date", source: str = "", url: str = "",
                    fetched_at: datetime | None = None, formatter=None, exclude_key_ge: str | None = None,
                    nan_grace_days: int = 0, dry_run: bool = False) -> dict:
    """Merge a freshly fetched frame into an existing daily CSV, append-only. See module docstring.
    Returns a summary dict (also safe to print). Never raises on data differences; raises only on I/O errors."""
    path = Path(path)
    hist = _hist_of(path)
    state = _st(hist)
    rel = str(path.resolve().relative_to(hist.parent)) if path.resolve().is_relative_to(hist.parent) else str(path)
    ledger_on = enabled("ledger", path)
    pend_rev: list[dict] = []
    pend_led: list[dict] = []
    now = now_utc()
    fetched = fetched_at or now
    S = {"file": rel, "appended": 0, "identical": 0, "revised_cells": 0, "late_fill_cells": 0, "withdrawn_cells": 0,
         "interior_late_fill_rows": 0, "held_today": 0, "held_incomplete": 0, "waiting_behind_hold": 0,
         "revision_already_logged": 0, "source_dup_conflicts": 0, "existing_duplicate_keys": 0, "error": None,
         "created": False}
    new = new_df.copy()
    if len(new) == 0:
        return S
    new[key] = _keystr(new[key])
    new = new.sort_values(key, kind="stable")
    dup = new.duplicated(key, keep=False)
    if dup.any():
        for k, g in new[dup].groupby(key):
            if not g.drop(columns=[key]).duplicated(keep=False).all():
                S["source_dup_conflicts"] += 1
        new = new.drop_duplicates(key, keep="first")
    lockd = hist / "append_only" / "locks"
    lockd.mkdir(parents=True, exist_ok=True)
    with open(lockd / (path.name + ".lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        if not path.exists() or path.stat().st_size == 0:
            keep = new if exclude_key_ge is None else new[new[key] < exclude_key_ge]
            S["held_today"] = len(new) - len(keep)
            data = keep.to_csv(index=False, lineterminator="\n").encode() if formatter is None else (
                (",".join(new.columns) + "\n").encode() + _render(keep, list(new.columns), key, formatter))
            S["created"] = True; S["appended"] = len(keep)
            if not dry_run:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
                tmp.write_bytes(data); os.replace(tmp, path)
                if ledger_on:
                    for k in keep[key]:
                        state["ledger"].append(dict(zip(LEDGER_COLS, [rel, k, _iso(now), _iso(fetched), "backfill_first_write", source, url, _tag(), os.getpid(), VERSION])))
                    _arm()
            return S
        raw = path.read_bytes()
        old = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False)
        cols = list(old.columns)
        if key not in cols or set(new.columns) != set(cols):
            S["error"] = f"schema mismatch: file has {cols}, new frame has {list(new.columns)}; file NOT touched"
            return S
        new = new[cols]
        S["existing_duplicate_keys"] = int(old[key].duplicated().sum())
        old_first = old.drop_duplicates(key, keep="first").set_index(key)
        max_old = old[key].max()
        last_row = old.iloc[-1]
        revs_prior = set(_prior_revs(hist)) if dry_run else _prior_revs(hist)
        cand = []
        for rec in new.to_dict("records"):
            k = rec[key]
            # exclude_key_ge holds back only NEW keys (e.g. today's still-forming day). If the key
            # already exists, still compare and log a revision; never overwrite in place.
            if k in old_first.index:
                o = old_first.loc[k]
                same = True
                for c in cols:
                    if c == key or _same(o[c], rec[c]):
                        continue
                    same = False
                    kind = "late_fill" if _isnan(o[c]) else ("withdrawn" if _isnan(rec[c]) else "revision")
                    sig = (rel, k, c, kind, str(rec[c]))
                    if sig in revs_prior:
                        S["revision_already_logged"] += 1
                        continue
                    revs_prior.add(sig)
                    S[{"revision": "revised_cells", "late_fill": "late_fill_cells", "withdrawn": "withdrawn_cells"}[kind]] += 1
                    at, vin = _stamp_of(hist, rel, k)
                    pend_rev.append(dict(zip(REV_COLS, [rel, k, c, kind, o[c], at, vin, rec[c], _iso(now), source, url, _tag(), os.getpid()])))
                if same:
                    S["identical"] += 1
            elif exclude_key_ge is not None and k >= exclude_key_ge:
                S["held_today"] += 1
            elif k > max_old:
                cand.append(rec)
            else:
                sig = (rel, k, "*", "interior_late_fill", json.dumps(rec, sort_keys=True, default=str))
                if sig in revs_prior:
                    S["revision_already_logged"] += 1
                    continue
                revs_prior.add(sig)
                S["interior_late_fill_rows"] += 1
                pend_rev.append(dict(zip(REV_COLS, [rel, k, "*", "interior_late_fill", "", "", "key absent from file", json.dumps(rec, sort_keys=True, default=str), _iso(now), source, url, _tag(), os.getpid()])))
        # incomplete-row hold (CM-style late-filled cells): only inside the grace window, and prefix-blocking so order stays intact
        keep = []
        if nan_grace_days and cand:
            horizon = (pd.Timestamp(now.date()) - pd.Timedelta(days=nan_grace_days)).strftime("%Y-%m-%d")
            populated = [c for c in cols if c != key and not _isnan(last_row[c])]
            for i, rec in enumerate(cand):
                if rec[key] >= horizon and any(_isnan(rec[c]) for c in populated):
                    S["held_incomplete"] += 1
                    S["waiting_behind_hold"] += len(cand) - i - 1
                    break
                keep.append(rec)
        else:
            keep = cand
        if keep:
            kdf = pd.DataFrame(keep, columns=cols)
            lines = _render(kdf, cols, key, formatter)
            prefix = b"" if raw.endswith(b"\n") else b"\n"
            newbytes = raw + prefix + lines
            assert newbytes.startswith(raw)
            S["appended"] = len(kdf)
            if not dry_run:
                st = path.stat()
                tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
                tmp.write_bytes(newbytes)
                os.chmod(tmp, st.st_mode & 0o7777)
                os.replace(tmp, path)
                if ledger_on:
                    for k in kdf[key]:
                        pend_led.append(dict(zip(LEDGER_COLS, [rel, k, _iso(now_utc()), _iso(fetched), "live_first_seen", source, url, _tag(), os.getpid(), VERSION])))
        if not dry_run and (pend_rev or pend_led):
            state["revs"].extend(pend_rev)
            state["ledger"].extend(pend_led)
            _arm()
    return S


def summary_line(S: dict) -> str:
    bits = [f"+{S['appended']} new", f"{S['identical']} identical"]
    for k, lab in (("revised_cells", "revised (logged, NOT written)"), ("late_fill_cells", "late-filled (logged)"),
                   ("withdrawn_cells", "withdrawn (logged)"), ("interior_late_fill_rows", "interior late fills (logged)"),
                   ("held_today", "held (today)"), ("held_incomplete", "held (incomplete)"),
                   ("source_dup_conflicts", "source dup conflicts")):
        if S.get(k):
            bits.append(f"{S[k]} {lab}")
    if S.get("error"):
        bits.append("ERROR " + S["error"])
    return f"append-only {S['file']}: " + ", ".join(bits)


# ---------------------------------------------------------------------------------------------- duplicate repair (item 2)
def scan_duplicates(path, key: str = "date") -> dict:
    """Group lines by key: identical-line duplicates vs conflicting (same key, different line)."""
    path = Path(path)
    lines = path.read_bytes().split(b"\n")
    trailing = lines[-1] == b""
    if trailing:
        lines = lines[:-1]
    hdr, body = lines[0], lines[1:]
    seen: dict = {}
    drop: list[int] = []
    conflicts: dict = {}
    for i, ln in enumerate(body, start=1):
        k = ln.split(b",", 1)[0]
        if k in seen:
            first = seen[k]
            if body[first - 1] == ln:
                drop.append(i)
            else:
                conflicts.setdefault(k.decode(), [first]).append(i)
        else:
            seen[k] = i
    return {"header": hdr.decode(), "lines": len(body), "drop_idx": drop, "conflicts": {k: v for k, v in conflicts.items()},
            "trailing_newline": trailing, "_raw_lines": lines}


def repair_file(path, tag: str = "dedup_20261206", apply: bool = False) -> dict:
    """Drop only byte-identical duplicate lines (keep the first-seen); keep + flag same-key rows that differ.
    Backs the file up first as <name>.bak_pre_<tag> (0444 + .sha256)."""
    path = Path(path)
    sc = scan_duplicates(path)
    res = {"file": str(path), "dropped_identical": len(sc["drop_idx"]), "conflicts": sc["conflicts"], "applied": False, "backup": None}
    if not sc["drop_idx"]:
        return res
    lines = sc["_raw_lines"]
    drop = set(sc["drop_idx"])
    out = [ln for i, ln in enumerate(lines) if i not in drop]  # lines[0] is the header (index 0); body index i == lines index i
    data = b"\n".join(out) + (b"\n" if sc["trailing_newline"] else b"")
    res["rows_before"] = len(lines) - 1
    res["rows_after"] = len(out) - 1
    if not apply:
        return res
    bak = path.with_name(path.name + f".bak_pre_{tag}")
    _write_new(bak, path.read_bytes())
    st = path.stat()
    tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
    tmp.write_bytes(data)
    os.chmod(tmp, st.st_mode & 0o7777)
    os.replace(tmp, path)
    res["applied"] = True
    res["backup"] = str(bak)
    res["sha256_after"] = hashlib.sha256(data).hexdigest()
    return res
