"""QuantStats performance report for the TradeLab bot.

Reads data/equity.csv (one row per traded day), builds daily returns from each
day's own P&L, and writes:
  data/tearsheet.html  full QuantStats tearsheet (vs SPY when available)
  data/stats.json      headline metrics shown in the Bot tab

Run by the bot after each close. Manual run:  python bot/report.py
"""
import json
import math
import os
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")

ROOT = Path(__file__).resolve().parent.parent


def daily_returns(data_dir):
    import pandas as pd
    f = Path(data_dir) / "equity.csv"
    if not f.exists():
        return None
    df = pd.read_csv(f)
    if df.empty:
        return None
    df["date"] = pd.to_datetime(df["date"])
    df = df.drop_duplicates("date", keep="last").sort_values("date").set_index("date")
    start = df["equity"] - df["day_pl"]
    r = (df["day_pl"] / start).astype(float)
    r.name = "TradeLab bot"
    return r


def spy_returns(api, dates):
    """SPY close-to-close returns on the same dates, from Alpaca daily bars."""
    import pandas as pd
    from datetime import timedelta
    from engine import ET
    first = dates.min().to_pydatetime().replace(tzinfo=ET) - timedelta(days=10)
    last = dates.max().to_pydatetime().replace(tzinfo=ET) + timedelta(days=1)
    rows = api.bars(["SPY"], "1Day", first, last, "iex").get("SPY", [])
    if len(rows) < 2:
        return None
    from datetime import datetime
    s = pd.Series({pd.Timestamp(datetime.fromtimestamp(b[0] / 1000, ET).strftime("%Y-%m-%d")): b[4] for b in rows})
    b = s.sort_index().pct_change().reindex(dates)
    if b.isna().any():
        return None
    b.name = "SPY"
    return b


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return round(v, 4) if math.isfinite(v) else None


def build(data_dir=None, api=None, log=print):
    import logging
    import warnings
    warnings.filterwarnings("ignore")
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    import quantstats as qs
    data_dir = Path(data_dir or ROOT / "data")
    r = daily_returns(data_dir)
    if r is None or len(r) == 0:
        log("report: no equity history yet"); return None
    bench = None
    if api is not None:
        try:
            bench = spy_returns(api, r.index)
        except Exception as e:
            log(f"report: SPY benchmark unavailable: {e}")
    st = {
        "days": int(len(r)),
        "first": r.index[0].strftime("%Y-%m-%d"),
        "last": r.index[-1].strftime("%Y-%m-%d"),
        "total_return": _num((1 + r).prod() - 1),
        "win_days": _num((r > 0).mean()),
        "best_day": _num(r.max()),
        "worst_day": _num(r.min()),
        "max_drawdown": _num(qs.stats.max_drawdown(r)),
        "sharpe": _num(qs.stats.sharpe(r)) if len(r) >= 2 else None,
        "sortino": _num(qs.stats.sortino(r)) if len(r) >= 2 else None,
        "profit_factor": _num(qs.stats.profit_factor(r)),
        "benchmark": "SPY" if bench is not None else None,
        "benchmark_return": _num((1 + bench).prod() - 1) if bench is not None else None,
        "tearsheet": None,
        "note": "Annualized figures (Sharpe, Sortino) are unreliable until there are about 20+ trading days.",
    }
    if len(r) >= 3:
        try:
            out = data_dir / "tearsheet.html"
            qs.reports.html(r, benchmark=bench, output=str(out), title="TradeLab bot — paper trading",
                            download_filename=str(out))
            st["tearsheet"] = "data/tearsheet.html"
        except Exception as e:
            log(f"report: tearsheet failed: {e}")
    else:
        st["note"] = "Full tearsheet starts after 3 traded days."
    (data_dir / "stats.json").write_text(json.dumps(st, indent=1))
    log(f"report: {st['days']} days, total {st['total_return']}, max DD {st['max_drawdown']}")
    return st


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    api = None
    key, sec = os.environ.get("APCA_API_KEY_ID"), os.environ.get("APCA_API_SECRET_KEY")
    if key and sec:
        from run import Alpaca
        api = Alpaca(key, sec)
    build(api=api)
