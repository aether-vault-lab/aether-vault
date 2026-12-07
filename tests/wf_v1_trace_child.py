"""Child process for test (ac)(1)/(2): installs file-access hooks BEFORE the first import of any wf_v1 module, then
loads the fixture through the wf_v1 loader and replays it. Prints JSON {opened: [...], modules: [...]}.
argv: <fixture json> (root, pins, sidecars, data_end, cal_end) - read before the hooks are installed."""
import builtins, glob, io, json, os, pathlib, sys

cfg = json.load(open(sys.argv[1]))
OPENED = []
_open = builtins.open


def _rec(p):
    try:
        OPENED.append(os.path.abspath(os.fspath(p)))
    except TypeError:
        OPENED.append(repr(p))


def hook_open(file, *a, **k):
    if not isinstance(file, int):
        _rec(file)
    return _open(file, *a, **k)


builtins.open = hook_open
io.open = hook_open
for name in ("listdir", "scandir"):
    orig = getattr(os, name)
    def mk(orig):
        def f(path=".", *a, **k):
            _rec(path); return orig(path, *a, **k)
        return f
    setattr(os, name, mk(orig))
for name in ("glob", "iglob"):
    orig = getattr(glob, name)
    def mkg(orig):
        def f(pat, *a, **k):
            _rec(pat); return orig(pat, *a, **k)
        return f
    setattr(glob, name, mkg(orig))
for name in ("read_text", "read_bytes", "open"):
    orig = getattr(pathlib.Path, name)
    def mkp(orig):
        def f(self, *a, **k):
            _rec(self); return orig(self, *a, **k)
        return f
    setattr(pathlib.Path, name, mkp(orig))

sys.path.insert(0, cfg["src"])
import pandas as pd  # noqa: E402
from wf_v1 import inputs as IO, voters as VT, engine as EN, walkforward as WF, secondary as SC, peers as PR  # noqa: E402
from wf_v1 import pure_blocks as PB  # noqa: E402

ctx = IO.Ctx(root=pathlib.Path(cfg["root"]), pins={k: tuple(v) for k, v in cfg["pins"].items()}, sidecars=cfg["sidecars"],
             data_end=cfg["data_end"])
cal = pd.date_range(cfg["cal_start"], cfg["cal_end"], freq="D")
inp = VT.load_inputs(ctx)
V = VT.compute(inp, cal)
mkt = EN.Market.build(cal, {a: inp["candles"][a] for a in ("BTC", "ETH", "SOL")}, inp["dtb3"])
eng = EN.Engine(mkt, V)
bl = WF.blocks(cal)
res = WF.stitched(eng, cal, bl, [(EN.Settings(), True)] * len(bl))
mem, iv = IO.load_universe_asof(ctx)
cand = {a: IO.load_candles(ctx, a) for a in IO.candle_tickers(ctx)}
mk2 = EN.Market.build(cal, cand, inp["dtb3"])
sec = SC.Secondary(cal, cand, {d: s - {"BTC", "ETH", "SOL"} for d, s in mem.items()}, mk2.dv30, iv)
r2 = EN.Engine(mk2, V, secondary=sec).run([(0, EN.Settings(b2=(0.10, 1)))], 0, len(cal) - 1)
Fb = PB.score_frame(cand["BTC"], None)
views = {a: PR.CoinView(cal, cand[a], Fb) for a in cand}
nav_bl, _ = PR.b_ledger(cal, views, mem, bl[0][0], bl[-1][1], delist_idx=sec.delist_idx)
out = dict(opened=OPENED, modules=sorted(sys.modules), allow=sorted(str(pathlib.Path(cfg["root"]) / p) for p in ctx.allow_list()),
           nav=[float(x) for x in res.nav], nav2=[float(x) for x in r2.nav], nav_bl=[float(x) for x in nav_bl])
builtins.open = _open
with _open(cfg["out"], "w") as fh:
    json.dump(out, fh)
