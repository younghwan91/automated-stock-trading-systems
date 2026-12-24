"""Every rule in docs/systems_spec.md: a bar that qualifies, then one broken rule at a time."""

import datetime as dt

import numpy as np
import pytest

from asts.core.system import Bars
from asts.core.types import OrderType, Position
from asts.systems import SYSTEM_REGISTRY

# Per system: a qualifying signal bar, then {column: value that just fails its rule}.
# close[-1] and close[-2] are the two closes before the signal bar.
SETUPS = {
    "s1": (dict(close=5.0, advol_20=50_000_001, sma_25=11, sma_50=10, roc_200=30, atr_20=1),
           dict(close=4.99, advol_20=50_000_000, sma_25=10, roc_200=np.nan)),
    "s2": (dict(close=5.0, prev=4.9, prev2=4.8, advol_20=25_000_001, atrp_10=3.0, rsi_3=90.1,
                adx_7=40, atr_10=1),
           dict(close=4.99, prev=5.0, prev2=4.9, advol_20=25_000_000, atrp_10=2.99, rsi_3=90.0)),
    "s3": (dict(close=1.0, avgvol_50=1_000_000, atrp_10=5.0, sma_150=0.99, ret_3=-0.125,
                atr_10=0.1),
           dict(close=0.99, avgvol_50=999_999, atrp_10=4.99, sma_150=1.0, ret_3=-0.124)),
    "s4": (dict(close=100.0, advol_50=100_000_001, hv_100=10.0, sma_200=99, rsi_4=20, atr_40=2),
           dict(close=99.0, advol_50=100_000_000, hv_100=40.1, rsi_4=np.nan)),
    "s5": (dict(close=100.0, avgvol_50=500_000, advol_50=2_500_000, atrp_10=4.1, atr_10=4.1,
                sma_100=95.8, adx_7=55.1, rsi_3=49.9),
           dict(close=99.8, avgvol_50=499_999, advol_50=2_499_999, atrp_10=4.0, adx_7=55.0,
                rsi_3=50.0)),
    "s6": (dict(close=5.0, prev=4.9, prev2=4.8, advol_50=10_000_000, ret_6=0.20, atr_10=1),
           dict(close=4.99, prev=5.0, prev2=4.9, advol_50=9_999_999, ret_6=0.199)),
    "s7": (dict(close=90.0, lowest_close_50=90.0, atr_40=2), dict(close=90.01)),
}
# key: (order type, limit / close, stop multiple, ATR column, ranking column, ranking sign)
ORDERS = {
    "s1": (OrderType.MARKET_ON_OPEN, None, 5.0, "atr_20", "roc_200", 1),
    "s2": (OrderType.LIMIT, 1.04, 3.0, "atr_10", "adx_7", 1),
    "s3": (OrderType.LIMIT, 0.93, 2.5, "atr_10", "ret_3", -1),
    "s4": (OrderType.MARKET_ON_OPEN, None, 1.5, "atr_40", "rsi_4", -1),
    "s5": (OrderType.LIMIT, 0.97, 3.0, "atr_10", "adx_7", 1),
    "s6": (OrderType.LIMIT, 1.05, 3.0, "atr_10", "ret_6", 1),
    "s7": (OrderType.MARKET_ON_OPEN, None, 3.0, "atr_40", None, 1),
}


def _signal(key, **changes):
    row = {**SETUPS[key][0], **changes}
    closes = [row.pop("prev2", 1.0), row.pop("prev", 1.0), row.pop("close")]
    cols = {name: np.full(3, float(value)) for name, value in row.items()}
    cols["close"] = np.array(closes)
    return SYSTEM_REGISTRY[key]().entry_signal(Bars("X", [None] * 3, cols), 2)


@pytest.mark.parametrize("key", SETUPS)
def test_order_for_a_qualifying_setup(key):
    row = SETUPS[key][0]
    order, limit, stop, atr, rank, sign = ORDERS[key]
    spec = _signal(key)
    assert (spec.order_type, spec.stop_atr_mult, spec.atr) == (order, stop, row[atr])
    assert spec.limit_price == (pytest.approx(row["close"] * limit) if limit else None)
    if rank:
        assert spec.rank_value == sign * row[rank]


@pytest.mark.parametrize("key, column", [(k, c) for k, (_, bad) in SETUPS.items() for c in bad])
def test_each_rule_rejects_on_its_own(key, column):
    assert _signal(key, **{column: SETUPS[key][1][column]}) is None


@pytest.mark.parametrize("key, column", [("s1", "sma_100"), ("s4", "sma_200")])
def test_trend_systems_need_an_index_uptrend(key, column):
    system = SYSTEM_REGISTRY[key]()
    market = Bars("SPY", [None] * 2, {"close": np.array([100.0, 100.1]),
                                      column: np.array([100.0, 100.0])})
    assert not system.market_filter(market, 0)
    assert system.market_filter(market, 1)


def test_trailing_stops():
    trails = {key: cls.trail_pct for key, cls in SYSTEM_REGISTRY.items()}
    assert trails == {"s1": 0.25, "s4": 0.20, **dict.fromkeys(("s2", "s3", "s5", "s6", "s7"))}


MOO, MOC = OrderType.MARKET_ON_OPEN, OrderType.MARKET_ON_CLOSE


# Entry at 100 with ATR 5: the close that just reaches the target, one that just misses it,
# and the last holding day.
@pytest.mark.parametrize("key, hit, miss, max_days, order", [
    ("s2", 96.0, 96.1, 2, MOC),
    ("s3", 104.0, 103.9, 3, MOC),
    ("s5", 105.0, 104.9, 6, MOO),
    ("s6", 95.0, 95.1, 3, MOC),
])
def test_mean_reversion_exits(key, hit, miss, max_days, order):
    system = SYSTEM_REGISTRY[key]()

    def exit_(close, held):
        pos = Position(system.name, "X", system.direction, 1, dt.date(2020, 1, 1), 100.0, 0.0,
                       atr_at_entry=5.0, bars_held=held)
        spec = system.exit_signal(pos, Bars("X", [None], {"close": np.array([close])}), 0)
        return spec and (spec.order_type, spec.reason)

    assert exit_(hit, 1) == (order, "profit_target")
    assert exit_(miss, max_days - 1) is None
    assert exit_(miss, max_days) == (order, "time_exit")


def test_hedge_covers_on_a_70_day_closing_high():
    system = SYSTEM_REGISTRY["s7"]()
    bars = Bars("SPY", [None] * 2, {"close": np.array([99.0, 100.0]),
                                    "highest_close_70": np.array([100.0, 100.0])})
    assert system.exit_signal(None, bars, 0) is None
    assert system.exit_signal(None, bars, 1).order_type is MOO
