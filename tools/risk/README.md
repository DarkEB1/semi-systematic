# risk

The fund's [risk framework](../../knowledge/context/risk-framework.md) as functions: every formula
in that document, and nothing else. Design: [ADR-0019](../../knowledge/decisions/ADR-0019-risk-tool.md).
No dependencies beyond the standard library.

A tool is an isolated package (contract in [tools/README.md](../README.md)): it imports only what
its own `pyproject.toml` declares, takes every setting as an argument, and its tests run without
the repository, the bucket or `.env`.

## Use

```python
from risk import break_even, confidence, cushion, edge, ev, kelly, momentum, size, trend

p_star = break_even(gain=3, loss=4)  # 0.571: what the price needs
ev(0.70, gain=3, loss=4)  # 0.9, in the unit of gain and loss
edge(0.70, p_star, pi=0.62)  # (edge, premium, view)
s_star = kelly(0.70, p_star)  # 0.30 of the book lost if wrong, at full Kelly

m = momentum(trend(values, horizon=126), confidence(move, 0.9, elapsed=20, horizon=126, sigma=0.3))
c = cushion(drawdown=0.06, limit=0.20)  # 0.75
size(s_star, gamma=4, m=m, c=c, beta=0.0)  # share of the book to lose if wrong
```

A trade gains `gain` if right and loses `loss` if wrong, both positive and after costs. A size is
always the share of the book lost if wrong, never notional: notional is the size divided by the
loss as a share of notional.

## The functions

| pillar | function | formula |
|---|---|---|
| 1 | `break_even(gain, loss)` | `p* = L / (G + L)` |
| 1 | `ev(p, gain, loss)` | `p·G − (1 − p)·L` |
| 1 | `edge(p, p_star, pi)` | `(p − p*, π − p*, p − π)` |
| 1 | `per_unit_risk(p, p_star)` | `p / p* − 1` |
| 2 | `kelly(p, p_star)` | `(p − p*) / (1 − p*)`, zero without an edge |
| 2 | `growth(s, p, gain, loss)` | `p·ln(1 + s·G/L) + (1 − p)·ln(1 − s)` |
| 2 | `beta(p_star, book_if_right, book_if_wrong)` | `p* × (B_right − B_wrong)` |
| 2 | `size(s_star, gamma, m, c, beta)` | `m · c · s* / γ − β`, floored at zero |
| 3 | `trend(values, horizon)` | 1 less a quarter per trend against (quarter, half, whole of the horizon) |
| 3 | `confidence(move, ev, elapsed, horizon, sigma)` | `2w` from `ln LR = d·(z − d/2)`, rounded down to a quarter |
| 3 | `momentum(trend_step, confidence_step)` | the lower of the two, never below a quarter |
| 3 | `cushion(drawdown, limit)` | 1 less a quarter per quarter of `D` used |
| 3 | `loss_step(lost, loss)` | 0 to 4: quarters of `L` lost |
| 3 | `brier(probabilities, outcomes)` | average of `(p − o)²` |
| 3 | `surprise(pnl, ev, variance)` | `(Σ P&L − Σ EV) / √(Σ variance)` |

## Limits

Two outcomes only. The values of `γ`, `D` and the thresholds are arguments, because the fund has
not set them. VaR, expected shortfall and drawdowns of a return series are in
[backtest](../backtest/README.md) (`var_es`), not here. Nothing reads prices or positions: the
caller supplies the numbers, so live monitoring is a later step.

## Tests

`uv run pytest tools/risk/tests -q`: one trade worked by hand through every formula, Kelly checked
as the maximiser of growth, the copy-of-a-trade case for beta, each ladder at its steps, and the
inputs that must raise.
