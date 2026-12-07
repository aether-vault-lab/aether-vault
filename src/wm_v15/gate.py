"""Real-data run gate (manifest L39 run_rules, L40 'WM CORRECTION L37 L39', Auditor frozen-review N1/N2).
The real-data mode refuses unless ALL of the following hold, looking only at records whose 'entry' starts with 'WM '
(never at entries starting 'FROZEN', which resolve to the v6.3 r5 record):
  1. the hash chain verifies (src/verify_manifest_v63.verify, files checked against disk);
  2. the latest 'WM FROZEN' record that carries a 'prereg' pins PLAN_SHA256, and the plan file on disk has that sha;
  3. a 'WM OWNER RUN OK' record names that WM FROZEN line (wm_frozen_line_sha256);
  4. a 'WM CORRECTION' record corrects that WM FROZEN line and that OWNER RUN OK line (corrects.L37/L39_line_sha256)
     and carries the owner's card answer (N1_owner_run_ok.owner_card_answer);
  5. a 'WM CODE FROZEN' record, later than 2-4, whose 'files' pin every path in required() (code, reused code, tests,
     test logs, interpretations note, frozen inputs incl. the panel and panel_manifest.json) and the snapshot universe
     digest, each with the sha256 now on disk;
  6. no 'WM RESULTS' record exists yet (exactly one real-data run).
"""
from __future__ import annotations
import hashlib, json, sys
from pathlib import Path

from . import constants as K

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "prereg-registry" / "MANIFEST.jsonl"

CODE_SET = [
    "src/wm_v15/__init__.py", "src/wm_v15/constants.py", "src/wm_v15/data.py", "src/wm_v15/features.py",
    "src/wm_v15/signals.py", "src/wm_v15/regime.py", "src/wm_v15/book.py", "src/wm_v15/stats.py", "src/wm_v15/gate.py",
    "src/wm_v15/pipeline.py", "src/wm_v15/synthetic.py", "src/run_wm_v15.py",
    # reused, unmodified project code the pipeline imports or mirrors (pinned so it cannot drift before the run)
    "src/allcoin_features.py", "src/data_v63.py", "src/strategy_v5.py", "src/strategy.py", "src/cycle.py",
    "src/run_v63.py", "src/engine.py", "src/optimize.py", "src/config.py", "src/signals_v63.py", "src/strategy_v63.py",
    "src/strategy_v61.py", "src/features.py", "src/verify_manifest_v63.py", "src/edge_v1.py", "src/monitor.py",
    "src/veto_layer.py", "src/universe_tiers.py", "src/fund_snapshots.py", "src/staking_tracker.py",
    "results/v5/walkforward_schedules.csv", "results/v5/sample_run_2020_model.json",
    "tests/test_wm_v15_lookahead.py", "tests/test_wm_v15_determinism.py", "tests/test_wm_v15_identity.py",
    "tests/test_wm_v15_gate.py",
]
SNAP = "history/snapshots/wm_v15_code_frozen"
NOTE = "research/WM_V15_INTERPRETATIONS.md"
DIGEST_SUFFIX = "/cb_*.csv (combined digest: sha256 of sorted 'name  sha256' lines)"
UNIV_KEY = SNAP + "/universe" + DIGEST_SUFFIX         # same combined-digest convention as src/verify_manifest_v63.py


def data_set(root: Path = ROOT) -> list[str]:
    """Frozen inputs pinned file by file (the 477 snapshot cb_*.csv are pinned by UNIV_KEY's combined digest)."""
    s = sorted(str(p.relative_to(root)) for p in (root / SNAP).rglob("*")
               if p.is_file() and p.parent != root / SNAP / "universe")
    return s + ["history/snapshots/wm_v15_frozen/cb_BTC.csv", "research/wm_universe_v1.csv",
                "audits/wm_split_v07/discovery_tokens.txt", "audits/wm_split_v07/holdout_tokens.txt", K.PLAN_PATH]


def log_set(root: Path = ROOT) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in (root / "tests" / "logs").glob("test_wm_v15_*.log"))


def universe_digest(root: Path = ROOT):
    fs = sorted((root / SNAP / "universe").glob("cb_*.csv"))
    return len(fs), hashlib.sha256("".join(f"{f.name}  {sha(f)}\n" for f in fs).encode()).hexdigest()


def required(root: Path = ROOT) -> list[str]:
    return CODE_SET + data_set(root) + log_set(root) + [NOTE]


