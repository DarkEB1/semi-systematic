---
id: risk-framework
type: context
title: "Risk framework: three pillars"
date: 2026-11-29
authors: [DarkEB1]
owner: DarkEB1
status: active
tags: [risk, portfolio]
related: [ADR-0018-risk-framework, strategy, 2026-11-15-fund-setup-trade-ideas-and-structure, 2026-11-22-weekly-updates-and-goals]
---

# Risk framework: three pillars

We trade on three pillars: only take trades that are +EV, size them to grow the fund without
risking ruin, and fix in advance the points that force us to ask whether we are wrong.

The fund is one pool of capital. Half is split equally between the members, each running their own
book. The other half is the shared pool, which backs trades the members agree on.

PDF copies: [text only](../../assets/risk-framework/risk-framework.pdf),
[with diagrams](../../assets/risk-framework/risk-framework-diagrams.pdf). Adopted by
[ADR-0018](../decisions/ADR-0018-risk-framework.md).

<!-- figure: structure -->

## Pillar 1: Only bet when the price is wrong in our favour

Every price is a bet the market has already made. We don't trade because we think something will
happen. We trade because we think it is more likely than the price says, and the gap is worth the
risk.

**A trade pays us if we're right and costs us if we're wrong.**
Call the gain `G` and the loss `L`, both after all costs. Expected value weighs each by how likely
it is:

`EV = p·G − (1 − p)·L`

We only take trades where this is positive.

**The price already holds a probability.**
The odds on offer tell us how often the trade must work just to break even:

`p* = L / (G + L)`

This is a fact about the price, not an opinion.

**Our edge is the gap between our belief and the price's.**

`EV = (p − p*) × (G + L)`

So +EV means one thing: `p > p*`. We start from the price's probability and argue our way off it.

**The gap has two parts: premium and view.**
The price's probability is not what the market truly believes. People pay to shed risks that hurt
them at bad times, so prices are tilted to reward whoever holds those risks. Three probabilities
are in play:

- `p*`, what the price needs.
- `π`, what the market really expects, seen in how often trades of this kind work.
- `p`, what we believe.

`p − p* = (π − p*) + (p − π)`

<!-- figure: ladder -->

The first term is **premium**: paid for bearing the risk, even if nobody is wrong. The second is
**view**: how far we think the market's belief is off.

Premium is in the price whether we have a view or not, and it has a sign. When our view puts us on
the risk-bearing side, we collect both. When it puts us on the other side, premium is a cost our
view must clear first.

**What matters is how much we're paid for each unit of risk.**
A unit of risk is what we lose when wrong, `L`.

`EV / L = p / p* − 1`

A trade stacks up only if this beats holding the same risk passively, which earns `π / p* − 1`.

**All of this holds only if the edge is real.**
`G`, `L` and `p*` are facts. `p` is a claim. Every number above is exactly as good as that claim,
and the formulas cannot tell a real edge from an imagined one. If `p` is too high, a losing trade
looks like a winning one, and the more confident we are, the more we lose.

The framework does not create edge; it makes our claim explicit and holds us to it. That is why
the other two pillars exist: we size as though we might be wrong, and we keep checking whether we
are.

## Pillar 2: Bet in proportion to the edge, and never enough to end us

A +EV trade can still ruin us if it is too big. Size is what turns edge into wealth, and it is the
only thing that can take us out of the game.

**Wealth compounds, so we maximise growth, not expected profit.**
Losses hurt more than equal gains help: lose half and we must double to get back. Let `s` be the
share of the book we lose if wrong. The long-run growth of the book from a trade is

`g(s) = p·ln(1 + s·G/L) + (1 − p)·ln(1 − s)`

**The size that maximises growth is the edge again.**

`s* = (p − p*) / (1 − p*)`

This is the Kelly criterion, on the same two numbers as pillar 1. No edge means no size; a wider
gap means a bigger bet. Size is always what we lose if wrong, never notional.

**We divide by our risk aversion, because `p` is a claim.**
Kelly assumes our probability is right. If it is too high, full Kelly overbets, and overbetting is
punished far harder than underbetting. So we hold `s* / γ`, where `γ` is the fund's risk aversion:
1 is full Kelly, 2 is half. For a small edge, half Kelly keeps about three quarters of the growth
with half the swings, and about twice Kelly grows nothing; a large edge is punished sooner.

<!-- figure: growth -->

`γ` is one number for every book and the pool. It covers both our dislike of swings and our doubt
about `p`. It is the only adjustment for our own error: every risk in the trade itself is already
inside `G`, `L` and `p`.

**We subtract what the book already holds.**
The growth we maximise is the book's, not the trade's. Carrying the existing positions through the
same calculation leaves one extra term:

`β = Cov(trade, book) / Var(trade)`

`β` is how much of this bet the book already carries. With two outcomes it is one question, how
much better the rest of the book does when this trade is right than when it is wrong:

`β = p* × (B_right − B_wrong)`

- A trade that fails when the book fails has `β > 0` and is sized down. Two trades on one thesis
  share one Kelly size.
- An unrelated trade has `β = 0`.
- A trade that pays when the book hurts has `β < 0` and is sized up, because it removes risk.

Subtracting `β` in full is exact only while each trade is small against the book.

**The size we hold.**

`s = m · c · s* / γ − β`

The edge sets the most we would hold. `γ` scales it to our appetite. `m` and `c` scale it to the
evidence, and are defined in pillar 3. The size is never below zero, and it is zero whenever there
is no edge or the cushion is spent, whatever `β` is.

<!-- figure: sizing -->

## Pillar 2: The shared pool

