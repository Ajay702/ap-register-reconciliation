"""Correction-chain resolution: give every register document its *effective* state.

Each country links corrections differently:
  RO (UBL CreditNote)  -> BillingReference holds the corrected invoice NUMBER
  PL (KSeF KOR)        -> DaneFaKorygowanej holds the corrected KSeF NUMBER (+ invoice number)
  GR (myDATA 5.1)      -> correlatedInvoices holds the corrected MARK
A chain is a root invoice plus every correction that resolves to it. Its effective lines
are the per-item sums; a chain whose effective gross is zero was cancelled.

A reissue after a correction-to-zero is NOT linked in any of the three formats. It is
inferred: same supplier, issued around the cancellation, same items, chosen by a min-cost
assignment when one supplier cancels several invoices in a month.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal

from . import vatid
from .assign import assign
from .identity import fold
from .model import Invoice

ZERO = Decimal(0)


def norm_number(num: str) -> str:
    """'FV/2026/11/0123', 'fv 2026-11-123' -> 'FV202611123' (separators and leading zeros dropped)."""
    s = unicodedata.normalize("NFKD", num or "").upper()
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    runs = re.findall(r"[^\W\d_]+|\d+", s)
    return "".join(r.lstrip("0") or "0" if r.isdigit() else r for r in runs)


def item_key(code: str | None, desc: str) -> str:
    return f"c:{code}" if code else "d:" + " ".join(re.findall(r"[a-z0-9]+", fold(desc)))


@dataclass
class EffLine:
    key: str
    code: str | None
    description: str
    qty: Decimal
    net: Decimal
    rate: Decimal
    unit_price: Decimal  # price on the root invoice line

    @property
    def price(self) -> Decimal:
        return (self.net / self.qty) if self.qty else self.unit_price


@dataclass
class Chain:
    root: Invoice
    corrections: list[Invoice] = field(default_factory=list)
    reissue: Invoice | None = None
    reissue_evidence: str = ""
    orphan: bool = False  # a correction whose target is not in the register

    @property
    def docs(self) -> list[Invoice]:
        return [self.root] + self.corrections

    @property
    def unit(self) -> str:
        return f"reg:{self.root.register_id}"

    @property
    def gross(self) -> Decimal:
        return sum((d.total_gross for d in self.docs), ZERO)

    @property
    def zeroed(self) -> bool:
        return bool(self.corrections) and self.gross == 0

    def effective_lines(self) -> list[EffLine]:
        out: dict[str, EffLine] = {}
        for d in self.docs:
            for ln in d.lines:
                k = item_key(ln.item_code, ln.description)
                e = out.get(k)
                if e is None:
                    out[k] = EffLine(k, ln.item_code, ln.description, ln.qty, ln.net, ln.vat_rate, ln.unit_price)
                else:
                    e.qty += ln.qty
                    e.net += ln.net
        return [e for e in out.values() if e.qty != 0 or e.net != 0]

    def fingerprint(self) -> tuple:
        return tuple(sorted((e.key, str(e.qty), str(e.net)) for e in self.effective_lines()))


def seller_key(inv: Invoice) -> str:
    return vatid.normalize(inv.seller.vat_id)


def resolve(invoices: list[Invoice]) -> list[Chain]:
    by_id = {i.register_id: i for i in invoices}
    by_num = {(seller_key(i), norm_number(i.number)): i for i in invoices if not i.is_correction}
    root_of: dict[str, Invoice] = {}
    chains: dict[str, Chain] = {}
    for inv in sorted(invoices, key=lambda i: (i.is_correction, i.received, i.register_id)):
        if not inv.is_correction:
            chains[inv.register_id] = Chain(inv)
            root_of[inv.register_id] = inv
    for inv in sorted((i for i in invoices if i.is_correction), key=lambda i: (i.received, i.register_id)):
        target = by_id.get(inv.corrects_id or "") or by_num.get((seller_key(inv), norm_number(inv.corrects_number or "")))
        if target is not None and target.register_id in root_of:
            root = root_of[target.register_id]
            chains[root.register_id].corrections.append(inv)
            root_of[inv.register_id] = root
        else:
            chains[inv.register_id] = Chain(inv, orphan=True)
            root_of[inv.register_id] = inv
    out = list(chains.values())
    _infer_reissues(out)
    return out


def _infer_reissues(chains: list[Chain]):
    zeroed = [c for c in chains if c.zeroed]
    by_seller: dict[str, list[Chain]] = {}
    for c in chains:
        if not c.corrections and not c.orphan:
            by_seller.setdefault(seller_key(c.root), []).append(c)
    groups: dict[str, list[Chain]] = {}
    for z in zeroed:
        groups.setdefault(seller_key(z.root), []).append(z)
    for seller, zs in groups.items():
        cands = by_seller.get(seller, [])

        def cost(z: Chain, c: Chain):
            cancel = max(d.issue_date for d in z.corrections)
            gap = (c.root.issue_date - cancel).days
            if gap < -3 or gap > 10:
                return None
            a = {item_key(l.item_code, l.description) for l in z.root.lines}
            b = {item_key(l.item_code, l.description) for l in c.root.lines}
            overlap = len(a & b) / len(a | b)
            if overlap < 0.5:
                return None
            same_po = 0.0 if (z.root.po_ref and z.root.po_ref == c.root.po_ref) else 0.1
            return (1 - overlap) + 0.02 * abs(gap) + same_po

        for z, c, x in assign(zs, cands, cost, 0.5, 0.5):
            z.reissue = c.root
            z.reissue_evidence = (f"{c.root.number} issued {c.root.issue_date} by the same supplier, "
                                  f"same items, {(c.root.issue_date - max(d.issue_date for d in z.corrections)).days} "
                                  f"days after the cancellation (link cost {x:.2f})")
