"""Rebuild the five PROCEDURE rows and the 51 CONSIDERED ids from the printed text of the pinned plan (section 12), as
test (y) requires. The plan is read through inputs.read_pinned (sha-checked)."""
from __future__ import annotations
import re
from functools import lru_cache

from . import config as K


@lru_cache(maxsize=None)
def _text(root=None) -> str:
    from .inputs import Ctx, read_pinned
    ctx = Ctx() if root is None else Ctx(root=root)
    return read_pinned(ctx, "plan").decode("utf-8")


def _section(txt: str) -> str:
    return txt[txt.index("**Ledger rows at step (2).**"):]


def printed_rows(txt: str | None = None) -> list:
    txt = _text() if txt is None else txt
    sec = _section(txt)
    line = sec.split("\n", 1)[0]

    def field(name):
        m = re.search(r"`%s` = `([^`]*)`" % name, line)
        if not m:
            raise ValueError(f"printed field {name} not found")
        return m.group(1)

    shared = {k: field(k) for k in ("objective", "block_length", "start_date", "tie_break")}
    rows, base = [], None
    for r in [l for l in sec.split("\n") if l.startswith("| `WF10-P")]:
        c = [x.strip() for x in r.strip().strip("|").split(" | ")]
        tid = c[0].strip("`")
        if c[3].startswith("`["):
            ss = [x.strip() for x in c[3].strip("`")[1:-1].split(",")]; base = ss
        elif c[3] == "same 21":
            ss = list(base)
        else:
            extra = re.search(r"`\[(.*?)\]`", c[3]).group(1).split(",")
            ss = list(base) + [x.strip() for x in extra]
        arm = "secondary" if "secondary" in tid else "primary"
        lam = int(re.search(r"lam(\d+)", tid).group(1))
        rows.append(dict(trial_id=tid, arm=arm, lam=lam, grid_size=int(c[2]), costs=c[4].strip("`"),
                         spec_hash=c[5].strip("`"), spec=dict(shared, search_space=ss, costs=c[4].strip("`"))))
    if len(rows) != 5:
        raise ValueError(f"expected 5 printed PROCEDURE rows, found {len(rows)}")
    return rows


def printed_considered_ids(txt: str | None = None) -> list:
    txt = _text() if txt is None else txt
    sec = _section(txt)
    para = [l for l in sec.split("\n") if l.startswith("Then **51 CONSIDERED rows**")][0]
    ids = re.findall(r"`(C\d\d-[^`]+)`", para)
    ids = [i for i in ids if not i.startswith("C28-SOL-tradable-primary")]     # named in the text as removed (v9 id)
    if len(ids) != 51 or [int(i[1:3]) for i in ids] != list(range(1, 52)):
        raise ValueError(f"expected C01..C51, found {len(ids)}")
    return ids
