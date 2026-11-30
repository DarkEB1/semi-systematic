# backtest

A daily backtesting engine for any position-based strategy: a strategy says what it wants to hold
after each close, the engine fills it, pays the costs, values the book every day and reports the
P&L, split by instrument and cause; then it evaluates the whole family of variants that was tried,
with a haircut for the search (Daniel and Paleologo). It is a tool in the sense of [tools/README.md](../README.md):
it takes market data and a strategy as arguments and never reads the bucket, `.env` or the
repository. The engine and the bridge are
[ADR-0014](../../knowledge/decisions/ADR-0014-backtest-engine.md), the evaluation layer
[ADR-0013](../../knowledge/decisions/ADR-0013-backtest-tool-from-daniel-paleologo.md), and short
borrow and dividends
[ADR-0015](../../knowledge/decisions/ADR-0015-backtest-borrow-dividends.md).

## Use

```python
from backtest import BpsCost, FxPair, Market, Strategy, metrics, run, run_weights

market = Market.from_long(
    spots, value="value", extras={"rates": Market.from_long(rates, symbol="currency", value="rate")}
)

# A strategy that is a table of weights (date | EURUSD | USDBRL ...), rebalanced on each row:
res = run_weights(weights, market, instruments={s: FxPair(s) for s in pairs}, costs=BpsCost(5))


# A strategy that decides day by day and keeps state:
class Mine(Strategy):
    def on_day(self, ctx):
        closes = ctx.market.closes("USDBRL", lookback=200)  # never past today
        ...
        return ctx.quantities({FxPair("USDBRL"): -0.5})  # weights of NAV -> quantities


res = run(Mine(), market, capital=1_000_000, costs=BpsCost(5))

res.daily  # date | nav | pnl | cash | gross | net | traded | cost
res.attribution()  # per instrument: price, cashflow (carry), cost, pnl
metrics(res, periods_per_year=260)  # returns, vol, Sharpe, drawdown, turnover, cost drag
```

The experiment loads the data (through `quant.data`) and builds the `Market`; the engine sees
nothing else.

Then evaluate every variant tried, out of sample, in one haircut:

```python
from backtest import evaluate, walk_forward_weights


def fit(view, window):  # view: market frozen at the last training close
    lookback = choose_on(view, window)  # the caller's model
    return lambda today: signal(today, lookback)  # today: market frozen at the decision close


results = {}
for name, f in candidates.items():  # every variant, the abandoned ones included
    w = walk_forward_weights(f, market, train=750, test=21)
    results[name] = run_weights(w, market, instruments=..., start=w["date"][0], costs=costs)

table, R = evaluate(results, kappa=0.05, delta=0.01, seed=0, start=first_test_date)
table  # candidate | days | mean | sharpe | lower_bound | ann_mean | ann_lower_bound
```

## How it works

Three layers, and the engine between them:

| piece | module | job |
|---|---|---|
| `Market` | `market.py` | prices by symbol and day, named `extras` (rates, surfaces), the accounting `currency`, `rate()` conversion; `MarketView` is the same data frozen at one day |
| `Instrument` | `instruments/` | what one unit is worth (`value`), what it pays (`cashflow`), its `exposure`; `Cash` (stocks, ETFs, indices, any quote currency), `FxPair` (spot FX with carry; crosses held as two legs) |
| `Strategy`, `Context` | `strategy.py` | the user's code: `on_day(ctx)` returns target quantities, `None` to change nothing |
| `CostModel` | `costs.py` | the charge on each fill (`BpsCost`, bp of notional per id or bucket; `PerUnitCost`) and on each day held (`BorrowCost`, bp a year on the value of a short), summed with `+` |
| `run` | `engine.py` | the day loop: pay holding costs, revalue and pay cashflows, fill due orders, ask the strategy, fill, record |
| `run_weights` | `weights.py` | wraps a weight table in a `TargetWeights` strategy and calls `run` |
| `Result`, `metrics` | `result.py`, `metrics.py` | the tables (`daily`, `positions`, `trades`, `pnl`) and the summary |

