"""Research / paper book (plan sections 3.2-3.6, 5.5 embargo, 6.3 fills): rotation allocator with W1 weights,
conviction-scaled tranches, t+2-open fills on real candles, B8 participation, B9 waits, B17/B18 delist haircut, RL1 re-list
wait, T-bill cash. Pre-tax (Taxes = 0, plan 3.4). Deterministic: no randomness, fixed iteration order."""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_EVEN
import numpy as np
import pandas as pd

from . import constants as K
from .regime import RISK_OFF, BTC_LED, ALT_ROT
from .signals import EARLY, INZONE, MOVED

def round_w(x: float) -> float:
    """Target weights rounded half-even to 4 decimals (plan 3.6)."""
    return float(Decimal(repr(float(x))).quantize(Decimal("0.0001"), rounding=ROUND_HALF_EVEN))


def fval(p, strength, confirm, agree, stage):
    V = (float(np.clip(strength, 0, 1)) + float(np.clip(confirm, 0, 1)) + float(np.clip(agree, 0, 1))) / 3.0
    q = {EARLY: p["Q2"], INZONE: p["Q3"], MOVED: p["Q4"]}[stage]
    return float(np.clip(p["Q1"] + (q - p["Q1"]) * V, p["Q1"], 1.0))


@dataclass
class Opts:
    arm: str = "MR"                  # MR | MOM | COMBO | BH | V5
    cand: str = "disc"               # candidate alt role: disc (official) | hold (token-holdout path)
    variant: str | None = None       # None (E0 / official) | QIV | R1 | R3 | QTO | GATED
    fill: str = "open2"              # open2 (primary t+2 open) | close1 (t+1 close) | open1 (t+1 open, optimistic)
    slip_mult: float = 1.0           # SX1 = 2, SX2 = 3
    slip_volz_mult: float = 1.0      # stress only on fill days with vol_z >= Z8
    start_cash: bool = False         # report-only start-in-cash sensitivity
    v5_seed: int | None = None       # benchmark: v5 cycle-only seed
    record: bool = True


class Order:
    __slots__ = ("side", "kind", "j", "units", "dollars", "sig_i", "due_i", "tried", "dest", "regime", "stage", "id")

    def __init__(self, side, kind, j, sig_i, due_i, units=0.0, dollars=0.0, dest=None, regime=None, stage=None, oid=0):
        self.side, self.kind, self.j, self.sig_i, self.due_i = side, kind, j, sig_i, due_i
        self.units, self.dollars, self.tried, self.dest, self.regime, self.stage, self.id = units, dollars, 0, dest, regime, stage, oid


