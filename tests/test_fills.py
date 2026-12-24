"""Order fills, stops and exits on hand-built bars with exact expected prices."""

import datetime as dt

import numpy as np
import pytest

from asts.core.engine import BacktestConfig, BacktestEngine
from asts.core.system import Bars, CandidateSpec, ExitSpec, TradingSystem
from asts.core.types import Direction, OrderType, SizingParams

LONG, SHORT = Direction.LONG, Direction.SHORT
MOO, MOC, LIMIT = OrderType.MARKET_ON_OPEN, OrderType.MARKET_ON_CLOSE, OrderType.LIMIT
DAYS = [dt.date(2020, 1, 1) + dt.timedelta(days=k) for k in range(6)]
FLAT = (100, 100, 100, 100)


def _bars(symbol, *ohlc):
    """One (open, high, low, close) per day; the last one repeats to the end."""
    rows = np.array(list(ohlc) + [ohlc[-1]] * (len(DAYS) - len(ohlc)), dtype=float)
    return Bars(symbol, DAYS, dict(zip(("open", "high", "low", "close"), rows.T)))


class Scripted(TradingSystem):
    """Signals an entry on day 0 only; every order detail is a parameter."""

    name = "scripted"

    def __init__(self, direction=LONG, limit=None, stop=50.0, trail=None, exit_order=None,
                 slots=1, signal_day=0):
        super().__init__(SizingParams(risk_pct=1.0, max_pct_size=0.1, max_positions=slots))
        self.direction, self.limit, self.stop = direction, limit, stop
        self.trail_pct, self.exit_order, self.signal_day = trail, exit_order, signal_day

    def entry_signal(self, b, i):
        if i != self.signal_day:
            return None
        return CandidateSpec(
            rank_value=b.close[i], order_type=LIMIT if self.limit else MOO,
            stop_atr_mult=1.0, atr=self.stop, reference_price=b.close[i], limit_price=self.limit,
        )

    def exit_signal(self, pos, b, i):
        return ExitSpec(self.exit_order, "scheduled") if self.exit_order else None


def _run(system, *bars, warmup=0, **cfg):
    data = {b.symbol: b for b in (_bars("SPY", FLAT), *bars)}
    config = BacktestConfig(warmup_bars=warmup, **cfg)
    return BacktestEngine([system], data, config=config).run()


def _entry(pf):
    pos, = pf.positions.values()
    return DAYS.index(pos.entry_date), pos.entry_price


def _exit(pf):
    trade, = pf.closed_trades
    return DAYS.index(trade.exit_date), trade.exit_price, trade.exit_reason


def test_market_order_fills_at_the_next_open():
    assert _entry(_run(Scripted(), _bars("X", FLAT, (103, 110, 90, 105)))) == (1, 103)


@pytest.mark.parametrize("direction, limit, day1, fill", [
    (LONG, 95, (100, 101, 94, 99), 95),     # touched during the day
    (LONG, 95, (92, 96, 91, 95), 92),       # opened below the limit: better price
    (SHORT, 105, (100, 106, 99, 101), 105),
    (SHORT, 105, (108, 109, 104, 105), 108),
])
def test_limit_order_fill_price(direction, limit, day1, fill):
    pf = _run(Scripted(direction, limit=limit), _bars("X", FLAT, day1, FLAT))
    assert _entry(pf) == (1, fill)


@pytest.mark.parametrize("direction, limit", [(LONG, 95), (SHORT, 105)])
def test_untouched_limit_order_expires_after_one_day(direction, limit):
    pf = _run(Scripted(direction, limit=limit), _bars("X", FLAT, FLAT, (100, 120, 80, 100)))
    assert not pf.positions and not pf.closed_trades


