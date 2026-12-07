"""Child process for the held (ac)(1)/(2) load-only trace (Auditor memo 1a455f24, MUST 2). Run by path, not imported:
file-access hooks are installed BEFORE the first import of any wf_v1 module, so import time is traced. It loads every
pinned input through the wf_v1 loaders (load only: no voter, replay, selection or statistic is computed), imports
wf_v1.stats (which pulls the frozen wm_v15 files) without calling it, and writes JSON {opened, modules}.
argv: <cfg json> with keys src, root, pins, sidecars, data_end, out. The cfg is read before the hooks go in."""
import builtins, glob, io, json, os, pathlib, sys

cfg = json.load(open(sys.argv[1]))
OPENED = []
_open = builtins.open


def _rec(p):
    try:
        OPENED.append(os.path.abspath(os.fspath(p)))
    except TypeError:
        OPENED.append(repr(p))


def _hook_open(file, *a, **k):
    if not isinstance(file, int):
        _rec(file)
    return _open(file, *a, **k)


builtins.open = _hook_open
io.open = _hook_open
for _n in ("listdir", "scandir"):
    _o = getattr(os, _n)
    def _mk(o):
        def f(path=".", *a, **k):
            _rec(path); return o(path, *a, **k)
        return f
    setattr(os, _n, _mk(_o))
for _n in ("glob", "iglob"):
    _o = getattr(glob, _n)
    def _mkg(o):
        def f(pat, *a, **k):
            _rec(pat); return o(pat, *a, **k)
        return f
    setattr(glob, _n, _mkg(_o))
for _n in ("read_text", "read_bytes", "open"):
    _o = getattr(pathlib.Path, _n)
    def _mkp(o):
        def f(self, *a, **k):
            _rec(self); return o(self, *a, **k)
        return f
    setattr(pathlib.Path, _n, _mkp(_o))

sys.path.insert(0, cfg["src"])
from wf_v1 import inputs as IO, voters as VT  # noqa: E402
from wf_v1 import stats as _ST  # noqa: E402,F401   import only
import wm_v15.stats as _WS  # noqa: E402,F401      boot_p imports this at call time; imported here so it is traced
from wf_v1 import d3_pure as D3  # noqa: E402      D-3 adapter (option A): its inputs are loaded below, load only
from wf_v1.d3v5 import run_v5 as _R5, engine as _E5, strategy_v5 as _S5, data_v5 as _D5, optimize as _O5  # noqa: E402,F401

ctx = IO.Ctx(root=pathlib.Path(cfg["root"]), pins={k: tuple(v) for k, v in cfg["pins"].items()}, sidecars=cfg["sidecars"],
             data_end=cfg["data_end"])
inp = VT.load_inputs(ctx)
mem, iv = IO.load_universe_asof(ctx)
cand = {a: IO.load_candles(ctx, a) for a in IO.candle_tickers(ctx)}
sched = IO.load_v5_schedule(ctx)
fsp = IO.load_fill_session_pin(ctx)
d3_pending = D3.pending_pins(ctx)
d3_n = len(D3.load_raw_pinned(ctx)["px"]) if not d3_pending else 0   # D-3 raw inputs (load only; no refit)
vis = IO._parquet(ctx, "e3_vision_btc_1h")
mfiles = {m: os.path.abspath(f) for m, mod in list(sys.modules.items()) if (f := getattr(mod, "__file__", None))}
out = dict(opened=OPENED, modules=sorted(sys.modules), module_files=mfiles, reads=[[r, s] for r, s in ctx.reads],
           n_candles=len(cand), n_sched=len(sched), n_vision=len(vis),
           d3_pending=d3_pending, d3_n_px=d3_n)
builtins.open = _open
with _open(cfg["out"], "w") as fh:
    json.dump(out, fh)