**The pool is the fund's own book, for trades we all believe in.**
A member takes a trade in their own book first, then may propose it to the pool. The pool sizes it
by the same rule on its own capital, with two differences: it uses `p̄`, the average probability of
the other members, and `β` is measured against what the pool already holds.

The trade is approved only if every other member puts their own probability above break-even,
`p > p*`. When the pool is short of capital, the trade with the lowest `p̄ / p* − 1` gives way
first. Pool profit and loss is shared equally among all members.

## Pillar 3: Let the market tell us when we are wrong

Being wrong is normal; staying wrong is what costs us. A number built on `p` can never tell us `p`
is wrong. So we watch what doesn't depend on it, and when that disagrees with our edge, it wins.

**The trap we are guarding against.**
When a price moves against us, `L` shrinks and `G` grows, so `p*` falls and the edge looks bigger.
Left alone, the framework would have us add to every loser. So the size is set on the ticket, and
it rises only when the evidence turns in our favour.

<!-- figure: trap -->

**Nothing changes until a threshold is crossed; then the response is fixed.**
Each threshold is a line set in advance. Crossing one triggers its response, and forces a written
answer on the ticket to one question: *would we enter this trade today, at this price and this
size?* The answer is close, cut, or a new ticket with fresh `p`, `G` and `L`.

## Pillar 3: The three ladders

Each ladder moves in steps of a quarter.

| Step | Momentum `m` (trade size) | Loss against `L` (trade review) | Drawdown against `D` (book size) |
|---|---|---|---|
| 0 | `m = 1` | Below a quarter of `L`: nothing | Below a quarter of `D`: `c = 1` |
| 1 | `m = ¾` | A quarter: logged | A quarter: `c = ¾` |
| 2 | `m = ½` | Half: member reviews | Half: `c = ½` |
| 3 | `m = ¼` | Three quarters: member and one other review | Three quarters: `c = ¼` |
| 4 | | `L` reached: trade closes | `D` reached: `c = 0`, no new trades |

<!-- figure: ladders -->

**Momentum is the trade's switch.** The price is evidence, read two ways.

- **Trend:** the position's value against its average over a quarter, a half and the whole of the
  horizon `T`. Each trend against us takes a quarter off.
- **Confidence:** how the move since entry compares with what our view predicted. Let `σ` be the
  position's volatility and `t` the time since entry. `z` is the move since entry divided by
  `σ·√t`, and `d` is the move our view implied by now, `EV·t/T`, divided by the same. Then
  `ln LR = d·(z − d/2)`, `w = LR / (1 + LR)`, and confidence is `2w`, capped at 1 and rounded down
  to a quarter.

`m` is the lower of the two, and never below ¼. A trade against the trend starts small and grows
as the trends turn and the trade delivers. We add as the market starts to agree, never as it
disagrees. Confidence falls whenever the trade has done less than half of what our view predicted,
so a trade that goes nowhere loses size with time.

**Loss is the trade's alarm.** It forces reviews and never cuts size itself. Cuts come only from
momentum and the cushion, so the loss at the exit is at most the size we set.

**Cushion is the book's switch.** Losses are evidence: each book, and the pool, has a maximum
drawdown `D` and holds risk in proportion to the budget left.

Sizes step back up the same ladders when the trend, the trade or the book recovers. The three
trends count equally for now; with data we expect to weight the short trend less and the long
trend more.

## Pillar 3: Other thresholds and scores

| Level | Threshold | Crossed when | Response |
|---|---|---|---|
| Trade | Edge gone | `p ≤ p*` at today's price | Size goes to zero |
| Trade | Time | Half of `T` passed with the trade losing, and again at `T` | Review |
| Trade | Thesis | A named fact on the ticket fails | Review |
| Trade | Can't get out | Days to exit exceed the limit | Review |
| Book | Hidden overlap | A scenario loses more than the tickets add up to | Review of the book |
| Member | Edge not shown | Score `B` no better than the price's, or `Z` below its threshold | Review of the book |

A member reviews their own book. A pool trade is reviewed by every member who approved it, each
restating their `p`.

**Our probabilities are scored against the price's.**
For each closed trade, `o` is 1 if right and 0 if wrong:

`B = average of (p − o)²`

computed for our `p` and for the price's `p*`. If ours is not lower, we have shown no edge, however
the P&L looks.

**Results are compared with what we said to expect.**

`Z = (Σ P&L − Σ EV) / √(Σ variance)`

where each trade's variance is `p·(1 − p)·(G + L)²` at the size held. A `Z` well below zero means
losses are bigger than luck allows.

**The book is checked against what the tickets declared.**

- **VaR and expected shortfall:** what a bad day costs, and how bad it is when it's bad.
- **Scenarios:** what named shocks cost.
- **Risk contribution:** which trade drives the tail.
- **Liquidity and exit slippage:** whether we can really get out at `L`, since every formula
  assumes we lose `L` and no more.

## Still to be set

`γ`; `D` for each book and the pool; the weights of the three trends; the liquidity limit; the
thresholds on `B` and `Z`; the confidence level and limits for VaR and expected shortfall; the
scenarios.

## The ticket

What a member writes down before entry. Everything else in this document is computed from it.

| Input | Meaning |
|---|---|
| `G`, `L` | Gain at the target and loss at the exit, after all costs |
| `T` | Horizon |
| `p` | Our probability of reaching the target before the exit |
| `π` | How often trades of this kind work, where known |
| `σ` | The position's volatility, measured from prices |
| `B_right − B_wrong` | How much better the rest of the book does when this trade is right |
| Thesis | The named facts the view rests on |
