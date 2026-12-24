# Results on the synthetic universe

Everything here comes from `python examples/run_suite.py` — 41 synthetic
symbols, 2006-01-02 → 2018-12-31, seed 2. It is **not** a claim about live
trading, and the numbers are not a recommendation to trade anything. Their only
job is to show that the suites behave the way the book says they should.

## Per-system and combined

| strategy | CAGR% | MaxDD% | MAR | Sharpe | Trades | Bench. corr |
|---|--:|--:|--:|--:|--:|--:|
| s1 Long Trend High Momentum | 15.58 | -27.95 | 0.56 | 0.89 | 296 | -0.002 |
| s2 Short RSI Thrust | 3.19 | -9.37 | 0.34 | 0.81 | 670 | -0.014 |
| s3 Long MR Selloff | 0.75 | -1.69 | 0.44 | 0.78 | 23 | 0.032 |
| s4 Long Trend Low Vol | 5.57 | -17.09 | 0.33 | 0.59 | 274 | -0.014 |
| s5 Long MR High ADX Reversal | 0.54 | -3.24 | 0.17 | 0.39 | 36 | 0.019 |
| s6 Short MR Six-Day Surge | 0.57 | -4.25 | 0.13 | 0.27 | 133 | 0.007 |
| s7 Catastrophe Hedge | 1.17 | -32.07 | 0.04 | 0.20 | 16 | **-0.575** |
| **suite3** (Ch. 7) | 12.10 | -11.37 | 1.06 | 1.20 | 989 | -0.004 |
| **suite6** (Ch. 9) | 7.98 | -7.73 | 1.03 | **1.21** | 1432 | -0.005 |
| **suite7** (Ch. 10) | 8.05 | -7.30 | **1.10** | **1.21** | 1448 | -0.138 |

How to read the table:

- **No costs.** Slippage and commission are 0 unless you set `--slippage` /
  `--commission`; borrow fees, margin interest and interest on cash are not
  modelled. At 0.1% slippage per fill, MAR falls to 0.85 (suite3), 0.78 (suite6)
  and 0.95 (suite7).
- **Warmup.** Nothing trades in the first 200 bars, but CAGR counts them.
- **Closed trades only.** Trades, win rate and payoff ignore positions still open
  at the end; equity includes them at market value.
- **Correlation.** Synthetic stocks are generated independently of the index, so
  near-zero correlation is built in, except for System 7, which trades the index.

Two things to read off it:

- **Combining beats picking.** No individual system reaches MAR 0.6; every
  combined suite clears 1.0 (before costs), and max drawdown drops by 2.5–3.8× against the best
  single system (System 1).
- **The hedge earns its keep inside the suite.** System 7 is the worst standalone
  line in the table (MAR 0.04) and the only one with strongly negative benchmark
  correlation. It is built to bleed most of the time and pay in crashes; here it
  takes suite7's benchmark correlation from about 0 to -0.14.

Absolute numbers depend on the synthetic data and **will not** match the book,
which uses a real survivorship-bias-free 1995–2019 universe. What reproduces is
the qualitative signature of each system — direction, holding period, win rate. The rule tables are in [`systems_spec.md`](systems_spec.md).

## Tear sheet

`asts run --suite suite7 --synthetic --seed 2 --start 2006-01-01 --end 2018-12-31
--plot suite7.png` (needs `pip install -e ".[plot]"`) renders equity against the benchmark (log), the underwater
drawdown curve, and long/short exposure:

![tear sheet](tearsheet_example.png)

## Robustness checks

One backtest is one lucky path. `python examples/robustness.py`, or:

```bash
asts montecarlo  --suite suite6 --synthetic --sims 2000   # outcome distribution, tail risk
asts sensitivity --suite suite6 --synthetic               # sizing trade-off grid (Ch. 5)
asts walkforward --suite suite6 --synthetic               # tune in-sample, validate OOS
```

- **Monte Carlo** — block/iid bootstrap of daily returns → percentiles of
  CAGR/MaxDD plus `P(maxDD < −20%)` and `P(loss)`.
- **Sizing sensitivity** — same rules, varied `risk_pct` × `max_pct_size`. CAGR
  and drawdown rise together, which is the Chapter 5 point.
- **Walk-forward** — optimizes the percent-risk lever in-sample, validates
  out-of-sample, and compares against a fixed-2% baseline to expose overfitting.

Full guide: [`robustness.md`](robustness.md).
