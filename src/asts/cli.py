"""Command-line interface: ``asts run|montecarlo|sensitivity|walkforward|list``.

Examples
--------
    # Offline, reproducible synthetic backtest of the full 7-system suite
    asts run --suite suite7 --synthetic

    # A single system
    asts run --suite s1 --synthetic --stocks 60

    # Real data via yfinance (requires the optional `data` extra)
    asts run --suite suite6 --symbols AAPL,MSFT,NVDA,AMD,SPY \
        --start 2010-01-01 --end 2019-12-31
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from dataclasses import asdict, fields

from .analysis.sensitivity import RISK_GRID, SIZE_GRID
from .backtest import run_backtest
from .core.engine import BacktestConfig
from .core.types import Trade
from .metrics import format_metrics
from .systems import SYSTEM_REGISTRY, build_suite


SUITES = [*SYSTEM_REGISTRY, "suite3", "suite6", "suite7"]
PLOT_FORMATS = (".png", ".svg", ".pdf")


# -- argument types -------------------------------------------------------
def _number(cast, low, *, above=False, below=None):
    """argparse type: ``cast(text)``, at least ``low`` (or strictly above it)."""

    def parse(text: str):
        value = cast(text)
        ok = value > low if above else value >= low
        if not ok or (below is not None and value >= below):
            limit = f"{'above' if above else 'at least'} {low}"
            limit += f" and below {below}" if below is not None else ""
            raise argparse.ArgumentTypeError(f"{text} must be {limit}")
        return value

    parse.__name__ = cast.__name__  # argparse names the type in "invalid ... value"
    return parse


def _date(text: str) -> str:
    try:
        return dt.date.fromisoformat(text).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a YYYY-MM-DD date") from None


def _grid(text: str) -> list[float]:
    parse = _number(float, 0.0, above=True)
    return [parse(part) for part in text.split(",") if part.strip()]


def _prepare_output(path: str) -> None:
    """Fail before a long run, not after it, when ``path`` cannot be written."""
    if path:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)


def _prepare_plot(path: str) -> None:
    if not path:
        return
    _prepare_output(path)
    if not path.lower().endswith(PLOT_FORMATS):
        raise ValueError(f"--plot needs a {'/'.join(PLOT_FORMATS)} file name, got {path!r}")
    try:
        import matplotlib  # noqa: F401
    except ImportError as exc:
        raise ImportError('--plot needs matplotlib: pip install -e ".[plot]"') from exc


# -- data -----------------------------------------------------------------
def _build_universe(args):
    universe = _load_data(args)
    warmup = BacktestConfig.warmup_bars
    if len(universe[args.market]) <= warmup:
        print(f"note: nothing trades in the first {warmup} bars; use a longer date range",
              file=sys.stderr)
    return universe


def _load_data(args):
    if args.start >= args.end:
        raise ValueError(f"--start {args.start} is not before --end {args.end}")
    if not args.symbols:
        from .data.synthetic import make_universe

        print(f"Data: synthetic, {args.stocks} stocks + {args.market}, seed {args.seed}")
        return make_universe(
            n_stocks=args.stocks,
            start=args.start,
            end=args.end,
            seed=args.seed,
            market_symbol=args.market,
        )
    from .data.yahoo import load_universe

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    if args.market not in symbols:
        symbols.append(args.market)
    print(f"Data: Yahoo Finance, {args.start} to {args.end}")
    universe = load_universe(symbols, args.start, args.end)
    if args.market not in universe:
        raise ValueError(f"no data for the market symbol {args.market!r}")
    if len(universe) == 1 and len(symbols) > 1:
        raise ValueError("no data for any of the requested stocks")
    return universe


def ascii_curve(equity, width: int = 60, height: int = 12) -> str:
    """Render an equity series as a small text chart (no plotting dependency)."""
    vals = [float(v) for v in equity]
    if len(vals) < 2:
        return ""
    n = min(width, len(vals))
    cols = [vals[int(i * (len(vals) - 1) / (n - 1))] for i in range(n)]
    lo, hi = min(cols), max(cols)
    span = (hi - lo) or 1.0
    levels = [round((v - lo) / span * (height - 1)) for v in cols]
    rows = []
    for r in range(height - 1, -1, -1):
        label = f"{lo + span * r / (height - 1):>12,.0f} |"
        rows.append(label + "".join("*" if lv == r else " " for lv in levels))
    return "\n".join(rows)


def cmd_run(args) -> int:
    for path in (args.csv, args.trades_csv):
        _prepare_output(path)
    _prepare_plot(args.plot)
    systems = build_suite(args.suite)
    universe = _build_universe(args)

    cfg = BacktestConfig(
        starting_equity=args.equity,
        slippage_pct=args.slippage / 100.0,
        commission_per_trade=args.commission,
    )
    print(f"Running '{args.suite}' on {len(universe)} symbols "
          f"({len(systems)} system(s))...")
    out = run_backtest(systems, universe, market_symbol=args.market, config=cfg)

    print()
    print(format_metrics(out.metrics))
    print(f"\nClosed trades: {len(out.trades)}")

    if args.chart:
        print("\nEquity curve")
        print(ascii_curve(out.equity["total_equity"]))

    if args.csv:
        out.equity.to_csv(args.csv)
        print(f"Equity curve written to {args.csv}")
    if args.trades_csv:
        import pandas as pd

        rows = [{**asdict(t), "direction": t.direction.name} for t in out.trades]
        ledger = pd.DataFrame(rows, columns=[f.name for f in fields(Trade)])
        ledger.to_csv(args.trades_csv, index=False)
        print(f"Trade ledger written to {args.trades_csv}")
    if args.plot:
        import pandas as pd

        from .plotting import plot_tearsheet

        benchmark = universe[args.market]["close"].copy()
        benchmark.index = pd.to_datetime(benchmark.index)
        plot_tearsheet(out.equity, benchmark=benchmark, title=f"ASTS — {args.suite}",
                       savepath=args.plot)
        print(f"Tear sheet written to {args.plot}")
    return 0


def cmd_montecarlo(args) -> int:
    from .analysis import monte_carlo_equity

    systems = build_suite(args.suite)
    universe = _build_universe(args)
    out = run_backtest(systems, universe, market_symbol=args.market)
    if not out.trades:
        print("No trades generated; cannot run Monte Carlo.", file=sys.stderr)
        return 1
    mc = monte_carlo_equity(
        out.equity, n_sims=args.sims, method=args.method, block=args.block, seed=args.seed
    )
    print(f"Backtest '{args.suite}': realised CAGR {out.metrics.cagr_pct}%, "
          f"maxDD {out.metrics.max_drawdown_pct}%\n")
    print(mc.summary())
    return 0


def cmd_sensitivity(args) -> int:
    from .analysis.sensitivity import format_sweep, run_sizing_sweep

    _prepare_output(args.csv)
    universe = _build_universe(args)
    print(f"Sizing sweep for '{args.suite}' "
          f"({len(args.risk_grid)}×{len(args.size_grid)} grid)...\n")
    df = run_sizing_sweep(args.suite, universe, args.risk_grid, args.size_grid,
                          market_symbol=args.market)
    print(format_sweep(df))
    if args.csv:
        df.to_csv(args.csv, index=False)
        print(f"\nFull grid written to {args.csv}")
    return 0


def cmd_walkforward(args) -> int:
    from .analysis import walk_forward

    universe = _build_universe(args)
    print(f"Walk-forward for '{args.suite}' "
          f"(IS {args.is_years}y / OOS {args.oos_years}y)...\n")
    wf = walk_forward(
        args.suite, universe, market_symbol=args.market,
        is_years=args.is_years, oos_years=args.oos_years,
        risk_grid=args.risk_grid, objective=args.objective,
    )
    print(wf.summary())
    return 0


def cmd_list(args) -> int:
    print("Systems:")
    for key, cls in SYSTEM_REGISTRY.items():
        print(f"  {key}: {cls.name}")
    print("\nSuites:")
    print("  suite3: Systems 1, 3 (long) + 2 (short)            [Chapter 7]")
    print("  suite6: Systems 1, 3, 4, 5 (long) + 2, 6 (short)   [Chapter 9]")
    print("  suite7: suite6 + System 7 catastrophe hedge        [Chapter 10]")
    return 0


def _add_data_args(sp, default_suite="suite7"):
    """Shared data-selection arguments for every command that needs a universe."""
    sp.add_argument("--suite", default=default_suite, type=str.lower, choices=SUITES,
                    metavar="SUITE",
                    help="system key (s1..s7) or suite (suite3/suite6/suite7)")
    source = sp.add_mutually_exclusive_group()
    source.add_argument("--synthetic", action="store_true",
                        help="use offline synthetic data (the default without --symbols)")
    source.add_argument("--symbols", default="", help="comma-separated tickers (real data)")
    sp.add_argument("--market", default="SPY", type=str.upper, help="market/benchmark symbol")
    sp.add_argument("--start", type=_date, default="2005-01-01", help="first day, YYYY-MM-DD")
    sp.add_argument("--end", type=_date, default="2019-12-31", help="last day, YYYY-MM-DD")
    sp.add_argument("--stocks", type=_number(int, 1), default=40, help="synthetic universe size")
    sp.add_argument("--seed", type=_number(int, 0), default=0, help="synthetic RNG seed")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="asts", description="Automated Stock Trading Systems")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("run", help="run a backtest")
    _add_data_args(r)
    r.add_argument("--equity", type=_number(float, 0, above=True), default=100_000.0,
                   help="starting equity")
    r.add_argument("--slippage", type=_number(float, 0, below=100), default=0.0,
                   help="adverse slippage in percent")
    r.add_argument("--commission", type=_number(float, 0), default=0.0,
                   help="flat $ per fill")
    r.add_argument("--csv", default="", help="write equity curve to CSV")
    r.add_argument("--trades-csv", default="", help="write trade ledger to CSV")
    r.add_argument("--chart", action="store_true", help="print the equity curve as a text chart")
    r.add_argument("--plot", default="", help="write a PNG/SVG tear sheet to this path")
    r.set_defaults(func=cmd_run)

    mc = sub.add_parser("montecarlo", help="Monte Carlo resampling of the equity curve")
    _add_data_args(mc)
    mc.add_argument("--sims", type=_number(int, 1), default=2000, help="number of simulations")
    mc.add_argument("--method", default="block", choices=["block", "iid"])
    mc.add_argument("--block", type=_number(int, 1), default=10, help="block size (block bootstrap)")
    mc.set_defaults(func=cmd_montecarlo)

    se = sub.add_parser("sensitivity", help="position-sizing sensitivity sweep (Ch. 5)")
    _add_data_args(se, default_suite="suite6")
    se.add_argument("--risk-grid", type=_grid, default=RISK_GRID)
    se.add_argument("--size-grid", type=_grid, default=SIZE_GRID)
    se.add_argument("--csv", default="", help="write the full grid to CSV")
    se.set_defaults(func=cmd_sensitivity)

    wf = sub.add_parser("walkforward", help="walk-forward optimization & OOS validation")
    _add_data_args(wf, default_suite="suite6")
    wf.add_argument("--is-years", type=_number(float, 0, above=True), default=4.0,
                    help="in-sample window (years)")
    wf.add_argument("--oos-years", type=_number(float, 0, above=True), default=2.0,
                    help="out-of-sample window (years)")
    wf.add_argument("--risk-grid", type=_grid, default=RISK_GRID)
    wf.add_argument("--objective", default="mar", choices=["mar", "cagr"])
    wf.set_defaults(func=cmd_walkforward)

    ls = sub.add_parser("list", help="list available systems and suites")
    ls.set_defaults(func=cmd_list)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, ImportError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