The books are cash plus marks: buying lowers cash, `nav = cash + sum(quantity * value)`, and a
day's P&L is the change in NAV, so longs, shorts and every asset class are counted the same way.
A decision taken at a close fills at that close (`delay=0`) or a later one (`delay=1`) and earns
the move from then on, never the move that produced it. A missing observation is a missing day,
never a zero return: the mark is kept and the order waits for the next price. Data a strategy
reads through `ctx.market` stops at today (`LookaheadError` otherwise); `extras` are not guarded.

## Conventions it applies

From [conventions.md](../../knowledge/context/conventions.md): simple returns, no forward-filling
of prices, a flat half-spread per trade by bucket (`BpsCost.by_bucket`), amounts in one accounting
currency (USD unless the `Market` says otherwise). FX: being long a pair is long its base; one
unit of `USDBRL` is 1 BRL owed, so a long earns `1 - S0/S1` per dollar; carry accrues daily as
`exposure * (r_base - r_quote) * days / 360` from rates known at the previous close.

## Borrow and dividends

`BorrowCost(bps)` charges a yearly fee, in basis points, on the value of every short at the
previous close, for each calendar day held, on 360 days: `BpsCost(15) + BorrowCost({"XYZ": 2500},
default=50)`. A short in an id with no rate and no default raises. The fee is in `daily.cost` and
in the `cost` column of `Result.pnl`. A short is any position whose quantity and unit value have
opposite signs, so a default rate also charges a short `EURUSD` and a long `USDBRL`: with FX in the
book, give the rates per id and the pairs zero.

A `Cash` instrument pays the amounts in `market.extras["dividends"]` (a `Market` of amount per
unit on the ex-date, in the quote currency) to whoever held the unit at the previous close; a short
pays them. Give it prices adjusted for splits but not for dividends, with the dividends on the same
split basis: a dividend-adjusted series counts the dividend twice, and a raw close books every
split as P&L. `Cash("SPY", dividends=None)` switches it off.

## Risk of a run

The risk layer reads a finished run and never touches the engine
([ADR-0017](../../knowledge/decisions/ADR-0017-backtest-risk-layer.md)). Its functions take the
daily returns as an array, so they also work on returns that did not come from this engine.

```python
from backtest import drawdown_risk, drawdowns, shape, sharpe_range, var_es, worst_periods
from backtest import future_worst, tail_fit, tail_risk, tail_thresholds
from backtest import tail_diagnostics, tail_holdout, tail_stability

var_es(
    res.returns
)  # level | var | var_lo | var_hi | es | es_lo | es_hi | normal_var | normal_es | events | note
sharpe_range(res.returns, periods_per_year=260)  # {"sharpe": ..., "lo": ..., "hi": ...}
drawdowns(
    res.returns, res.daily["date"]
)  # peak | trough | recovery | depth | days_down | days_to_recover
drawdown_risk(res.returns)  # max_drawdown, under_water, percentile, planning_median, planning_p95
shape(res.returns, periods_per_year=260)  # statistic | value | note
worst_periods(res.returns, res.daily["date"])  # days | loss | start | end
tail_fit(res.returns)  # threshold, exceedances, events, xi, xi_lo, xi_hi, beta, hill, note
tail_thresholds(res.returns)  # exceedances | threshold | events | xi | beta | hill | note
tail_risk(res.returns)  # level | empirical_var | ... | gpd_var | gpd_es | var_xi_0.25 | note
future_worst(res.returns)  # worst_day, chance_of_new_worst, median, p95 and their ranges
tail_stability(res.returns)  # part | start | end | days | exceedances | per_year | xi | note
tail_holdout(res.returns)  # train_days, test_days, var, expected, breaches, chance_of_as_many
tail_diagnostics(res.returns)  # {"fit", "mean_excess", "survival", "quantiles"}: tables to plot
```

