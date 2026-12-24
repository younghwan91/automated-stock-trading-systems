"""Engine rules on tiny hand-built bars, where the right answer is known exactly."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from asts.analysis.sensitivity import suite_with_sizing
from asts.backtest import run_backtest
from asts.core.engine import BacktestConfig, BacktestEngine
from asts.core.system import Bars, CandidateSpec, ExitSpec, TradingSystem
from asts.core.types import Direction, OrderType, SizingParams
from asts.data.synthetic import make_universe
from asts.systems import build_suite

DAYS = [dt.date(2020, 1, 1) + dt.timedelta(days=k) for k in range(8)]


def _bars(symbol, closes, days=None):
    """Bars whose open/high/low equal the close; ``None`` closes are missing days."""
    days = days or DAYS
    kept = [(d, c) for d, c in zip(days, closes) if c is not None]
    px = np.array([c for _, c in kept], dtype=float)
    return Bars(symbol, [d for d, _ in kept], dict(open=px, high=px, low=px, close=px))


class BuyOnce(TradingSystem):
    """Enter at the open of day 1, optionally exit after ``hold`` bars."""

    name = "buy-once"

    def __init__(self, sizing=None, hold=None, direction=Direction.LONG):
        super().__init__(sizing or SizingParams(risk_pct=1e6, max_pct_size=1.0, max_positions=1))
        self.hold = hold
        self.direction = direction

    def entry_signal(self, b, i):
        if b.dates[i] != DAYS[0]:
            return None
        return CandidateSpec(
            rank_value=b.close[i], order_type=OrderType.MARKET_ON_OPEN,
            stop_atr_mult=1.0, atr=1e6,  # stop far out of reach
            reference_price=b.close[i],
        )

    def exit_signal(self, pos, b, i):
        if self.hold is not None and pos.bars_held >= self.hold:
            return ExitSpec(OrderType.MARKET_ON_CLOSE, "time_exit")
        return None


def _run(system, *bars, **cfg):
    data = {b.symbol: b for b in bars}
    engine = BacktestEngine([system], data, config=BacktestConfig(warmup_bars=0, **cfg))
    return engine.run()


SPY = _bars("SPY", [400.0] * 8)


def test_position_is_marked_at_last_close_when_symbol_skips_a_day():
    pf = _run(BuyOnce(), SPY, _bars("X", [100, 100, 130, None, 150, 150, 150, 150]))
    equity = [p.total_equity for p in pf.equity_curve]
    assert equity[2:5] == [130_000, 130_000, 150_000]
    assert pf.equity_curve[3].long_exposure == 130_000


def test_position_is_closed_at_last_close_when_its_data_ends():
    pf = _run(BuyOnce(), SPY, _bars("X", [100, 100, 50]))
    assert not pf.positions
    trade, = pf.closed_trades
    assert (trade.exit_reason, trade.exit_price, trade.pnl) == ("data_end", 50.0, -50_000)
    assert [p.total_equity for p in pf.equity_curve][2:] == [50_000] * 6


def test_trade_pnl_matches_cash_change_with_commission():
    pf = _run(BuyOnce(hold=1), SPY, _bars("X", [100, 100, 108, 108, 108, 108, 108, 108]),
              commission_per_trade=5.0)
    trade, = pf.closed_trades
    assert trade.pnl == pytest.approx(pf.cash - pf.starting_cash)


def test_unaffordable_candidate_does_not_use_up_the_slot():
    pf = _run(BuyOnce(), SPY, _bars("DEAR", [500_000.0] * 8), _bars("X", [100.0] * 8))
    assert [sym for _, sym in pf.positions] == ["X"]


def test_stock_systems_do_not_trade_the_market_symbol():
    pf = _run(BuyOnce(), SPY)
    assert not pf.positions and not pf.closed_trades


def test_hedge_trades_whatever_the_market_symbol_is():
    for market in ("SPY", "^GSPC"):
        universe = make_universe(3, "2008-01-01", "2012-12-31", seed=1, market_symbol=market)
        out = run_backtest(build_suite("s7"), universe, market_symbol=market)
        assert out.trades
        assert {t.symbol for t in out.trades} == {market}


@pytest.mark.parametrize("resize", [False, True])
def test_hedge_in_suite7_is_twenty_percent_of_equity(resize):
    """The sizing sweep turns the stock systems' levers, not the hedge's."""
    universe = make_universe(3, "2008-01-01", "2012-12-31", seed=1)
    systems = suite_with_sizing("suite7", risk_pct=0.01) if resize else build_suite("suite7")
    hedge = [s for s in systems if s.market_only]
    out = run_backtest(hedge, universe)
    first = out.trades[0]
    assert first.shares * first.entry_price == pytest.approx(20_000, rel=0.03)


def test_wiped_out_account_reports_minus_100_percent_cagr():
    idx = pd.to_datetime(DAYS)

    def frame(close):
        close = np.asarray(close, dtype=float)
        return pd.DataFrame(dict(open=close, high=close, low=close, close=close, volume=1), idx)

    universe = {"SPY": frame([400] * 8), "X": frame([100, 100, 300, 300, 300, 300, 300, 300])}
    out = run_backtest([BuyOnce(direction=Direction.SHORT)], universe,
                       config=BacktestConfig(warmup_bars=0))
    assert out.metrics.ending_equity < 0
    assert out.metrics.cagr_pct == -100.0


def test_benchmark_correlation_survives_timezone_aware_index():
    naive = make_universe(6, "2008-01-01", "2011-12-31", seed=1)
    aware = {s: df.tz_localize("America/New_York") for s, df in naive.items()}
    a = run_backtest(build_suite("s7"), naive).metrics
    b = run_backtest(build_suite("s7"), aware).metrics
    assert a.benchmark_corr != 0.0
    assert a == b
