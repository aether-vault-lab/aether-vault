"""(o) loader (M-Tests): the walk-forward loader output for BTC is byte-identical to the pinned snapshot rows
through 2026-11-28. Loader equality only: no signal, return or strategy is computed. The loader must refuse
to read the live history/coinbase_BTC.csv. No assertion depends on that file's values; its sha256 is printed
as information only."""
import csv
import hashlib
import io
import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from wf_v1 import inputs as IO  # noqa: E402

LIVE = ROOT / "history/coinbase_BTC.csv"


# Public copy: this test compares the loader with the pinned real Coinbase candle snapshot, which is not
# bundled here (third-party market data; see scripts/DATA.md). It skips when that snapshot is absent.
_SNAP_BTC = ROOT / "history/snapshots/cs_v02_frozen/universe/cb_BTC.csv"
_CMAN = ROOT / "history/pins/walkforward_20261206/candle_pin_manifest.csv"


@unittest.skipUnless(_SNAP_BTC.exists() and _CMAN.exists(),
                     "pinned real-data inputs (candle manifest / BTC snapshot) are not bundled in the public copy")
class TestO_Loader(unittest.TestCase):
    def test_snapshot_identity_and_live_file_refused(self):
        import builtins
        from unittest import mock
        ctx = IO.Ctx()
        opened, _open = [], builtins.open

        def hook(f, *a, **k):
            if not isinstance(f, int):
                opened.append(str(Path(f).resolve()))
            return _open(f, *a, **k)
        with mock.patch("builtins.open", hook), mock.patch("io.open", hook), \
             mock.patch.object(Path, "read_bytes", lambda s: (opened.append(str(s.resolve())), _open(s, "rb").read())[1]):
            canon, df = IO.candle_canon_text(ctx, "BTC")
            IO.load_candles(ctx, "BTC")
        self.assertNotIn(str(LIVE.resolve()), opened)              # SHOULD 2: the loader never opens the live path
        self.assertTrue(any(p.endswith("cs_v02_frozen/universe/cb_BTC.csv") for p in opened))
        m = ctx.candle_manifest()["BTC"]
        self.assertEqual(hashlib.sha256(canon).hexdigest(), m["canon_sha256_thru_20261128"])
        snap = (ROOT / m["pin_file"]).read_bytes()
        self.assertEqual(hashlib.sha256(snap).hexdigest(), m["pin_file_sha256"])
        rows, seen = [], set()
        for r in csv.reader(io.StringIO(snap.decode())):
            if r and r[0] != "date" and r[0] not in seen and r[0] <= "2026-11-28":
                seen.add(r[0]); rows.append(",".join(r))
        self.assertEqual(canon, "\n".join(rows).encode())
        snapdf = pd.read_csv(io.BytesIO(snap), float_precision="round_trip").drop_duplicates("date")
        snapdf = snapdf[snapdf["date"] <= "2026-11-28"].set_index(pd.to_datetime(snapdf[snapdf["date"] <= "2026-11-28"]["date"]))
        for c in ("open", "high", "low", "close", "volume"):
            self.assertTrue((df[c].to_numpy() == snapdf[c].astype(float).to_numpy()).all(), c)
        self.assertEqual(df.index.max(), pd.Timestamp("2026-11-28"))
        self.assertEqual(float(df.loc["2026-11-13", "close"]), float(snapdf.loc[pd.Timestamp("2026-11-13"), "close"]))
        with self.assertRaises(IO.PinError):
            IO._check_path("history/coinbase_BTC.csv")
        # information only: not asserted against the pin or the loader output
        print("INFO live history/coinbase_BTC.csv sha256", hashlib.sha256(LIVE.read_bytes()).hexdigest(), file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
