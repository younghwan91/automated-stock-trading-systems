import csv
import sys

import pytest

from asts.cli import ascii_curve, main

SMALL = ["--stocks", "5", "--start", "2012-01-01", "--end", "2014-12-31"]


def test_ascii_curve_shape():
    out = ascii_curve([100 + i for i in range(200)], width=30, height=8)
    lines = out.splitlines()
    assert len(lines) == 8
    assert all("|" in ln for ln in lines)
    assert out.count("*") == 30


def test_run_chart_flag(capsys):
    assert main(["run", "--suite", "suite3", "--synthetic", "--stocks", "10", "--chart"]) == 0
    out = capsys.readouterr().out
    assert "Equity curve" in out
    assert "Data: synthetic, 10 stocks" in out


def test_run_writes_csv_files_into_a_new_directory(tmp_path, capsys):
    equity, trades = tmp_path / "out" / "equity.csv", tmp_path / "out" / "trades.csv"
    assert main(["run", "--suite", "s2", *SMALL, "--csv", str(equity),
                 "--trades-csv", str(trades)]) == 0
    rows = list(csv.DictReader(trades.open()))
    assert f"Closed trades: {len(rows)}\n" in capsys.readouterr().out
    assert {r["direction"] for r in rows} == {"SHORT"}
    assert equity.read_text().startswith("date,total_equity")


@pytest.mark.parametrize("argv", [
    ["run", "--suite", "nope"],
    ["run", "--start", "2014-13-01"],
    ["run", "--equity", "0"],
    ["run", "--slippage", "150"],
    ["run", "--synthetic", "--symbols", "AAPL"],
    ["montecarlo", "--block", "0"],
    ["walkforward", "--risk-grid", "0.01,x"],
])
def test_bad_arguments_are_usage_errors(argv, capsys):
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 2
    assert "error: argument" in capsys.readouterr().err


@pytest.mark.parametrize("argv, message", [
    (["run", "--start", "2015-01-01", "--end", "2014-01-01"], "is not before"),
    (["run", *SMALL, "--plot", "x.foo"], "--plot needs"),
    (["walkforward", "--suite", "s1", *SMALL], "too short"),
    (["walkforward", "--suite", "s1", *SMALL, "--oos-years", "0.01"], "at least one month"),
])
def test_failed_runs_print_one_line_and_exit_2(argv, message, capsys):
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and message in err


def test_plot_without_matplotlib_fails_before_the_run(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "matplotlib", None)
    assert main(["run", *SMALL, "--plot", "x.png"]) == 2
    captured = capsys.readouterr()
    assert "matplotlib" in captured.err
    assert "Performance" not in captured.out


def test_range_inside_the_warmup_says_why_nothing_traded(capsys):
    argv = ["run", "--suite", "s1", "--stocks", "2", "--start", "2015-01-01"]
    assert main([*argv, "--end", "2015-03-31"]) == 0
    assert "first 200 bars" in capsys.readouterr().err
    assert main([*argv, "--end", "2016-12-31"]) == 0
    assert "first 200 bars" not in capsys.readouterr().err
