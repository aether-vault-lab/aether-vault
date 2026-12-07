"""Walk-forward portfolio simulator with fees, lots and US capital-gains tax.

Timeline for every day i:
  1. (new calendar year) pay last year's tax at today's open, selling assets if cash is short
  2. execute orders decided at the END of day i-1, at today's OPEN price (+fee, +slippage)
  3. accrue T-bill interest on cash
  4. value the account at today's CLOSE
  5. strategy decides target weights using only data up to today's close -> orders for tomorrow
So a decision can never use a price it trades at, or anything later.
"""
from __future__ import annotations
import math
import numpy as np
import pandas as pd
import config as C


def year_tax(st, lt, interest, carry_st, carry_lt, st_rate, lt_rate):
    """US-style netting. Returns (tax, new_carry_st, new_carry_lt). Ignores the $3k ordinary offset (conservative)."""
    st = st - carry_st
    lt = lt - carry_lt
    tax = max(interest, 0.0) * st_rate
    cst = clt = 0.0
    if st >= 0 and lt >= 0:
        tax += st * st_rate + lt * lt_rate
    elif st < 0 and lt < 0:
        cst, clt = -st, -lt
    elif st < 0:  # lt >= 0
        net = lt + st
        if net >= 0:
            tax += net * lt_rate
        else:
            cst = -net
    else:  # lt < 0 <= st
        net = st + lt
        if net >= 0:
            tax += net * st_rate
        else:
            clt = -net
    return tax, cst, clt


