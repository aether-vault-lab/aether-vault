"""Run: PYTHONPATH=src python3 -m guards.cli <cmd> ...
   Do not run as python3 src/guards/cli.py — src/guards/types.py would shadow the stdlib types module
   (rename types.py at the next CODE FROZEN, not now). All subcommands are read-only; none run at build time.
   There is no confirm, ledger-init, seed, or log subcommand; confirm_seed is a library function.
  gate PHASE [--prefix P] [--manifest M] [--ledger L]
  ledger-N [--ledger L] [--allow-unconfirmed] [--bar]
  cite FILE...      citation rule      label FILE...      PROVISIONAL label       report FILE...   both on a report
  bar N T           print bar_yr(N, T) to 4 dp (raw N, not floored)"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from guards import gate as G, ledger as L, citation as C
from guards.dsr import bar_yr
from guards.manifest import MANIFEST, GuardError


def main(argv=None):
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gate"); g.add_argument("phase"); g.add_argument("--prefix", default="")
    g.add_argument("--manifest", default=str(MANIFEST)); g.add_argument("--ledger", default=str(L.LEDGER))
    n = sub.add_parser("ledger-N"); n.add_argument("--ledger", default=str(L.LEDGER))
    n.add_argument("--allow-unconfirmed", action="store_true"); n.add_argument("--bar", action="store_true")
    b = sub.add_parser("bar"); b.add_argument("N", type=int); b.add_argument("T", type=int)
    for c in ("cite", "label", "report"):
        s = sub.add_parser(c); s.add_argument("files", nargs="+"); s.add_argument("--manifest", default=str(MANIFEST))
    a = ap.parse_args(argv)
    try:
        if a.cmd == "gate":
            print(json.dumps(G.gate(a.phase, a.manifest, prefix=a.prefix, ledger=a.ledger), indent=1))
        elif a.cmd == "ledger-N":
            print(L.read_N_bar(a.ledger) if a.bar else L.read_N(a.ledger, not a.allow_unconfirmed))
        elif a.cmd == "bar":
            print(f"{bar_yr(a.N, a.T):.4f}")
        else:
            bad = []
            for f in a.files:
                bad += (C.check_citation(f, a.manifest) if a.cmd == "cite" else C.check_label(f, a.manifest) if a.cmd == "label"
                        else C.check_report(f, a.manifest)["problems"])
            print("\n".join(bad) or "OK"); return 1 if bad else 0
    except GuardError as e:
        print(f"REFUSED: {e}", file=sys.stderr); return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