| name | what it gives | source |
|---|---|---|
| `var_es(returns, levels)` | the one-day loss not exceeded on `level` of days (`var`) and the mean loss on the worst `1 - level` share of days (`es`), as fractions of NAV, at 95%, 97.5% and 99% | empirical quantile and tail mean; Artzner et al. 1999, Acerbi and Tasche 2002 |
| `sharpe_range(returns)` | the annualised Sharpe ratio of one pre-chosen strategy | Lo 2002 for why it needs an interval |
| `drawdowns(returns, dates, top=5)` | the deepest falls from a high: when each began, bottomed and was regained | the usual definition, e.g. Magdon-Ismail and Atiya 2004, "Maximum Drawdown" |
| `drawdown_risk(returns, horizon=252)` | the worst drawdown, the share of days under water, where the worst drawdown sits among resampled histories, and the drawdown to plan for over a year if the edge were not there | bootstrap of the drawdown, Politis and Romano 1994 |
| `shape(returns)` | mean, volatility, Sharpe with and without the five best days, skew from quantiles and from moments, excess kurtosis, the largest day's share of the squared deviations from the mean, first-lag autocorrelation; a note on each figure a single day or stale prices make unreliable | Cont 2001; Hinkley 1975 (quantile skew); Embrechts, Kluppelberg and Mikosch 1997, 6.2.6 (max-to-sum ratio); Lo 2002 |
| `worst_periods(returns, dates, windows=(1, 5, 21))` | the worst compounded loss over any 1, 5 and 21 consecutive days, and when | standard practice |
| `tail_fit(returns, share=0.10)` | the shape `xi` and scale `beta` of a generalised Pareto distribution fitted to the losses beyond the 90th percentile, with the range of `xi` and the Hill estimate as a cross-check | peaks over threshold: Embrechts, Kluppelberg and Mikosch 1997, 6.4 and 6.5; McNeil and Frey 2000; Hill 1975 |
| `tail_thresholds(returns, counts)` | the same fit at several numbers of exceedances, under the same event rules | Coles 2001, 4.3 |
| `tail_risk(returns, levels)` | value at risk and expected shortfall at 97.5%, 99% and 99.9% from the tail fit, with ranges, beside the empirical and normal figures and the value at risk with the shape fixed at 0.25 and 0.33 | McNeil and Frey 2000, section 2 |
| `future_worst(returns, horizon=252)` | the worst day of the run, the chance that the next year holds a worse one, and the median and 95th percentile of the largest loss of the next year | records of an exchangeable sequence and the Poisson-GPD model: Embrechts, Kluppelberg and Mikosch 1997, chapter 6; Coles 2001, 4.3.3 |
| `tail_stability(returns, parts=2)` | per consecutive part of the run: the days beyond the threshold of the whole run, their rate per year, and the shape fitted to the part alone | Embrechts, Kluppelberg and Mikosch 1997, chapter 6 (check stationarity before fitting) |
| `tail_holdout(returns, level=0.99)` | the value at risk fitted on the first half and the number of days of the second half that lost more, against the number expected | Kupiec 1995 for the count |
| `tail_diagnostics(returns)` | four tables: the fit, the mean excess over each threshold, the share of days beyond each fitted loss with the fitted curve, and the fitted against the observed quantiles | the standard plots of Embrechts, Kluppelberg and Mikosch 1997, 6.2, and Coles 2001, 4.3 |
| `gpd_fit(excess)` | the maximum-likelihood fit itself, for any excesses, with `xi` kept between -0.5 and 2 | Hosking and Wallis 1987 for the starting point; Smith 1985 for the lower limit |
| `backtest.risk.stationary_bootstrap(n)` | the resampled histories behind every range | Politis and Romano 1994 |

How to read it:

- A range (`_lo`, `_hi`) is the 5th to 95th percentile of the figure over 2000 histories resampled
  in blocks of 21 days on average. It shows how far the estimate moves on histories like this
  one. It is not a bound: outside the tail fit it cannot contain a day worse than the worst one
  in the run, and it is too narrow when volatility clusters for longer than a block.
- `events` is the number of separate tail events behind a row (losing days in the worst share that
  are more than 5 days apart).
  Under 20 the row says "few tail events, read the range"; under 5 it says "not enough data" and
  gives no figure. A 99% VaR needs about eight years of daily data to be unflagged.
