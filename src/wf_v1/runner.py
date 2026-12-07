"""Walk-forward runner (plan 3-10). The first statement of run() is the guards gate; nothing is read before it passes.
The entry point takes no position or balance parameter: every book starts at NAV 10000.0 USD, units 0 (sensitivities
start 100% BTC by name). Outputs are exclusive-create, mode 0444, with a SHA256SUMS file."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as K


class RunRefused(RuntimeError):
    pass


def preflight(ctx=None) -> dict:
    """Checks that need no market data: no open placeholders; the ten DE pins match their two manifests."""
    from . import inputs as IO
    ctx = ctx or IO.Ctx()
    op = K.open_placeholders(ctx.pins)
    if op:
        raise RunRefused(f"open placeholders: {op}")
    for f, s in K.WM15_FROZEN.items():                     # MUST 3: wm_v15 files frozen at MANIFEST L41
        if hashlib.sha256((K.ROOT / f).read_bytes()).hexdigest() != s:
            raise RunRefused(f"sha drift vs MANIFEST L{K.WM15_FROZEN_LINE}: {f}")
    return IO.verify_pin_manifests(ctx)


OWNER_OK_FIELDS = ("plan_sha256", "code_frozen_line_sha256", "owner_words_verbatim", "owner_words_source")


def _owner_ok(plan_sha: str, manifest=None):
    """the owner's own OK (record form accepted by the Auditor, 8:09 PM ruling): an OWNER_RUN_OK manifest record AFTER the last
    AUDITOR SIGNOFF scope=FREEZE for this plan, carrying plan_sha256 (this plan), code_frozen_line_sha256 (the sha256 of
    the CODE_FROZEN manifest line for this plan that precedes the sign-off), owner_words_verbatim (the owner's words, quoted
    verbatim, non-empty) and owner_words_source (where and when he said them, non-empty). Returns that record or None."""
    from guards.manifest import MANIFEST, records, raw_lines, sha_bytes
    from guards.types import is_type
    path = manifest or MANIFEST
    recs, lines = records(path), raw_lines(path)
    fz = [i for i, r in enumerate(recs) if is_type(r, "AUDITOR_FREEZE_OK") and r.get("plan_sha256") == plan_sha]
    if not fz:
        return None
    cf = [i for i, r in enumerate(recs[:fz[-1]]) if r.get("record_type") == "CODE_FROZEN" and r.get("plan_sha256") == plan_sha]
    if not cf:
        return None
    cf_sha = sha_bytes(lines[cf[-1]])
    for r in reversed(recs[fz[-1] + 1:]):
        if r.get("record_type") != "OWNER_RUN_OK" or r.get("plan_sha256") != plan_sha:
            continue
        words, src = r.get("owner_words_verbatim"), r.get("owner_words_source")
        if r.get("code_frozen_line_sha256") == cf_sha and isinstance(words, str) and words.strip() \
                and isinstance(src, str) and src.strip():
            return r
    return None


def run(out_dir: str, _gate=None, _require=None, ctx=None, _compute=None, _first=None) -> dict:
    from guards import run_gate, require_procedure, official_breakdown
    ev = (_gate or run_gate)("walkforward", prefix=K.MANIFEST_PREFIX)
    tip = ev.get("ledger_tip_sha256")
    for tid, arm, lam, h in K.PROCEDURES:
        spec = K.procedure_spec(arm, lam)
        (_require or require_procedure)(spec, tip=tip)
    from . import inputs as IO, held as HD, voters as VT
    ctx = ctx or IO.Ctx()
    preflight(ctx)
    auth = {"gate": ev, "owner_ok": _owner_ok(ev.get("plan_sha256"))}
    first = (_first or HD.first_steps_real)(ctx, auth, VT.calendar())   # held first steps; any failure aborts
    res = (_compute or compute_all)(ctx)
    res["held_first_steps"] = first                          # hashed into the run record (SHA256SUMS)
    return write_outputs(out_dir, res)


def compute_all(ctx=None, cal=None, lambdas=None, secondary=True, sd_options=True) -> dict:
    """The full computation. On real history it is reached only through run() after the gate; tests call it on
    synthetic fixture repos (short calendars). Every book listed in plan 9-10 is produced; only the selected primary
    lambda = 25 stream enters the pass criteria."""
    from . import inputs as IO, voters as VT, engine as EN, walkforward as WF, peers as PR, stats as ST
    ctx = ctx or IO.Ctx()
    inp = VT.load_inputs(ctx)
    cal = VT.calendar() if cal is None else cal
    V = VT.compute(inp, cal)
    mkt = EN.Market.build(cal, {a: inp["candles"][a] for a in ("BTC", "ETH", "SOL") if a in inp["candles"]}, inp["dtb3"])
    eng = EN.Engine(mkt, V)
    lambdas = K.LAMBDAS_BP if lambdas is None else lambdas
    out = {"labels": {"kraken_zeros": K.KRAKEN_ZERO_LABEL, "kraken_zero_sensitivity": K.KRAKEN_ZERO_SENS_NAME},
           "streams": {}, "books": {}, "peers": {}, "stats": {}, "interpretations": dict(EN.INTERPRETATIONS)}

    def summarise(res, bl):
        r = WF.oos_returns(res, cal, bl)
        return dict(nav=[float(x) for x in res.nav], oos_returns=[float(x) for x in r],
                    sells_by_year=WF.sells_by_year(res.fills, cal),
                    orders_by_year=_orders_by_year(res.fills, cal), n_fills=len(res.fills))

    bl = WF.blocks(cal)
    lo, hi = bl[0][0], bl[-1][1]
    bh = PR.buy_hold(mkt, "BTC", lo, hi)
    r_bh = np.diff(np.log(bh))
    choices = {}
    for lam in lambdas:
        tid = next(t for t, arm, l, _h in K.PROCEDURES if arm == "primary" and l == lam)
        log = []
        b, ch = WF.walk_forward(eng, cal, lam, log=log)
        choices[lam] = ch
        res = WF.stitched(eng, cal, b, ch)
        s = summarise(res, b)
        s["choices"] = [dict(block=str(cal[x[0]].date()), setting=list(map(str, c.key())), inner_tail=t) for x, (c, t) in zip(b, ch)]
        s["flip_rates"] = ST.flip_rates(ch)
        s["selection_log"] = log
        out["streams"][tid] = s
    ch25 = choices.get(K.PRIMARY_LAMBDA)
    if ch25 is not None:
        books = {
            "start_btc_2015": WF.stitched(eng, cal, bl, ch25, start="btc"),
            "start_btc_2018": WF.stitched(eng, cal, bl, ch25, start="btc_oos"),
            "fill_t1_close": WF.stitched(eng, cal, bl, ch25, fill_at="close"),
            "vii_1_sol_excluded": WF.stitched(EN.Engine(mkt, V, assets=("BTC", "ETH")), cal, bl, ch25),
            "vii_2_eth_excluded": WF.stitched(EN.Engine(mkt, V, assets=("BTC", "SOL")), cal, bl, ch25),
            "vii_3_fees_1pct": WF.stitched(EN.Engine(mkt, V, cost=0.010), cal, bl, ch25),
            "vii_5_btc_usd_only": WF.stitched(EN.Engine(mkt, V, assets=("BTC",)), cal, bl, ch25),
            "cost_0p25pct": WF.stitched(EN.Engine(mkt, V, cost=0.0025), cal, bl, ch25),
            "h0_fixed": WF.stitched(eng, cal, bl, [(EN.Settings(c.top, c.bot, 0, c.b2), t) for c, t in ch25]),
        }
        Vc4 = _with_ero(V, (V.meta["c1"].astype(int) + V.meta["c2"].astype(int) + V.meta["c3"].astype(int) + V.c4.astype(int)) >= 3)
        books["c4_added"] = WF.stitched(EN.Engine(mkt, Vc4), cal, bl, ch25)
        b3, ch3 = WF.walk_forward(eng, cal, K.PRIMARY_LAMBDA, drop=("V5T", "V5B"))
        books["S3_v5_off"] = WF.stitched(eng, cal, b3, ch3, drop=("V5T", "V5B"))
        Vkz = VT.compute(inp, cal, zero_class=K.KRAKEN_ZERO_SENS_MISSING)
        books["S_KZ_kraken_zeros_missing"] = WF.stitched(EN.Engine(mkt, Vkz), cal, bl, ch25)
        for lag in K.E3_SENS_LAGS_H:
            books[f"e3_lag_{lag}h"] = WF.stitched(EN.Engine(mkt, VT.compute(inp, cal, e3_lag_h=lag)), cal, bl, ch25)
        for k, r in books.items():
            out["books"][k] = summarise(r, bl)
        a = ST.active(out["streams"][next(t for t, arm, l, _ in K.PROCEDURES if arm == "primary" and l == K.PRIMARY_LAMBDA)]["oos_returns"], r_bh)
        sd_list = []
        if sd_options:
            for opt in K.SEARCH_SPACE_21:
                s = EN.Settings()
                if opt.startswith("T"):
                    s.top = opt
                elif opt.startswith("B"):
                    s.bot = opt
                else:
                    s.h = int(opt[1])
                rr = eng.run([(lo, s)], lo, hi, start="cash", log_decisions=False)
                sd_list.append(ST.active_sharpe_yr(np.diff(np.log(rr.nav)) - r_bh))
        from guards import read_N_bar
        sd = ST.sd_trials(sd_list) if sd_list else K.SD_FLOOR
        N = int(read_N_bar())
        out["stats"] = dict(T=int(len(a)), N=N, sd_yr=sd, bar=ST.bar(N, len(a), sd), active_sharpe=ST.active_sharpe_yr(a),
                            dsr=ST.dsr(a, N, sd), p=ST.boot_p(a), active_log_wealth=float(np.sum(a)),
                            option_sharpes=sd_list)
    out["peers"] = dict(btc_bh=[float(x) for x in bh], cash=[float(x) for x in PR.cash(mkt, lo, hi)])
    if "ETH" in mkt.open:
        out["peers"]["eth_bh"] = [float(x) for x in PR.buy_hold(mkt, "ETH", lo, hi)]
    sol0 = cal.get_indexer([pd.Timestamp("2022-01-03")])[0] if "SOL" in mkt.open else -1
    if sol0 >= 0:
        out["peers"]["sol_bh"] = [float(x) for x in PR.buy_hold(mkt, "SOL", sol0, hi)]
    if secondary:
        mem, intervals = IO.load_universe_asof(ctx)
        alts = sorted({a for s in mem.values() for a in s} & set(IO.candle_tickers(ctx)))
        cand = {a: IO.load_candles(ctx, a) for a in set(alts) | {"BTC", "ETH", "SOL"}}
        mk2 = EN.Market.build(cal, cand, inp["dtb3"])
        from .secondary import Secondary
        sec = Secondary(cal, cand, {d: s - {"BTC", "ETH", "SOL"} for d, s in mem.items()}, mk2.dv30, intervals)
        e2 = EN.Engine(mk2, V, secondary=sec)
        b2, ch2 = WF.walk_forward(e2, cal, 25, arm="secondary")
        out["streams"]["WF10-P5-lam25-secondary"] = summarise(WF.stitched(e2, cal, b2, ch2, arm="secondary"), b2)
        Fb = None
        from .pure_blocks import score_frame
        Fb = score_frame(cand["BTC"], None)
        views = {a: PR.CoinView(cal, cand[a], Fb) for a in cand}
        nav_bl, fills_bl = PR.b_ledger(cal, views, mem, lo, hi, delist_idx=sec.delist_idx)
        out["peers"]["b_ledger"] = [float(x) for x in nav_bl]
    return out


def _with_ero(V, ero):
    import copy
    W = copy.copy(V)
    W.ero = np.asarray(ero, bool)
    return W


def _orders_by_year(fills, cal) -> dict:
    out = {}
    for f in fills:
        y = cal[f["i"]].year
        out[y] = out.get(y, 0) + 1
    return out


def write_outputs(out_dir: str, res: dict) -> dict:
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=False)
    sums = []
    for name, obj in sorted(res.items()):
        b = json.dumps(obj, sort_keys=True, default=str).encode()
        p = d / f"{name}.json"
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        with os.fdopen(fd, "wb") as fh:
            fh.write(b)
        sums.append(f"{hashlib.sha256(b).hexdigest()}  {p.name}")
    s = ("\n".join(sums) + "\n").encode()
    fd = os.open(d / "SHA256SUMS", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
    with os.fdopen(fd, "wb") as fh:
        fh.write(s)
    return {"dir": str(d), "sums": sums}
