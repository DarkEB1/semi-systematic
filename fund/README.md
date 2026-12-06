# fund

`journal.csv` is the fund's hand journal (ADR-0016): the events Interactive Brokers cannot know.
Everything IB knows (fills, dividends, interest, fees, marks, FX rates, positions, cash, NAV) comes
from the nightly IB statement (`raw/ibkr/statement_daily`) and is never typed here.

| kind | when | example |
|---|---|---|
| `capital` | a member's money arrives in or leaves the IB account | `7,2026-12-01,pool,capital,,,,USD,5000,,lucas,,,first subscription` |
| `transfer` | cash is given to, or taken back from, a pod's book | `8,2026-12-01,pool,transfer,,,,USD,3000,,,lucas,,` |
| `reverse` | a row here was wrong; append the right one after it | `9,2026-12-02,pool,reverse,,,,,,,,,8,typo` |
| `cash` | a cost IB does not show (rare) | `10,2026-12-05,pool,cash,,,,USD,-12,,,,,bank wire fee` |

Add a row from the Book page of the hub (`just dashboard`): fill in the form, **Check** replays the
journal with it (a malformed row, or a redemption of more units than a member holds, is refused),
then **Open the pull request** appends it on a branch from `main` and opens a PR; another member
approves it once it matches the IB account. `GH_TOKEN` must be set in `.env`. Editing the file by
hand in a PR works too.

Rules: one row per event, append only (a mistake is reversed, never edited), ids unique, dates ISO,
columns are `book.SCHEMA`. A pod's book is its name; put the same name in the IB order reference
of every order the pod places, or the fill lands in `unassigned`. Check with the Book page of
the hub (`just dashboard`): a deposit missing here shows as a cash difference with IB.
