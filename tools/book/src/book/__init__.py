"""book: the fund's real books from an append-only journal (ADR-0016).

A tool: an isolated package that takes its inputs as arguments and knows nothing about the
repository around it. Contract: tools/README.md.

    from book import journal, reconcile, replay

    j = journal([
        {"id": "1", "date": d1, "book": "pool", "kind": "capital", "member": "lucas",
         "amount": 1000, "currency": "USD"},
        {"id": "2", "date": d1, "book": "pool", "kind": "fill", "instrument": "SPY",
         "quantity": 2, "price": 450, "currency": "USD", "fee": 1},
    ])
    b = replay(j, market)        # market: backtest.Market of marks and FX spots
    b.daily                      # fund NAV, P&L (realised, unrealised, fees, income), units
    b.books, b.positions, b.cash, b.realised, b.members
    reconcile(b, statement, day) # empty when we agree with the broker
"""

from __future__ import annotations

from book.journal import SCHEMA, active, journal
from book.reconcile import reconcile
from book.replay import Books, replay

__version__ = "0.1.0"
__all__ = ["SCHEMA", "Books", "active", "journal", "reconcile", "replay"]
