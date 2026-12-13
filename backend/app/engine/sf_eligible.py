"""The one population of SimpleFIN rows the read-side views count.

By-category, top-purchases, YoY-by-category, subscriptions and upcoming
bills read through here, not every SimpleFIN row. Two things would make
that wrong:

  - An archived account is excluded everywhere else (cashclass zeroes
    it), so counting its charges here would make these views disagree with
    real-spending.
  - A re-linked institution exposes one real account under two ids
    (`find_duplicate_accounts`). Every overlapping charge then shows up
    twice: twice in top purchases, double in category totals, and as a
    same-day pair that breaks subscription cadence.

Filtering `archived == False` alone is not the fix: after a re-link the
copy that keeps syncing can be the archived one, and dropping it loses
every new transaction. So this uses exactly the ledger's notion of a
re-linked account (`cashclass.merged_duplicate_groups`, via
`simplefin_sync.load_merged_duplicate_groups`) and its rule for which
copy's row counts (`cashclass.duplicate_copy_rows`): the kept copy
(freshest) counts in full whatever its archived flag, another copy's row
is dropped only when a counted copy already has that (date, amount,
description) charge, and a transfer-paired leg is always the one that
counts. Rows unique to a non-kept copy are kept. Archived accounts outside
any merged group with a live member are excluded, as in the ledger.
"""
from __future__ import annotations


def dedupe_simplefin_rows(rows, accounts, groups) -> list:
    """Filter `rows` down to the eligible population.

    `groups` are merged duplicate groups (`merged_duplicate_groups`; any
    dict with `suggested_keep` / `suggested_archive` works). Matching is by
    count, not by set: if the kept copy has a charge once and another copy
    has it twice (two identical coffees), one extra is kept. Pass rows
    before dropping paired transfers — pairing marks only one copy of a
    duplicated row, and the dedupe must see both to drop the other.
    """
    from .cashclass import duplicate_copy_rows

    archived = {a.id for a in accounts if getattr(a, "archived", False)}
    # A group whose every copy is archived stays excluded — archiving a
    # closed account must keep working.
    live_groups = [
        g for g in groups
        if not all(m in archived for m in (g["suggested_keep"], *g["suggested_archive"]))
    ]
    merged = {aid for g in live_groups
              for aid in (g["suggested_keep"], *g["suggested_archive"])}
    dup = duplicate_copy_rows(live_groups, rows)
    out = [r for r in rows
           if r.id not in dup
           and (r.account_id in merged or r.account_id not in archived)]
    out.sort(key=lambda r: (r.posted, r.id or 0))
    return out


def eligible_simplefin_rows(session, *where) -> list:
    """`SimpleFINTransactionRow`s matching `where`, minus archived accounts
    and duplicate copies (see module docstring).

    Only pass clauses that hold for both copies of a duplicated row (date
    window with UTC-midnight bounds, sign). Filter `transfer_pair_id`
    afterwards.
    """
    from sqlmodel import select

    from ..db.models import SimpleFINAccountRow, SimpleFINTransactionRow
    from .simplefin_sync import load_merged_duplicate_groups

    accounts = session.exec(select(SimpleFINAccountRow)).all()
    # Grouping reads the whole history (overlap + freshness), not just the
    # window — but only for accounts sharing a duplicate key.
    groups = load_merged_duplicate_groups(session, accounts)
    rows = session.exec(select(SimpleFINTransactionRow).where(*where)).all()
    return dedupe_simplefin_rows(rows, accounts, groups)