- `normal_var` and `normal_es` are what a normal distribution with the same mean and volatility
  gives. The gap to the empirical figure is the measure of the fat tail; they are never a risk
  figure.
- The worst drawdown of a run is one draw, and the figure most flattered by tuning.
  `percentile` says where it sits among resampled histories of the same length (low: the losing
  days fell in a lucky order). It is a rough guide, not a probability, and the resampled histories
  keep the run's own mean, so it says nothing about a mean flattered by tuning.
  `planning_median` and `planning_p95` are the worst drawdown over a year when the mean return is
  set to zero; they need a run of at least five years. Setting the mean to zero and the factor of
  five are this tool's defaults, not from a source. Depths are positive fractions here; `metrics`
  reports `max_drawdown` as a negative number.
- In `shape`, trust `quantile_skew` and `tail_ratio` before `skew` and `excess_kurtosis`: the
  moment figures are set by the largest day on a heavy tail. A note on `largest_day_share` (over
  0.1) says volatility and Sharpe rest on single days; a note on `autocorrelation` (beyond 0.1
  either way) points to stale prices or look-ahead before anything else. The thresholds are this
  tool's defaults. `shape` gives no ranges.
- `xi` says how fast losses grow beyond the data: about 0 is a tail that dies off like an
  exponential, 0.25 is like a Student t with 4 degrees of freedom, and from 0.5 the variance is
  infinite. Read it with its range, and against `tail_thresholds`: if `xi` drifts from row to
  row, the threshold decides the answer and no single figure should be quoted. The fit pools
  calm and turbulent stretches (volatility is not filtered out first). It is flagged under 20
  separate tail events, which a run of a few hundred days reaches only if its bad days are
  spread out. The search keeps `xi` between -0.5 and 2; when it ends at a limit there is no
  figure and the note says so. That happens when the losses stop at a ceiling (a stop-loss, a
  floor on the return) and sometimes when there are fewer than about 30 tail days, mostly for
  thin tails. There is no figure either when more than 5% of the fitted days equal the
  threshold (a stop level, rounded returns), because tied days pull `xi` up; under 5% they
  can still raise it by up to about 0.1. The range leaves
  out resampled histories that give no fit, and is not given when they are more than 2% of all.
  In practice a range needs about 1000 days, fewer for a heavy tail.
- `tail_risk` is where a loss beyond the worst day of the run can appear: `gpd_var` and `gpd_es`
  extend the fitted tail past the data. Read three columns together: the fitted figure with
  its range, the empirical one (missing when the run is too short to have seen the level), and
  `var_xi_0.25` and `var_xi_0.33`, which fix the shape at that of a Student t with 4 and 3
  degrees of freedom. When the fitted shape is thin, the two reference columns are the cautious
  reading. The ranges cover the truth less often than 90% at 99% and beyond. There is no fitted
  figure for an event rarer than once in ten times the length of the run.
- `future_worst` answers "how bad can the next year's worst day be". `chance_of_new_worst` needs
  no model: after 1000 days, the next 252 hold a new worst day with probability 252 / 1252.
  `median` and `p95` come from the tail fit and assume the next year is like the run: the
  same volatility and the same rate of bad days.
- Before trusting any tail figure, read `tail_stability` and `tail_holdout`. If one part of
  the run holds most of the exceedances, or `xi` differs between the parts, the run is not one
  regime and a fit that pools it describes neither. If the second half breached the value at
  risk of the first far more often than expected, the first half understated the risk. Both
  describe and neither tests: bad days cluster, so `chance_of_as_many` overstates the
  evidence.
- Plot the tables of `tail_diagnostics` before quoting a tail figure. `mean_excess` against
  `threshold`: a rising straight line is a heavy tail, a flat one an exponential tail, and the
  fit is sound from where the line becomes straight. `survival` on two log scales: the fitted
  curve should run through the points. `quantiles`: points off the diagonal at the top mean
  the fit misses the largest losses. A fit these contradict is wrong, whatever its range.
