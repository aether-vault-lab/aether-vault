"""Run gates (plan 9.9, 9.14, 17, 19): the frozen plan sha is read from the manifest, never from code."""
from __future__ import annotations
import hashlib, json, os
from pathlib import Path
from . import constants as K


class GateError(RuntimeError):
    pass


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def records(manifest=K.MANIFEST):
    return [json.loads(l) for l in Path(manifest).read_bytes().splitlines() if l.strip()]


def raw_lines(manifest=K.MANIFEST):
    return [l for l in Path(manifest).read_bytes().splitlines() if l.strip()]


R2_UNUSED = "if round 1 PASSES, every R2-k output is NOT FOR SELECTION and unused"


def decision_record(p1dir) -> dict:
    """The CS ROUND DECISION record body, copied mechanically from the phase-1 files (the Coordinator copies fields, never judgement).
    Fields required by plan 9.14 / AA-11 P-8 and checked by check('holdout')."""
    p1 = Path(p1dir); sel = json.loads((p1 / "selection.json").read_text()); trig = json.loads((p1 / "trigger.json").read_text())
    return {"entry": K.REC_DECISION + " cycle-signal plan v0.3", "final": sel["final"], "trigger": trig["trigger"],
            "S_round1": sel["S_round1"], "S_round2": sel["S_round2"], "k_star": sel["k_star"], "adopted": sel["adopted"],
            "selection_sha256": sha(p1 / "selection.json"), "trigger_sha256": sha(p1 / "trigger.json"),
            "phase1_sha256sums_sha256": sha(p1 / "SHA256SUMS"), "r2_outputs_statement": R2_UNUSED,
            "holdout": "scored once at phase 3 on the final candidate; holdout CONSUMED at phase 3 for any future plan; nothing follows"
                       + ("; result DESCRIPTIVE, NOT A TEST (candidate FAILED C3)" if str(sel["final"]["status"]).startswith("FAILED") else "")}


def find(recs, prefix):
    return [r for r in recs if str(r.get("entry", "")).startswith(prefix)]


def frozen_plan_sha(recs) -> str:
    fr = find(recs, K.REC_FROZEN)
    if not fr:
        raise GateError(f"no '{K.REC_FROZEN}' record")
    plan = fr[-1].get("plan", {})
    sup = fr[-1].get("supersedes", {})
    if sup.get("line_sha256") != K.L46_LINE_SHA or sup.get("plan_sha256") != K.L46_PLAN_SHA:
        raise GateError("CS V03 FROZEN must supersede L46 by reference")
    return plan["sha256"]


def check(phase: str, manifest=K.MANIFEST, root=K.ROOT, results=K.RESULTS) -> dict:
    """Refuse unless every record the phase needs exists and the plan on disk equals the frozen sha."""
    recs = records(manifest)
    want = frozen_plan_sha(recs)
    disk = sha(Path(root) / K.PLAN)
    if disk != want:
        raise GateError(f"plan sha on disk {disk[:12]} != frozen {want[:12]}")
    own = find(recs, K.REC_OWNER)
    if not own or own[-1].get("plan_sha256") != want:
        raise GateError(f"no '{K.REC_OWNER}' citing plan sha {want[:12]}")
    cf = find(recs, K.REC_CODE)
    if not cf:
        raise GateError(f"no '{K.REC_CODE}' record")
    for f, v in cf[-1].get("files", {}).items():
        if sha(Path(root) / f) != v["sha256"]:
            raise GateError(f"code drift: {f}")
    lines = raw_lines(manifest)
    cf_line = [l for l, r in zip(lines, recs) if str(r.get("entry", "")).startswith(K.REC_CODE)][-1]
    cf_sha = hashlib.sha256(cf_line).hexdigest()
    rv = find(recs, K.REC_REVIEW)
    if not rv or rv[-1].get("code_frozen_line_sha256") != cf_sha:
        raise GateError(f"no Auditor '{K.REC_REVIEW}' citing the CS V03 CODE FROZEN line sha {cf_sha[:12]}")
    tr = cf[-1].get("files", {}).get(K.TRIALS) or find(recs, K.REC_FROZEN)[-1].get("files", {}).get(K.TRIALS)
    if not tr or sha(Path(root) / K.TRIALS) != tr["sha256"]:
        raise GateError("trials file not pinned or drifted")
    dec = find(recs, K.REC_DECISION)
    p1 = Path(results) / "phase1"; ho = Path(results) / "holdout"
    if phase == "round1":
        if p1.exists() or find(recs, K.REC_RUN + " PHASE1"):
            raise GateError("run-once: phase 1 already ran")
        if dec:
            raise GateError("a CS ROUND DECISION exists before phase 1")
    elif phase == "holdout":
        if not dec:
            raise GateError("no 'CS ROUND DECISION' record: the holdout stays sealed")
        d = dec[-1]
        for fld in ("final", "selection_sha256", "trigger_sha256", "phase1_sha256sums_sha256", "r2_outputs_statement", "holdout"):
            if fld not in d:
                raise GateError(f"CS ROUND DECISION lacks field '{fld}'")
        for fname, fld in (("selection.json", "selection_sha256"), ("trigger.json", "trigger_sha256"), ("SHA256SUMS", "phase1_sha256sums_sha256")):
            if not (p1 / fname).exists() or sha(p1 / fname) != d[fld]:
                raise GateError(f"CS ROUND DECISION does not match results/cs_v03/phase1/{fname}")
        sums = {ln.split("  ", 1)[1]: ln.split("  ", 1)[0] for ln in (p1 / "SHA256SUMS").read_text().splitlines() if ln.strip()}
        for fname, v in sums.items():
            if not (p1 / fname).exists() or sha(p1 / fname) != v:
                raise GateError(f"phase-1 file drifted from SHA256SUMS: {fname}")
        if json.loads((p1 / "selection.json").read_text()).get("final") != d["final"]:
            raise GateError("CS ROUND DECISION final candidate differs from selection.json")
        if ho.exists():
            raise GateError("run-once: the holdout was already scored")
    else:
        raise GateError(f"unknown phase {phase}")
    return dict(plan_sha=want, decision=dec[-1] if dec else None)


def write_x(path: Path, data: bytes):
    """Exclusive create, then 0444 (W-1)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as f:
        f.write(data)
    os.chmod(path, 0o444)
