"""The Yahoo loader and its cache, against a stand-in for yfinance."""

import sys
import types

import numpy as np
import pandas as pd
import pytest

from asts.cli import main
from asts.data.yahoo import load_symbol


@pytest.fixture
def yahoo(monkeypatch, tmp_path):
    """Fake ``yfinance.download`` with Yahoo's exclusive end; records its calls."""
    fake = types.SimpleNamespace(calls=[], missing=set(), blank=set())

    def download(symbol, start, end, **_):
        fake.calls.append(symbol)
        days = pd.bdate_range(start, end, inclusive="left")
        if symbol in fake.missing:
            return pd.DataFrame()
        px = np.nan if symbol in fake.blank else 100.0 + np.arange(len(days)) % 7
        cols = ["Open", "High", "Low", "Close", "Volume"]
        return pd.DataFrame({c: px for c in cols}, index=days)

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=download))
    monkeypatch.chdir(tmp_path)
    return fake


def test_end_date_is_included_and_finished_ranges_are_cached(yahoo):
    first = load_symbol("AAPL", "2019-12-02", "2019-12-31")
    again = load_symbol("AAPL", "2019-12-02", "2019-12-31")
    assert first.index[-1] == pd.Timestamp("2019-12-31")
    assert yahoo.calls == ["AAPL"]
    pd.testing.assert_frame_equal(first, again, check_freq=False, check_names=False)


def test_ranges_still_open_are_downloaded_again(yahoo):
    today = pd.Timestamp.now("UTC").date()
    start = today - pd.Timedelta(days=30)
    for _ in range(2):
        load_symbol("AAPL", str(start), str(today))
    assert yahoo.calls == ["AAPL", "AAPL"]


def test_blank_download_is_an_error_and_is_not_cached(yahoo):
    yahoo.blank.add("AAPL")
    with pytest.raises(ValueError, match="no complete daily bars"):
        load_symbol("AAPL", "2019-12-02", "2019-12-31")
    yahoo.blank.clear()
    assert len(load_symbol("AAPL", "2019-12-02", "2019-12-31")) == 22


def test_interrupted_cache_write_leaves_no_cache(yahoo, monkeypatch):
    def broken(self, path, *a, **k):
        with open(path, "w") as fh:
            fh.write("Date,open\n2019-12-02,1")
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(pd.DataFrame, "to_csv", broken)
        with pytest.raises(KeyboardInterrupt):
            load_symbol("AAPL", "2019-12-02", "2019-12-31")
    assert len(load_symbol("AAPL", "2019-12-02", "2019-12-31")) == 22


@pytest.mark.parametrize("symbol", ["AAPL MSFT", "../x", ""])
def test_malformed_symbols_are_rejected(yahoo, symbol):
    with pytest.raises(ValueError, match="invalid symbol"):
        load_symbol(symbol, "2019-12-02", "2019-12-31")
    assert not yahoo.calls


RANGE = ["--start", "2018-01-01", "--end", "2019-12-31"]


def test_market_symbol_case_does_not_matter(yahoo):
    assert main(["run", "--symbols", "aapl,SPY", "--market", "spy", *RANGE]) == 0
    assert yahoo.calls == ["AAPL", "SPY"]


@pytest.mark.parametrize("command", ["run", "montecarlo", "sensitivity", "walkforward"])
def test_missing_market_data_is_one_clear_error(yahoo, command, capsys):
    yahoo.missing.add("SPY")
    assert main([command, "--symbols", "AAPL", *RANGE]) == 2
    assert "no data for the market symbol 'SPY'" in capsys.readouterr().err


def test_run_stops_when_no_stock_could_be_loaded(yahoo, capsys):
    yahoo.missing.add("AAPL")
    assert main(["run", "--symbols", "AAPL", *RANGE]) == 2
    assert "requested stocks" in capsys.readouterr().err


def test_missing_yfinance_names_the_extra(monkeypatch, tmp_path, capsys):
    monkeypatch.setitem(sys.modules, "yfinance", None)
    monkeypatch.chdir(tmp_path)
    assert main(["run", "--symbols", "AAPL", *RANGE]) == 2
    assert 'pip install -e ".[data]"' in capsys.readouterr().err