- `sharpe_range` ignores the search: for a strategy chosen among several, use `evaluate` below.
- `seed`, `paths` and `block` are arguments; record them with the result.

### Who and what made the losses

Three more functions read the `Result` itself (its P&L split, positions and daily exposure). They
estimate nothing, so they have no ranges.

```python
from backtest import drawdown_breakdown, exposure, worst_days

worst_days(res)  # date | day_return | instrument | price | cashflow | cost | pnl
drawdown_breakdown(res)  # rank | peak | trough | depth | instrument | price | cashflow | cost | pnl
exposure(res)  # mean_gross, max_gross, mean_net, ..., largest_short, top_instrument, top_share
```

| name | what it gives |
|---|---|
| `worst_days(res, top=10)` | the worst days, one row per instrument, with the day's loss split into price move, cashflow (dividends, carry) and cost (trading cost and the borrow fee of a short), as fractions of the previous NAV |
| `drawdown_breakdown(res, top=5)` | the same split over each of the deepest drawdowns, from the day after the peak to the trough, as fractions of the NAV at the peak |
| `exposure(res)` | gross and net exposure over NAV (mean and extremes), the share of days in the market, the largest long and the largest short weight with their instrument and day, and the share of the total P&L made by one instrument |

- The split adds up: `pnl` summed over a day is `day_return`, and over a drawdown it is minus
  `depth`.
- `largest_short` is the number to stress. An adverse move of `x` on a position loses `x` times
  its weight; a long cannot lose more than its weight, a short can. A squeeze that doubles the
  price loses the whole `largest_short`, and no statistic of a run that had no squeeze shows it.
- `top_share` near 1 says one name made the result; read the run without it before trusting
  the rest.

### By market regime

```python
from backtest import by_regime, calendar_years, date_windows, vol_regimes

dates = res.daily["date"].to_list()
by_regime(res.returns, calendar_years(dates), lag=0)  # one row per year
by_regime(res.returns, vol_regimes(benchmark_returns))  # calm | normal | turbulent
crises = {"covid": (dt.date(2020, 2, 20), dt.date(2020, 4, 30))}
by_regime(res.returns, date_windows(dates, crises), lag=0)
by_regime(res.returns, my_labels)  # any label per day the experiment can date
```

`by_regime` returns `regime | days | share | episodes | total_return | mean_return | vol | sharpe |
worst_day | worst_drawdown | note`, one row per label.