def code_frozen_files(root: Path = ROOT) -> dict:
    """The 'files' map a WM CODE FROZEN record must carry (used to write the record and by the tests)."""
    import datetime, os
    out = {}
    for rel in required(root):
        p = root / rel
        out[rel] = {"sha256": sha(p), "mtime": datetime.datetime.fromtimestamp(os.stat(p).st_mtime).astimezone()
                    .isoformat(timespec="seconds")}
    n, d = universe_digest(root)
    out[UNIV_KEY] = {"sha256": d, "n_files": n}
    return out


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _records(path):
    lines = Path(path).read_bytes().splitlines()
    return lines, [json.loads(l) for l in lines]


def check(path: Path = MANIFEST, root: Path = ROOT, verify_chain: bool = True) -> tuple[bool, list[str], dict]:
    errs, info = [], {}
    try:
        lines, recs = _records(path)
    except Exception as e:                                       # noqa: BLE001
        return False, [f"manifest unreadable: {e}"], info
    if verify_chain:
        sys.path.insert(0, str(root / "src"))
        import verify_manifest_v63 as VM
        ok, msg = VM.verify(path=path)
        info["verifier"] = msg
        if not ok:
            errs.append("verifier: " + msg.splitlines()[0])
    lsha = [hashlib.sha256(l).hexdigest() for l in lines]
    wm = [(i, r) for i, r in enumerate(recs) if str(r.get("entry", "")).startswith("WM ")]
    fz = [(i, r) for i, r in wm if str(r["entry"]).startswith("WM FROZEN") and isinstance(r.get("prereg"), dict)]
    if not fz:
        errs.append("no 'WM FROZEN' record with a prereg"); return False, errs, info
    fi, fr = fz[-1]
    if fr["prereg"].get("sha256") != K.PLAN_SHA256:
        errs.append("latest WM FROZEN does not pin the v1.5 plan sha")
    plan = root / K.PLAN_PATH
    if not plan.exists() or sha(plan) != K.PLAN_SHA256:
        errs.append("plan file on disk does not match the pinned sha")
    info["wm_frozen"] = (fi + 1, lsha[fi])
    ok_ = [(i, r) for i, r in wm if str(r["entry"]).startswith("WM OWNER RUN OK") and r.get("wm_frozen_line_sha256") == lsha[fi]]
    if not ok_:
        errs.append("no 'WM OWNER RUN OK' record naming the WM FROZEN line"); return False, errs, info
    oi, _ = ok_[-1]
    info["owner_run_ok"] = (oi + 1, lsha[oi])
    co = [(i, r) for i, r in wm if str(r["entry"]).startswith("WM CORRECTION")
          and (r.get("corrects") or {}).get("L37_line_sha256") == lsha[fi]
          and (r.get("corrects") or {}).get("L39_line_sha256") == lsha[oi]
          and (r.get("N1_owner_run_ok") or {}).get("owner_card_answer")]
    if not co:
        errs.append("no 'WM CORRECTION' record correcting the WM FROZEN and WM OWNER RUN OK lines"); return False, errs, info
    ci, _ = co[-1]
    info["correction"] = (ci + 1, lsha[ci])
    cf = [(i, r) for i, r in wm if str(r["entry"]).startswith("WM CODE FROZEN")]
    if not cf:
        errs.append("no 'WM CODE FROZEN' record"); return False, errs, info
    zi, zr = cf[-1]
    info["code_frozen"] = (zi + 1, lsha[zi])
    if zi < max(fi, oi, ci):
        errs.append("WM CODE FROZEN precedes the WM FROZEN / OWNER RUN OK / CORRECTION records")
    pins = zr.get("files") or {}
    req = required(root)
    if len(log_set(root)) < 4:
        errs.append("test logs missing under tests/logs/")
    for rel in req:
        if rel not in pins:
            errs.append(f"WM CODE FROZEN does not pin {rel}"); continue
        p = root / rel
        if not p.exists():
            errs.append(f"{rel}: missing on disk"); continue
        if sha(p) != pins[rel]["sha256"]:
            errs.append(f"{rel}: sha256 differs from WM CODE FROZEN")
    n, d = universe_digest(root)
    u = pins.get(UNIV_KEY)
    if not u or u.get("sha256") != d or u.get("n_files") != n:
        errs.append("snapshot universe cb_*.csv digest differs from WM CODE FROZEN (or is not pinned)")
    if any(str(r["entry"]).startswith("WM RESULTS") for _, r in wm):
        errs.append("a 'WM RESULTS' record already exists: the one real-data run has been used")
    return not errs, errs, info