class Book:
    def __init__(self, P, sig, reg, p: dict, opts: Opts, gate=None):
        self.P, self.sig, self.reg, self.p, self.o = P, sig, reg, dict(p), opts
        self.gate = gate
        nD, nA = P.C.shape
        self.nA = nA
        if opts.arm not in ("BH", "V5"):
            self._static()

    # ------------------------------------------------------------------ static eligibility masks (data <= t per row)
    def _static(self):
        P, s, r, p, o = self.P, self.sig, self.reg, self.p, self.o
        cand = (P.role == o.cand)[None, :]
        age = r["age"]
        base = cand & P.real & P.listed & (age >= p["B10"]) & (P.nreal >= p["CL1"])
        with np.errstate(invalid="ignore"):
            mr = (base & np.isfinite(P.feats["px_ma200"]) & np.isfinite(s["B"]) & (s["B"] >= p["Z4"])
                  & (s["bcount"] >= p["Z10"]) & ((s["bstage"] == EARLY) | (s["bstage"] == INZONE)) & (s["Bdef_n"] >= p["CL2"]))
        if o.arm == "COMBO":
            # bottom-quintile filter on the then-eligible DISCOVERY set (never computed on holdout tokens)
            dbase = ((P.role == "disc")[None, :] & P.real & P.listed & (age >= p["B10"]) & (P.nreal >= p["CL1"])
                     & np.isfinite(P.feats["px_ma200"]) & np.isfinite(s["B"]) & (s["B"] >= p["Z4"]) & (s["bcount"] >= p["Z10"])
                     & ((s["bstage"] == EARLY) | (s["bstage"] == INZONE)) & (s["Bdef_n"] >= p["CL2"]))
            rs = s["rs_btc_30"]
            keep = np.zeros_like(mr)
            for i in np.nonzero(mr.any(axis=1))[0]:
                v = rs[i, dbase[i]]; v = v[np.isfinite(v)]
                if len(v) == 0:
                    continue
                q = np.percentile(v, 100 * p["C1"])
                keep[i] = np.isfinite(rs[i]) & (rs[i] >= q)
            mr = mr & keep
        if o.arm == "MOM":
            el = base & s["mom_entry"]
            score = s["mom_s"]
        else:
            el = mr
            score = s["B"]
        self.el_alt = el
        self.score = np.where(el, np.nan_to_num(score), 0.0)
        self.btc_el = P.real[:, 0] & ~r["btc_sell"]

    # ------------------------------------------------------------------ costs
    def cost(self, i, j, sig_day=False):
        p = self.p
        if j == 0:
            slip = p["B14"]
        else:
            dv = self.P.feats["dv30_med"][i, j]
            slip = p["B16"] if not np.isfinite(dv) else p["B14"] if dv >= K.LIQ_HI else p["B15"] if dv >= K.LIQ_MID else p["B16"]
        m = self.o.slip_mult
        if not sig_day and self.o.slip_volz_mult != 1.0:
            vz = self.P.feats["vol_z"][i, j]
            if np.isfinite(vz) and vz >= p["Z8"]:
                m *= self.o.slip_volz_mult
        return p["B13"] + slip * m

    # ------------------------------------------------------------------ run
    def run(self, start: str, end: str):
        P, p, o, s, r = self.P, self.p, self.o, self.sig, self.reg
        i0 = int(P.dates.get_loc(pd.Timestamp(start))); i1 = int(P.dates.get_loc(pd.Timestamp(end)))
        nA = self.nA
        units = np.zeros(nA); cash = 0.0
        px0 = P.lastc[i0, 0]
        if o.start_cash:
            cash = K.START_NAV
        else:
            units[0] = K.START_NAV / px0              # 100% BTC marked at the start day's last real close (B1 plumbing)
        orders: list[Order] = []
        oid = 0
        halted = np.zeros(nA, dtype=bool); rl_cnt = np.zeros(nA)
        sz_seen = np.zeros(nA, dtype=bool); t0 = np.full(nA, -1)
        ro_prev = False; k_after = 10**9; had_ro = False
        off = 1 if o.fill in ("close1", "open1") else 2
        fillpx = P.C if o.fill == "close1" else P.O
        n = i1 - i0 + 1
        rec = {k: np.zeros(n) for k in ("nav", "cash", "btc", "turnover", "costs", "hhi", "maxw", "nheld", "haircut")}
        rec["regime"] = r["code"][i0:i1 + 1].copy()
        entries, fills, spells = [], [], {}
        costs_cum = 0.0
        for k, i in enumerate(range(i0, i1 + 1)):
            turn = 0.0; cst = 0.0; hc = 0.0
            # ---------------- 1. fills (sells, then rotate buys, then buys)
            due = [od for od in orders if od.due_i <= i]
            if due:
                keep = [od for od in orders if od.due_i > i]
                sells = [od for od in due if od.side == "S"]
                rbuys = [od for od in due if od.side == "B" and od.kind == "ROT_BUY"]
                buys = [od for od in due if od.side == "B" and od.kind != "ROT_BUY"]
                new_rb = []
                for od in sells:
                    j = od.j
                    if not P.real[i, j]:
                        od.tried += 1
                        if od.tried < p["B9"]:
                            keep.append(od)
                        continue
                    px = fillpx[i, j]
                    cap_u = p["B8"] * P.C[i, j] * P.V[i, j] / px
                    q = min(od.units, units[j], cap_u)
                    if q <= 0:
                        continue
                    c = self.cost(i, j)
                    proceeds = q * px * (1 - c)
                    cash += proceeds; units[j] -= q
                    if units[j] <= 1e-12 * max(1.0, q):
                        units[j] = 0.0
                    turn += q * px; cst += q * px * c
                    self._spell_flow(spells, j, i, sell_frac=q / (q + units[j]) if q + units[j] > 0 else 1.0, proceeds=proceeds)
                    if units[j] == 0.0:
                        self._spell_close(spells, j, entries)
                    if o.record:
                        fills.append((i, j, "SELL", od.kind, q, px, c, od.sig_i))
                    if od.dest is not None:
                        new_rb.append(Order("B", "ROT_BUY", od.dest, od.sig_i, i, dollars=proceeds, regime=od.regime, oid=od.id))
                # rotate buys first (funded by their own proceeds), then BUY/ADD pro-rata on the remaining cash
                for grp in (rbuys + new_rb, buys):
                    live = []
                    for od in grp:
                        if not P.real[i, od.j]:
                            od.tried += 1
                            if od.tried < p["B9"]:
                                keep.append(od)
                            continue
                        live.append(od)
                    want = sum(od.dollars for od in live)
                    scale = 1.0 if want <= cash or want <= 0 else max(cash, 0.0) / want
                    for od in live:
                        j = od.j
                        D = od.dollars * scale
                        D = min(D, p["B8"] * P.C[i, j] * P.V[i, j], max(cash, 0.0))
                        if D <= 0:
                            continue
                        px = fillpx[i, j]; c = self.cost(i, j)
                        was = units[j] > 0
                        units[j] += D * (1 - c) / px; cash -= D
                        turn += D; cst += D * c
                        if not was:
                            t0[j] = i; sz_seen[j] = False
                            entries.append(dict(asset=P.assets[j], j=j, sig_i=od.sig_i, fill_i=i, regime=od.regime,
                                                stage=od.stage, kind=od.kind, cohort=P.cohort[j]))
                            spells[j] = dict(entry=len(entries) - 1, spent=0.0, recv=0.0, sh_units=0.0, sh_recv=0.0)
                        self._spell_flow(spells, j, i, buy=D)
                        if o.record:
                            fills.append((i, j, "BUY", od.kind, D * (1 - c) / px, px, c, od.sig_i))
                orders = keep
            # ---------------- 2. cash yield
            if cash > 0:
                cash += cash * P.ext["rf"][i]
            # ---------------- 3. delist / halt detection (B17 / B18 / HL1), re-list wait (RL1)
            det = r["detect"][i]
            for j in np.nonzero(det)[0]:
                if units[j] > 0:
                    v = units[j] * (1 - p["B18"]) * P.lastc[i, j]
                    hc += units[j] * p["B18"] * P.lastc[i, j]
                    cash += v
                    self._spell_flow(spells, j, i, sell_frac=1.0, proceeds=v)
                    units[j] = 0.0
                    self._spell_close(spells, j, entries)
                    if o.record:
                        fills.append((i, j, "SELL", "DELIST_HAIRCUT", 0.0, (1 - p["B18"]) * P.lastc[i, j], 0.0, i))
                orders = [od for od in orders if od.j != j and od.dest != j]
                halted[j] = True; rl_cnt[j] = 0
            rl_cnt[halted & P.real[i]] += 1
            halted &= ~(rl_cnt >= p["RL1"])
            # ---------------- 4. mark at last real close
            vals = units * np.nan_to_num(P.lastc[i])
            nav = cash + vals.sum()
            costs_cum += cst
            rec["nav"][k], rec["cash"][k], rec["btc"][k] = nav, cash, vals[0]
            rec["turnover"][k], rec["costs"][k], rec["haircut"][k] = turn, cst, hc
            cw = vals / nav if nav > 0 else vals * 0
            rec["hhi"][k] = float((cw ** 2).sum()); rec["maxw"][k] = float(cw.max()) if len(cw) else 0.0
            rec["nheld"][k] = int((units > 0).sum())
            # ---------------- 5. signals at the close of day i (orders fill from i + off)
            if i >= i1:
                continue
            if o.arm == "BH":
                continue
            if o.arm == "V5":
                orders, oid = self._v5_signal(i, i0, units, nav, orders, oid, off)
                continue
            orders, oid, ro_prev, k_after, had_ro = self._signal(i, units, cash, nav, orders, oid, off, halted, sz_seen,
                                                                 t0, ro_prev, k_after, had_ro, spells)
        # mark open spells at the end
        dates = P.dates[i0:i1 + 1]
        for j, sp in list(spells.items()):
            mark = units[j] * np.nan_to_num(P.lastc[i1, j]); sh = sp["sh_units"] * P.lastc[i1, 0]
            e = entries[sp["entry"]]
            e["contrib"] = (sp["recv"] + mark - sp["spent"]) - (sp["sh_recv"] + sh - sp["spent"])
            e["open_at_end"] = True
        res = dict(dates=dates, entries=entries, fills=fills, units_end=units.copy(), cash_end=cash,
                   pending_end=[(od.kind, P.assets[od.j], od.sig_i, od.due_i, od.units, od.dollars) for od in orders], **rec)
        res["nav"] = pd.Series(rec["nav"], index=dates)
        return res

    # ------------------------------------------------------------------ positive-event bookkeeping (descriptive)
    def _spell_flow(self, spells, j, i, buy=0.0, sell_frac=0.0, proceeds=0.0):
        sp = spells.get(j)
        if sp is None:
            return
        btc = self.P.lastc[i, 0]
        if buy:
            sp["spent"] += buy; sp["sh_units"] += buy / btc
        if sell_frac:
            q = sp["sh_units"] * min(sell_frac, 1.0)
            sp["sh_units"] -= q; sp["sh_recv"] += q * btc; sp["recv"] += proceeds

    def _spell_close(self, spells, j, entries):
        sp = spells.pop(j, None)
        if sp is None:
            return
        e = entries[sp["entry"]]
        e["contrib"] = (sp["recv"] - sp["spent"]) - (sp["sh_recv"] - sp["spent"])
        e["open_at_end"] = False

    # ------------------------------------------------------------------ v5 cycle-only benchmark (pinned v5 level path)
    def _v5_signal(self, i, i0, units, nav, orders, oid, off):
        """Benchmark book for one published v5 seed: the pinned v5 cycle layer's BTC exposure level (decided at the close
        of t by src/strategy_v5.CycleAltStrategy, path started 2019-01-01) is traded through this book's plumbing when the
        level changes, on the window's first day, and when BTC weight drifts more than 10% from it (v5's drift rule; I-4). Same fills, fees, slippage and T-bill cash."""
        lev = self.P.ext["v5_levels"][self.o.v5_seed]
        L = lev[i]
        if not np.isfinite(L):
            return orders, oid
        px = self.P.lastc[i, 0]
        changed = i == i0 or not np.isfinite(lev[i - 1]) or L != lev[i - 1]
        if not changed and any(od.j == 0 for od in orders):
            return orders, oid                               # a pending rebalance is still working (t+2 fill)
        if not changed and abs(L - units[0] * px / nav) <= 0.10:
            return orders, oid                               # v5's own BTC drift check (src/strategy_v5.py: > 10%)
        gap = L * nav - units[0] * px
        if abs(gap) < self.p["B19"] * nav:
            return orders, oid
        orders = [od for od in orders if od.j != 0]
        oid += 1
        if gap > 0:
            orders.append(Order("B", "V5", 0, i, i + off, dollars=gap, oid=oid))
        else:
            orders.append(Order("S", "V5", 0, i, i + off, units=-gap / px, oid=oid))
        return orders, oid

    # ------------------------------------------------------------------ the allocator's daily advisory
    def _signal(self, i, units, cash, nav, orders, oid, off, halted, sz_seen, t0, ro_prev, k_after, had_ro, spells):
        P, p, o, s, r = self.P, self.p, self.o, self.sig, self.reg
        code = int(r["code"][i])
        lc = np.nan_to_num(P.lastc[i])
        ps = np.zeros(self.nA)
        for od in orders:
            if od.side == "S":
                ps[od.j] += od.units
        net = units - ps
        S_i, B_i = s["S"][i], s["B"][i]
        inS = np.isfinite(S_i) & (S_i >= p["Z4"])
        heldmask = units > 0
        sz_seen |= heldmask & inS & P.real[i]
        # R-3 staged re-entry counter (RE1)
        if code == RISK_OFF:
            ro_prev, had_ro, k_after = True, True, -1
        else:
            if ro_prev:
                k_after = 0
            elif P.real[i, 0] and k_after < 10**8:
                k_after += 1
            ro_prev = False
        # ---- eligible set E (new money / adds; empty in risk-off)
        E = np.zeros(self.nA, dtype=bool); sc = np.zeros(self.nA)
        if code != RISK_OFF:
            E[:] = self.el_alt[i] & ~halted
            sc[:] = np.where(E, self.score[i], 0.0)
            if self.btc_el[i]:
                E[0] = True; sc[0] = 1.0                      # W2
            if o.variant == "QIV":
                rv = P.feats["rv30"][i]
                Vt = E & (np.arange(self.nA) > 0) & np.isfinite(rv) & (rv > 0)
                if Vt.any():
                    med = float(np.median(rv[Vt]))
                    sc = np.where(Vt, sc * med / np.where(Vt, rv, 1.0), 0.0)
                else:
                    sc = np.zeros(self.nA)
                if E[0]:
                    sc[0] = 1.0
                E = E & ((sc > 0) | (np.arange(self.nA) == 0) & E)
        # ---- exits
        exits = {}
        held = np.nonzero(net > 1e-15)[0]
        if code == RISK_OFF:
            if o.variant == "R3":
                f_ro = 1.0
            else:
                f_ro = fval(p, r["ro_strength"][i], r["ro_confirm"][i], 1.0, MOVED)
            for j in held:
                exits[j] = ("RISKOFF", f_ro, None, MOVED)
        else:
            for j in held:
                if not P.real[i, j]:
                    continue
                ev = self._token_exit(i, j, inS[j], sz_seen[j])
                if o.variant == "QTO" and j > 0 and t0[j] >= 0 and (i - t0[j]) >= p["TO1"] and j in spells:
                    sp = spells[j]                           # plan L437: running cumulative net return S < 0.50
                    if sp["spent"] > 0 and (sp["recv"] + units[j] * lc[j] - sp["spent"]) / sp["spent"] < 0.50:
                        ev = ("TIMEOUT", None, MOVED, 1.0, 1.0)
                if ev is not None:
                    exits[j] = ev
            # destinations for TRIM-type and timeout exits: strictly highest score in E, BTC wins ties, then ASCII
            ex_set = set(exits)
            cands = [j for j in np.nonzero(E)[0] if j not in ex_set]
            final = {}
            for j, ev in exits.items():
                kind, _, stage, strength, conf = ev
                dest = None
                if kind == "TIMEOUT":
                    dest = 0 if E[0] else None               # plan L437: to cash, or to BTC if BTC is W1/W2-eligible
                elif kind == "TRIM":
                    cc = [d for d in cands if d != j]
                    if cc:
                        best = max(sc[d] for d in cc)
                        tie = [d for d in cc if sc[d] == best]
                        dest = 0 if 0 in tie else min(tie, key=lambda d: P.assets[d].encode("ascii"))
                kind2 = ("ROTATE" if dest is not None else ("CASHOUT" if kind == "TIMEOUT" else kind))
                if kind == "TIMEOUT":
                    f = 1.0
                else:
                    agree = self._agree_exit(j, code, dest, i)
                    f = fval(p, strength, conf, agree, stage)
                final[j] = (kind2, f, dest, stage)
            exits = final
        # cancel pending BUY/ADD on any name with a firing exit or risk-off (plan 3.6 state change)
        if code == RISK_OFF:
            orders = [od for od in orders if od.side == "S"]
        elif exits:
            orders = [od for od in orders if not (od.side == "B" and od.j in exits)]
        new = []
        for j, (kind, f, dest, stage) in exits.items():
            q = f * net[j]
            pxj = lc[j]
            if (net[j] - q) * pxj < p["B19"] * nav:
                q = net[j]                                   # dust close-out finishes the exit
            if q * pxj < p["B19"] * nav and q < net[j]:
                continue
            if o.variant == "R1" and kind in ("TRIM", "ROTATE"):
                if q * pxj / nav <= p["CB1"] * self.cost(i, j, sig_day=True):
                    continue
            oid += 1
            new.append(Order("S", kind, j, i, i + off, units=q, dest=dest, regime=code, stage=stage, oid=oid))
        # ---- entries / adds (W1 x tranche), risk-on only
        buys = []
        if code != RISK_OFF:
            Em = [j for j in np.nonzero(E)[0] if j not in exits]
            tot = float(sum(sc[j] for j in Em))
            denom = max(tot, 1.0)
            gamma = 1.0
            if o.variant == "R3" and had_ro:
                gamma = 1 / 3 if k_after < 5 else (2 / 3 if k_after < 10 else 1.0)
            for j in Em:
                w = sc[j] / denom
                if w <= 0:
                    continue
                bst = int(s["bstage"][i, j]) or INZONE
                if j == 0 and o.arm != "MOM" and units[0] <= 0 and int(s["bstage"][i, 0]) == MOVED:
                    continue                                 # no new BUY at stage already-moved (I-7)
                if o.arm == "MOM":
                    strength = s["mom_s"][i, j]; conf = 1.0
                    if j == 0:
                        conf = float(((s["mom_raw"][i, 0] >= p["M1"]) + (P.feats["ext100"][i, 0] <= p["M3"])
                                      + (P.feats["rsi14d"][i, 0] <= p["M4"])) / 3.0)
                else:
                    Bj = B_i[j] if np.isfinite(B_i[j]) else 0.0
                    strength = max(0.0, (Bj - p["Z4"]) / (1 - p["Z4"]))
                    conf = s["bcount"][i, j] / 4.0
                agree = 1.0 if ((j == 0 and code == BTC_LED) or (j > 0 and code == ALT_ROT)) else p["Q5"]
                f = fval(p, strength, conf, agree, bst)
                tw = round_w(w) if o.variant == "R1" else round_w(f * w)
                tw *= gamma
                if o.variant == "GATED" and self.gate is not None:
                    tw *= self.gate(i, j)
                target = tw * nav
                cur = max(net[j], 0.0) * lc[j]
                gap = target - cur
                if gap < p["B19"] * nav:
                    continue
                if o.variant == "R1" and gap / nav <= p["CB1"] * self.cost(i, j, sig_day=True):
                    continue
                kind = "ADD" if units[j] > 0 else "BUY"
                buys.append([j, gap, kind, bst])
            if buys:
                # a new advisory replaces unfilled same-name BUY/ADD
                bj = {b[0] for b in buys}
                orders = [od for od in orders if not (od.side == "B" and od.kind != "ROT_BUY" and od.j in bj)]
                pend_b = sum(od.dollars for od in orders if od.side == "B")
                est = cash - pend_b
                for od in orders + new:
                    if od.side == "S" and od.dest is None:
                        est += od.units * lc[od.j] * (1 - self.cost(i, od.j, sig_day=True))
                want = sum(b[1] for b in buys)
                scale = 1.0 if want <= est else max(est, 0.0) / want
                for j, gap, kind, bst in buys:
                    if gap * scale <= 0:
                        continue
                    oid += 1
                    new.append(Order("B", kind, j, i, i + off, dollars=gap * scale, regime=code, stage=bst, oid=oid))
        orders = orders + new
        return orders, oid, ro_prev, k_after, had_ro

    def _token_exit(self, i, j, inS, seen):
        """(kind, None, stage, strength, confirm) or None. kind: CASHOUT (breakdown) | TRIM (TRIM-type, may ROTATE)."""
        P, p, s, o = self.P, self.p, self.sig, self.o
        sst = int(s["sstage"][i, j])
        if o.arm == "MOM":
            if not s["mom_trim"][i, j]:
                return None
            conf = float(s["mom_blow_conf"][i, j]) if s["mom_blow"][i, j] else 1.0
            return ("TRIM", None, sst or INZONE, 1.0, conf)
        Sj = s["S"][i, j]
        strength = max(0.0, (Sj - p["Z4"]) / (1 - p["Z4"])) if np.isfinite(Sj) else 0.0
        conf = s["scount"][i, j] / 2.0
        csell = inS and s["scount"][i, j] >= p["Z15"]
        pma = P.feats["px_ma200"][i, j]
        breakdown = seen and np.isfinite(pma) and pma < 0
        if breakdown or (csell and sst == MOVED):
            return ("CASHOUT", None, sst or MOVED, strength, conf)
        if (csell and sst in (EARLY, INZONE)) or s["blowoff"][i, j]:
            return ("TRIM", None, sst or MOVED, strength, conf)
        return None

    def _agree_exit(self, j, code, dest, i):
        p = self.p
        if dest is not None:
            return 1.0 if ((dest == 0 and code == BTC_LED) or (dest > 0 and code == ALT_ROT)) else p["Q5"]
        if j == 0:
            if code == BTC_LED:
                return 1.0 if self.reg["btc_sell"][i] else 0.0
            return 1.0
        return 1.0 if code == ALT_ROT else p["Q5"]