class Engine:
    record_lots = False
    def __init__(self, panel, fee=C.FEE, slip=C.SLIPPAGE, st_rate=C.ST_RATE, lt_rate=C.LT_RATE,
                 lot_method=C.LOT_METHOD, min_trade_frac=C.MIN_TRADE_FRAC, lt_rule=None):
        """lt_rule: 'calendar' (default from config.LT_RULE, v6+): long-term iff sale date >= buy date + 1 year
        + 1 day (correct across Feb 29). 'age365': the v5 rule (day difference > 365), which is one day early
        when the holding period spans a leap day. Pass lt_rule='age365' to reproduce v5/v6.0 numbers exactly."""
        self.dates = panel["index"]
        self.assets = list(panel["close"].columns)
        self.N = len(self.assets)
        self.close = panel["close"].to_numpy(float)
        # valuation uses last known close (a delisted coin keeps its last price until we sell it)
        self.close_v = np.nan_to_num(panel["close"].ffill().to_numpy(float))
        self.open = panel["open"].to_numpy(float)
        dtb3 = panel["ext"]["dtb3"].fillna(0.0).to_numpy(float)
        self.daily_rf = dtb3 / 100.0 / 365.0
        self.fee, self.slip = fee, slip
        self.st_rate, self.lt_rate = st_rate, lt_rate
        self.lot_method = lot_method
        self.min_trade_frac = min_trade_frac
        self.years = self.dates.year.to_numpy()
        self.day_num = (self.dates - self.dates[0]).days.to_numpy()
        self.lt_rule = lt_rule or getattr(C, "LT_RULE", "calendar")
        n_days = int(self.day_num[-1]) + 1
        all_days = self.dates[0] + pd.to_timedelta(np.arange(n_days), unit="D")
        if self.lt_rule == "age365":
            self.lt_first = np.arange(n_days) + 366
        elif self.lt_rule == "calendar":
            self.lt_first = ((all_days + pd.DateOffset(years=1) + pd.Timedelta(days=1)) - self.dates[0]).days.to_numpy()
        else:
            raise ValueError(f"unknown lt_rule {self.lt_rule}")

    def is_lt(self, buy_day, day):
        """True if a lot bought on day-number `buy_day` is long-term when sold on day-number `day`."""
        return day >= self.lt_first[buy_day]
    # ---------- state ----------
    def _reset(self, cash):
        self.cash = cash
        self.lots = [[] for _ in range(self.N)]   # each lot: [qty, unit_cost, day_num]
        self.qty = np.zeros(self.N)
        self.r_st = self.r_lt = self.interest = 0.0
        self.carry_st = self.carry_lt = 0.0
        self.taxes_paid = self.fees_paid = 0.0
        self.trades = 0
        self.trade_log = []
        self.last_trade_day = -10**9
        self.tax_log = []
        self.lot_meta, self.lot_log, self.next_lot_id = {}, [], 1

    def lot_order(self, a, price, day):
        lots = self.lots[a]
        if self.lot_method == "fifo":
            return list(range(len(lots)))
        if self.lot_method == "taxopt":
            # losses first (biggest loss first), then long-term gains (smallest gain first),
            # and short-term gains only last, so lots get the chance to age into the lower LT rate
            def key2(j):
                q, uc, d = lots[j]
                g = price - uc
                if g <= 0:
                    return (0, g)
                return (1, g) if self.is_lt(d, day) else (2, g)
            return sorted(range(len(lots)), key=key2)
        def key(j):  # 'mintax_now': least tax per unit sold today
            q, uc, d = lots[j]
            gain = price - uc
            rate = self.lt_rate if self.is_lt(d, day) else self.st_rate
            return gain * rate if gain > 0 else gain  # losses first (most negative), then least tax
        return sorted(range(len(lots)), key=key)

    def _sell(self, a, q, i, px, reason="rebalance"):
        q = min(q, self.qty[a])
        if q <= 1e-15:
            return 0.0
        day = self.day_num[i]
        exec_px = px * (1 - self.slip)
        gross = q * exec_px
        fee = gross * self.fee
        proceeds = gross - fee
        remaining = q
        g_st = g_lt = 0.0
        order = self.lot_order(a, exec_px, day)
        lots = self.lots[a]
        for j in order:
            if remaining <= 1e-15:
                break
            lq, uc, d = lots[j]
            take = min(lq, remaining)
            g = take * exec_px * (1 - self.fee) - take * uc
            lt = self.is_lt(d, day)
            if lt:
                self.r_lt += g; g_lt += g
            else:
                self.r_st += g; g_st += g
            if self.record_lots:
                meta = self.lot_meta.get(id(lots[j]))
                if meta is not None:
                    lid, bdate, bpx = meta
                    self.lot_log.append((lid, self.assets[a], bdate, bpx, uc, self.dates[i], exec_px, take, take * uc,
                                         take * exec_px * (1 - self.fee), day - d, "LT" if lt else "ST", g, reason))
            lots[j][0] -= take
            remaining -= take
        self.lots[a] = [l for l in lots if l[0] > 1e-15]
        self.qty[a] -= q
        if self.qty[a] < 1e-12:
            self.qty[a] = 0.0; self.lots[a] = []
        self.cash += proceeds
        self.fees_paid += fee + q * px * self.slip
        self.trades += 1
        if reason != "tax":
            self.last_trade_day = self.day_num[i]
        self.trade_log.append((self.dates[i], self.assets[a], "SELL", q, px, proceeds, reason,
                               fee + q * px * self.slip, g_st, g_lt))
        return proceeds

    def _buy(self, a, dollars, i, px, reason="rebalance"):
        dollars = min(dollars, self.cash)
        if dollars <= 1e-9:
            return
        exec_px = px * (1 + self.slip)
        q = dollars * (1 - self.fee) / exec_px
        lot = [q, dollars / q, self.day_num[i]]   # fees capitalised into basis
        self.lots[a].append(lot)
        if self.record_lots:
            self.lot_meta[id(lot)] = (self.next_lot_id, self.dates[i], exec_px)
            self.next_lot_id += 1
        self.qty[a] += q
        self.cash -= dollars
        self.fees_paid += dollars * self.fee + q * px * self.slip
        self.trades += 1
        self.last_trade_day = self.day_num[i]
        self.trade_log.append((self.dates[i], self.assets[a], "BUY", q, px, -dollars, reason,
                               dollars * self.fee + q * px * self.slip, 0.0, 0.0))

    def value(self, prices):
        held = self.qty > 0
        return self.cash + float(np.dot(self.qty[held], prices[held]))

    def liquidation_after_tax(self, i):
        """Value if everything were sold at today's close and this year's tax settled."""
        px = self.close_v[i]
        day = self.day_num[i]
        st, lt, cash = self.r_st, self.r_lt, self.cash
        for a in range(self.N):
            if self.qty[a] <= 0:
                continue
            ex = px[a] * (1 - self.slip) * (1 - self.fee)
            cash += self.qty[a] * ex
            for q, uc, d in self.lots[a]:
                g = q * (ex - uc)
                if self.is_lt(d, day):
                    lt += g
                else:
                    st += g
        tax, _, _ = year_tax(st, lt, self.interest, self.carry_st, self.carry_lt, self.st_rate, self.lt_rate)
        return cash - tax, tax

    def _pay_year_tax(self, i):
        tax, self.carry_st, self.carry_lt = year_tax(self.r_st, self.r_lt, self.interest, self.carry_st,
                                                     self.carry_lt, self.st_rate, self.lt_rate)
        self.r_st = self.r_lt = self.interest = 0.0
        if tax <= 0:
            return
        V = self.value(np.nan_to_num(self.open[i]))
        if self.cash < tax and tax - self.cash < self.min_trade_frac * V:
            # tiny shortfall: carry it as a negative cash balance instead of a forced sale
            self.cash -= tax; self.taxes_paid += tax
            self.tax_log.append((self.dates[i], self.years[i] - 1, tax))
            return
        if self.cash < tax:
            short = tax - self.cash
            px = self.open[i]
            vals = np.where(self.qty > 0, self.qty * np.nan_to_num(px), 0.0)
            tot = vals.sum()
            for a in np.nonzero(vals)[0]:
                need = short * vals[a] / tot / ((1 - self.fee) * (1 - self.slip)) * 1.001
                self._sell(a, need / px[a], i, px[a], reason="tax")
        paid = min(tax, self.cash)
        self.cash -= paid
        self.taxes_paid += paid
        self.tax_log.append((self.dates[i], self.years[i] - 1, paid))

    def _execute(self, targets, i, reasons=None):
        reasons = reasons or {}
        px = self.open[i]
        V = self.value(np.nan_to_num(px))
        if V <= 0:
            return
        cur = np.where(self.qty > 0, self.qty * np.nan_to_num(px), 0.0) / V
        buys = []
        for a in range(self.N):
            t = targets.get(self.assets[a], 0.0)
            if not np.isfinite(px[a]):
                continue
            d = t - cur[a]
            if abs(d) < self.min_trade_frac and not (t == 0 and self.qty[a] > 0):
                continue
            if d < 0:
                q = self.qty[a] if t <= 1e-9 else (-d * V) / px[a]
                self._sell(a, q, i, px[a], reason=reasons.get(self.assets[a], "rebalance"))
            elif d > 0:
                buys.append((a, d * V))
        need = sum(b for _, b in buys)
        scale = min(1.0, self.cash / need) if need > 0 else 1.0
        for a, dol in buys:
            self._buy(a, dol * scale, i, px[a], reason=reasons.get(self.assets[a], "rebalance"))

    # ---------- main loop ----------
    def run(self, strategy, start, end=None, snapshots=(), cash=C.INITIAL_CASH, record=True):
        i0 = int(self.dates.searchsorted(pd.Timestamp(start)))
        i1 = len(self.dates) - 1 if end is None else int(self.dates.searchsorted(pd.Timestamp(end), side="right")) - 1
        self._reset(cash)
        self.record_lots = record
        snap_idx = {int(self.dates.searchsorted(pd.Timestamp(s), side="right")) - 1 for s in snapshots}
        snaps = {}
        values = np.empty(i1 - i0 + 1)
        decisions = {} if record else None
        pending = None
        peak, maxdd = cash, 0.0
        strategy.reset(self)
        for k, i in enumerate(range(i0, i1 + 1)):
            if k > 0 and self.years[i] != self.years[i - 1]:
                self._pay_year_tax(i)
            if k > 0:  # coins whose market disappeared (delisted): forced sale at last known close
                for a in np.nonzero(self.qty > 0)[0]:
                    if not np.isfinite(self.open[i, a]):
                        self._sell(a, self.qty[a], i, self.close_v[i - 1, a], reason="delisted")
            if pending is not None:
                self._execute(pending, i, pending_reasons)
                pending = None
            if self.cash > 0:  # negative cash (tiny tax owed) earns nothing
                inc = self.cash * self.daily_rf[i]
                self.cash += inc
                self.interest += inc
            v = self.value(self.close_v[i])
            values[k] = v
            peak = max(peak, v)
            maxdd = max(maxdd, 1 - v / peak)
            if i < i1:
                tgt = strategy.targets(i, self)
                if tgt is not None:
                    pending = tgt
                    pending_reasons = dict(getattr(strategy, "reasons", {}) or {})
                    if record:
                        decisions[self.dates[i]] = tuple(sorted((a, round(w, 10)) for a, w in tgt.items()))
            if i in snap_idx:
                at, _ = self.liquidation_after_tax(i)
                snaps[self.dates[i]] = {"after_tax": at, "trades": self.trades, "maxdd": maxdd,
                                        "years": (i - i0 + 1) / 365.25}
        at_val, liq_tax = self.liquidation_after_tax(i1)
        return {
            "dates": self.dates[i0:i1 + 1], "values": values, "decisions": decisions, "snapshots": snaps,
            "after_tax_value": at_val, "liquidation_tax": liq_tax, "taxes_paid": self.taxes_paid,
            "fees_paid": self.fees_paid, "trades": self.trades, "maxdd": maxdd, "start_cash": cash,
            "trade_log": self.trade_log if record else None,
            "trade_days": len({t[0] for t in self.trade_log}),
            "tax_log": self.tax_log,
            "final_qty": dict(zip(self.assets, self.qty.copy())), "final_cash": self.cash,
            "lot_log": self.lot_log if record else None, "open_lots": self._open_lots(i1) if record else None,
            "lt_rule": self.lt_rule,
        }

    def _open_lots(self, i):
        out = []
        for a in range(self.N):
            for lot in self.lots[a]:
                meta = self.lot_meta.get(id(lot))
                if meta is not None:
                    out.append((meta[0], self.assets[a], meta[1], meta[2], lot[1], lot[0], lot[0] * lot[1],
                                int(self.day_num[i] - lot[2]), "LT" if self.is_lt(lot[2], self.day_num[i]) else "ST"))
        return out


LOT_LOG_COLS = ["lot_id", "asset", "buy_date", "buy_exec_price", "unit_basis_incl_fees", "sell_date", "sell_exec_price",
                "qty_sold", "basis_of_qty_sold", "proceeds_after_fee", "holding_days", "term", "realized_gain", "sell_reason"]
OPEN_LOT_COLS = ["lot_id", "asset", "buy_date", "buy_exec_price", "unit_basis_incl_fees", "qty_open", "basis_open",
                 "holding_days_at_end", "term_at_end"]


def lot_frames(res):
    """Per-lot trade log (every lot sale, incl. tax sales) and lots still open at the end of a recorded run."""
    a = pd.DataFrame(res.get("lot_log") or [], columns=LOT_LOG_COLS)
    b = pd.DataFrame(res.get("open_lots") or [], columns=OPEN_LOT_COLS)
    return a, b