- The labels are yours. The tool has no market data of its own, so a regime of rates, of a
  benchmark or of a risk indicator is a list of labels the experiment builds. The three helpers
  cover calendar years, periods you name and three groups of trailing volatility (of any return
  series you pass, the run's own included).
- A label is what was known at that day's close. `by_regime` applies it to the next day's
  return (`lag=1`), so a label computed from a day's data never meets that day's return. Use
  `lag=0` only for labels fixed in advance (years) or periods named after the fact, and read the
  latter as "what the run did then", never as a signal.
- The table describes and does not test. Read `episodes` first: the days of a regime come in
  runs, and a regime seen in three runs is three observations however many days they hold. Under
  five the row is noted "few episodes".
- `worst_drawdown` is taken inside one episode; a fall that spans two episodes is not joined up.

### Under different assumptions

```python
from backtest import break_even_cost, compare

runs = {
    "base": run(strategy, market, costs=BpsCost(5)),
    "costs x2": run(strategy, market, costs=BpsCost(10)),
    "costs x3": run(strategy, market, costs=BpsCost(15)),
    "no costs": run(strategy, market),
    "fill next close": run(strategy, market, costs=BpsCost(5), delay=1),
}
compare(runs)  # variant | total_return | ann_return | ... | return_change | sharpe_change
break_even_cost(runs["base"])  # {"multiple": ..., "lo": ..., "hi": ..., "note": ...}
```

- An assumption is something the idea does not choose: the cost level, the borrow fee, the fill
  delay, dividends in or out of the market. The experiment re-runs once per assumption; `compare`
  puts the runs in one table against the first (or `base=`).
- `break_even_cost` is the P&L before costs over the costs paid (trading costs and borrow fees
  together), with the usual range: under 2, a doubling of every cost takes the whole result.
  It holds the positions fixed. For fixed sizes a re-run at the multiple ends flat; for a run
  sized from its NAV (`run_weights`) it is a first reading that can be tens of percent off in
  either direction, so re-run at the multiple to check it.
- These runs are stress tests of one idea, not candidates, and stay out of the haircut below on
  one condition: the assumption you report was fixed before the runs. If you pick the run to
  report by its result (the better of `delay=0` and `delay=1`, say), they are candidates and
  belong in `evaluate`, like any change of parameter, universe or signal.

## Evaluating a family of strategies

The evaluation layer comes from one source: Daniel and Paleologo, "Backtesting: Evaluating
Excess Returns" (FINC B8420 Quantitative Investing, lecture 6, Fall 2026), and goes no further
than that lecture ([ADR-0013](../../knowledge/decisions/ADR-0013-backtest-tool-from-daniel-paleologo.md)).
Its functions take numpy arrays and return numpy arrays; `family.py` feeds them from the engine:

| name | what it does |
|---|---|
| `walk_forward_weights(fit, market, train, test, gap, expanding)` | a weight table where `fit` sees the market at the last training close and its rule the market at each decision close; `None` holds |
| `scores(results, start)` | `date \| candidate...`: each `Result`'s daily NAV return on the dates all share |
| `evaluate(results, kappa, delta, B, seed, start, periods_per_year)` | `ras_lower_bounds` over `scores` (or a `scores` table), one row per candidate, best bound first, and R; raises if a score exceeds `kappa` |
| `save_scores(results, directory)` | each result's daily returns to `directory/<name>.parquet`; a rerun under the same name replaces it |
| `load_scores(*directories, start)` | the `scores` table of every saved candidate in those directories; a name in two of them raises |

A family tried over several runs or experiments: each run saves its candidates, e.g. to its own
`outputs/scores/`, and the evaluation loads them all, so the variants of last week count too:

```python
save_scores(results, HERE / "outputs" / "scores")
table, R = evaluate(load_scores(dir_monday, dir_wednesday), kappa=0.12, start=first_test_date)
```

`outputs/` is gitignored, so saved scores stay on the machine that ran them.

The engine books decision t at t+1, so `scores` already follows the timing convention below.

How to read it, on a real example: long BRL carry (short USDBRL when the CDI is above the EFFR),
alone or with a 50 to 250-day trend filter, plus one variant picking its filter walk-forward;
seven candidates, 2005-12 to 2026-11, net of 5 bp. Sharpe ratios run from 0.38 to 0.48 (4 to 5%
a year). `2R`, the cost of having searched, is 3.6% a year: the filters' Sharpe gain of about 0.1
is within it, and the walk-forward picker never settles on one filter. With a sub-Gaussian proxy
the best lower bound is about -8% a year: inconclusive, not a loss. Over 20 years of daily data a
candidate needs an annual Sharpe of about 0.8 to 1 to clear zero.

On daily NAV returns, use `R` and `subgaussian_lower_bounds`: the bounded bound of `evaluate`
needs `kappa` to cover the worst day (10% for USDBRL), far above the daily vol (1%), so its
estimation term alone exceeds 100% a year and the bound says nothing.

### The sequence

1. **Split** the T dates so every fit sees only the past: `walk_forward` (rolling or expanding,
   with a gap), or `purged_kfold` for development-sample model selection.
2. **Reconstruct** each candidate's positions with those fits, then score every date:
   `net_pnl`, `risk_scaled` (strategies) or `information_coefficient` (signals).
3. **Stack** every candidate tried, including the abandoned ones, into one T x N matrix `X` on a
   common calendar.
4. **Haircut** the family jointly: `ras_lower_bounds(X, kappa)`. Act only on a candidate whose
   lower bound is still positive.

```python
import numpy as np
import backtest as bt

columns = []
for fit_candidate in family:  # every variant, not only the survivors
    weights = np.zeros_like(returns)
    for train, test in bt.walk_forward(len(returns), train=500, test=21, gap=1):
        weights[test] = fit_candidate(train)(test)  # the caller's model
    columns.append(bt.risk_scaled(weights, returns, vol, costs))
X = np.column_stack(columns)[501:]  # drop the rows before the first test date (train + gap)
L, R = bt.ras_lower_bounds(X, kappa=kappa, delta=0.01, seed=0)  # kappa fixed in advance
```

### Timing convention

Row t of a decision array (`weights`, `vol`, `alpha`) uses information available at date t. Row t
of an outcome array (`returns`, `resid`) is realised over (t-1, t]. The functions in `pnl.py` pair
decision row t with outcome row t+1 themselves and return T-1 values, so a caller never shifts.

### API

| name | what it computes |
|---|---|
| `walk_forward(n, train, test, gap, expanding)` | (train, test) indices, training strictly before the test |
| `purged_kfold(n, k, purge, embargo)` | K contiguous folds; `purge` dates dropped before the test fold, `embargo` after |
| `net_pnl(weights, returns, costs)` | `w[t] . r[t+1] - costs[t]`; `costs` is the caller's execution + borrow + financing total |
| `risk_scaled(weights, returns, vol, costs)` | net PnL over the volatility predicted at t |
| `information_coefficient(alpha, resid)` | cosine of `alpha[t]` with `resid[t+1]`, per date |
| `rademacher(X, B, seed)` | how well the best column lines up with random signs |
| `ras_lower_bounds(X, kappa, delta, B, seed, mc_delta)` | `mean - 2R - 3 kappa sqrt(2 log(2/delta)/T)` per column, and R |
| `subgaussian_lower_bounds(X, sigma, delta)` | `mean - sigma sqrt(2 log(N/delta)/T)`, for unbounded scores with a justified proxy |
| `massart_bound(X)` | `max ||x_n|| sqrt(2 log N)/T`, a scale check on R |
| `block_means(X, s)` | block-averaged rows, to test sensitivity to serial dependence |
| `annualize(sr)`, `sharpe_se(sr, T)` | `sr sqrt(251)`; `sqrt((1 + sr^2/2)/T)` for one pre-chosen strategy |

### What the numbers assume

- The rows of `X` are treated as iid. Columns may be arbitrarily dependent; correlated candidates
  cost less than distinct ones, and exact copies cost nothing.
- `kappa` must bound every score on every date, chosen before looking. A daily IC is not bounded
  by its typical size; use `subgaussian_lower_bounds` there.
- The family is fixed and complete. Leaving out tried variants understates the search.
- A lower bound at or below zero is inconclusive. It does not say performance is zero or negative.
- No haircut repairs leakage: point-in-time data, universe and costs must already be credible.

### Not here

The cost model in [conventions.md](../../knowledge/context/conventions.md) (the lecture names the
cost terms but gives no model, so `costs` is an input), the calibrated `a0`, `b0` screens the
lecture reports without a guarantee, data access (`quant.data`) and plotting.

## Limits

Daily only; fills at the close plus a cost model, no order book or market impact; cash earns no
interest (the Sharpe is over cash for self-funded positions only); no margin or financing of
longs; borrow is a fee the caller gives, with no availability, recall or rate history; dividends
are cash on the ex-date, with no withholding tax; carry is simple interest on 360 days for every currency (BRL's CDI
compounds on 252); a cross is shown as its two legs; one book per run (no per-member books yet).

## Tests

`uv run pytest tools/backtest/tests -q`: about 130 tests on hand-computed fixtures, no network or
bucket. Each module has its own file; `test_weights.py` checks that a weight table and the
equivalent hand-written `Strategy` give identical results; `test_backtest.py` pins the lecture's
worked numbers; `test_risk.py` checks VaR, ES and the bootstrap on series built by hand; `test_family.py` checks that walk-forward fits cannot see the future and that
`evaluate` equals `ras_lower_bounds` on the same matrix; `test_holding.py` covers borrow and
dividends.
