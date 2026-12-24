"""Position-sizing sensitivity — the book's central Chapter 5 demonstration.

"Through position sizing we can completely change the returns ... with the exact
same buy and sell decisions." This sweep keeps the buy/sell logic fixed and
varies only the percent-risk and percent-size levers, tabulating how CAGR and
maximum drawdown move together. Conservative sizing buys a smaller drawdown at
the cost of CAGR; aggressive sizing does the opposite.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pandas as pd

from ..backtest import build_bars, run_on_bars
from ..core.engine import BacktestConfig
from ..systems import build_suite

RISK_GRID = (0.005, 0.01, 0.02, 0.03, 0.05)
SIZE_GRID = (0.05, 0.10, 0.20)


def suite_with_sizing(suite_name: str, **levers: float):
    """Rebuild a suite, overriding sizing levers but keeping allocations.

    The market hedge keeps its own sizing: it is a flat percent of equity, so
    percent-risk and the per-stock size cap do not apply to it.
    """
    systems = build_suite(suite_name)
    for s in systems:
        if not s.market_only:
            s.sizing = replace(s.sizing, **levers)
    return systems


def run_sizing_sweep(
    suite_name: str,
    universe: dict,
    risk_grid: Sequence[float] = RISK_GRID,
    size_grid: Sequence[float] = SIZE_GRID,
    market_symbol: str = "SPY",
    config: BacktestConfig | None = None,
) -> pd.DataFrame:
    """Return a tidy DataFrame of metrics over the (risk_pct × max_pct_size) grid."""
    bars = build_bars(universe)
    rows = []
    for risk in dict.fromkeys(risk_grid):  # a repeated value would break the pivot
        for size in dict.fromkeys(size_grid):
            systems = suite_with_sizing(suite_name, risk_pct=risk, max_pct_size=size)
            out = run_on_bars(systems, bars, market_symbol=market_symbol, config=config)
            m = out.metrics
            rows.append(
                {
                    "risk_pct": risk,
                    "max_pct_size": size,
                    "cagr_pct": m.cagr_pct,
                    "max_drawdown_pct": m.max_drawdown_pct,
                    "mar": m.mar,
                    "sharpe": m.sharpe,
                    "volatility_pct": m.volatility_pct,
                    "trades": m.num_trades,
                }
            )
    return pd.DataFrame(rows)


def format_sweep(df: pd.DataFrame) -> str:
    """Pretty CAGR / MaxDD pivot tables for quick reading."""
    cagr = df.pivot(index="risk_pct", columns="max_pct_size", values="cagr_pct")
    dd = df.pivot(index="risk_pct", columns="max_pct_size", values="max_drawdown_pct")
    return (
        "CAGR % by (risk_pct rows × max_pct_size cols)\n"
        + cagr.round(2).to_string()
        + "\n\nMax Drawdown % by (risk_pct rows × max_pct_size cols)\n"
        + dd.round(2).to_string()
    )