@pytest.mark.parametrize("direction, day2, fill", [
    (LONG, (99, 101, 85, 95), 90),
    (LONG, (80, 85, 78, 82), 80),           # gapped through the stop
    (SHORT, (101, 115, 99, 105), 110),
    (SHORT, (120, 125, 118, 121), 120),
])
def test_stop_fill_price(direction, day2, fill):
    pf = _run(Scripted(direction, stop=10), _bars("X", FLAT, FLAT, day2))
    assert _exit(pf) == (2, fill, "stop_loss")


@pytest.mark.parametrize("direction", [LONG, SHORT])
def test_stop_is_not_active_on_the_entry_day(direction):
    pf = _run(Scripted(direction, stop=10), _bars("X", FLAT, (100, 150, 50, 100), FLAT))
    assert _entry(pf) == (1, 100)


@pytest.mark.parametrize("direction, best, worse, day4, fill", [
    (LONG, 200, 180, (170, 175, 140, 160), 150),     # 25% below the best close
    (SHORT, 60, 70, (71, 80, 70, 72), 75),           # 25% above the best close
])
def test_trailing_stop_follows_the_best_close(direction, best, worse, day4, fill):
    pf = _run(Scripted(direction, stop=80, trail=0.25),
              _bars("X", FLAT, FLAT, (best,) * 4, (worse,) * 4, day4))
    assert _exit(pf) == (4, fill, "stop_loss")


def test_trailing_stop_ignores_intraday_highs():
    pf = _run(Scripted(stop=80, trail=0.25),
              _bars("X", FLAT, FLAT, (100, 200, 100, 100), (100, 100, 90, 100), FLAT))
    assert not pf.closed_trades


@pytest.mark.parametrize("order, fill", [(MOO, 104), (MOC, 107)])
def test_scheduled_exit_fills_the_day_after_the_signal(order, fill):
    pf = _run(Scripted(exit_order=order), _bars("X", FLAT, FLAT, (104, 108, 103, 107)))
    assert _exit(pf) == (2, fill, "scheduled")


def test_intraday_stop_comes_before_a_market_on_close_exit():
    pf = _run(Scripted(stop=10, exit_order=MOC), _bars("X", FLAT, FLAT, (100, 100, 85, 98)))
    assert _exit(pf) == (2, 90, "stop_loss")


def test_highest_ranked_candidates_take_the_slots():
    symbols = [_bars(f"P{p}", (p,) * 4) for p in (20, 50, 30, 40)]
    pf = _run(Scripted(slots=2, stop=15), *symbols)
    assert {sym for _, sym in pf.positions} == {"P50", "P40"}


def test_open_positions_count_against_the_slots():
    system = Scripted(slots=1)
    system.entry_signal = lambda b, i: Scripted.entry_signal(system, b, 0)  # signal daily
    pf = _run(system, _bars("X", FLAT), _bars("Y", FLAT))
    assert len(pf.positions) == 1


def test_new_positions_are_sized_on_current_equity():
    system = Scripted()
    system.sizing.max_pct_size, system.stop = 1.0, 60.0
    system.entry_signal = lambda b, i: Scripted.entry_signal(system, b, 0)  # signal daily
    system.exit_order = MOC
    pf = _run(system, _bars("X", FLAT, FLAT, (200, 200, 200, 200)))
    assert pf.closed_trades[0].pnl == 100_000
    second, = pf.positions.values()
    assert second.shares == 2 * pf.closed_trades[0].shares


@pytest.mark.parametrize("warmup, entered", [(2, True), (3, False)])
def test_no_signals_before_warmup_is_over(warmup, entered):
    pf = _run(Scripted(signal_day=2), _bars("X", FLAT), warmup=warmup)
    assert bool(pf.positions) is entered


@pytest.mark.parametrize("direction, entry, exit_", [(LONG, 101, 99), (SHORT, 99, 101)])
def test_slippage_is_adverse_on_both_fills(direction, entry, exit_):
    pf = _run(Scripted(direction, exit_order=MOC), _bars("X", FLAT), slippage_pct=0.01)
    trade, = pf.closed_trades
    assert (trade.entry_price, trade.exit_price) == pytest.approx((entry, exit_))
