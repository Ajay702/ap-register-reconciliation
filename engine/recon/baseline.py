"""The naive baseline: exact key = supplier VAT + invoice number + gross total.

This is what a spreadsheet VLOOKUP or a simple ERP import does. VAT IDs are compared
without the country prefix and numbers after trimming and upper-casing (a fair, slightly
generous version). Every register document is paired with an identical-key ledger row;
a register chain clears when all its documents paired. Leftovers are escalated as
MISSING_IN_LEDGER (register side) or NOT_IN_REGISTER (ledger side). There are no
other reason codes: the baseline cannot see POs, receipts, chains or duplicates.
"""
from __future__ import annotations

from . import vatid
from .chains import Chain
from .model import Decision, Invoice, LedgerEntry


def key_inv(i: Invoice):
    return vatid.normalize(i.seller.vat_id), i.number.strip().upper(), i.total_gross


def key_led(e: LedgerEntry):
    return vatid.normalize(e.supplier_vat), e.number.strip().upper(), e.gross


def run(chains: list[Chain], ledger: list[LedgerEntry]) -> tuple[list[Decision], dict[str, str]]:
    pool: dict[tuple, list[LedgerEntry]] = {}
    for e in ledger:
        pool.setdefault(key_led(e), []).append(e)
    matched_entry: dict[str, str] = {}
    decisions = []
    for c in sorted(chains, key=lambda c: (c.root.received, c.root.register_id)):
        ok = True
        for d in c.docs:
            hits = pool.get(key_inv(d))
            if hits:
                e = hits.pop(0)
                matched_entry[e.entry_id] = d.register_id
            else:
                ok = False
        decisions.append(Decision(unit=c.unit, action="clear" if ok else "escalate",
                                  reason=None if ok else "MISSING_IN_LEDGER", score=1.0 if ok else 0.0,
                                  country=c.root.country, docs=[d.register_id for d in c.docs]))
    for e in ledger:
        if e.entry_id not in matched_entry:
            decisions.append(Decision(unit=f"gl:{e.entry_id}", action="escalate", reason="NOT_IN_REGISTER",
                                      score=0.0, country=e.company[:2], ledger=[e.entry_id]))
    return decisions, matched_entry
