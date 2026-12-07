import numpy as np


def summarize(res, name=""):
    v = res["values"]
    d = res["dates"]
    years = (d[-1] - d[0]).days / 365.25
    start = res["start_cash"]
    r = np.diff(v) / v[:-1]
    sharpe = float(np.mean(r) / np.std(r) * np.sqrt(365)) if np.std(r) > 0 else 0.0
    return {
        "strategy": name, "start": str(d[0].date()), "end": str(d[-1].date()), "years": round(years, 2),
        "end_value_pretax": round(float(v[-1]), 2),
        "end_value_after_tax": round(float(res["after_tax_value"]), 2),
        "cagr_pretax": round(float((v[-1] / start) ** (1 / years) - 1), 4),
        "cagr_after_tax": round(float((res["after_tax_value"] / start) ** (1 / years) - 1), 4),
        "max_drawdown": round(float(res["maxdd"]), 4),
        "sharpe": round(sharpe, 3),
        "trades": int(res["trades"]),
        "trades_per_year": round(res["trades"] / years, 1),
        "pct_days_no_trade": round(100 * (1 - res["trade_days"] / len(d)), 1),
        "taxes_total": round(float(res["taxes_paid"] + res["liquidation_tax"]), 2),
        "fees_and_slippage": round(float(res["fees_paid"]), 2),
    }
