"""Register <-> ledger matching as a min-cost assignment.

1. Resolve each ledger row's supplier against the vendor master (VAT ID, else fuzzy name).
2. Candidate generation (blocking): same company group, same sign, gross within the
   amount tolerance, looked up through 1-unit amount buckets; supplier must agree when
   the ledger supplier was resolved.
3. Split the candidate graph into connected components and solve each with the
   Hungarian algorithm, where every document and ledger row may also stay unmatched.
Each accepted pair keeps its cost breakdown, which becomes evidence and a confidence.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from . import vatid
from .assign import assign, components
from .chains import norm_number
from .identity import Resolver
from .model import Company, Invoice, LedgerEntry

AMOUNT_TOL = Decimal("0.05")
UNMATCHED = 0.55  # per side; a pair must cost < 1.10 to beat leaving both open


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def number_similarity(a: str, b: str) -> float:
    na, nb = norm_number(a), norm_number(b)
    if na == nb:
        return 1.0
    return max(0.0, 1 - levenshtein(na, nb) / max(len(na), len(nb), 1))


@dataclass
class Pair:
    inv: Invoice
    entry: LedgerEntry
    cost: float
    amount_gap: Decimal
    number_sim: float
    date_gap: int
    id_conf: float
    id_why: str

    @property
    def quality(self) -> float:
        """1.0 for a perfect pair; lowered by weak identity, number or date agreement."""
        num = 1.0 if self.number_sim == 1.0 else 0.55 + 0.4 * self.number_sim
        date = 1.0 if self.date_gap <= 8 else max(0.75, 1 - (self.date_gap - 8) / 40)
        return round(self.id_conf * num * date, 4)


@dataclass
class LedgerMatch:
    by_doc: dict[str, Pair]  # register id -> pair
    by_entry: dict[str, Pair]  # ledger entry id -> pair
    resolved: dict[str, tuple[str | None, float, str]]


def match(invoices: list[Invoice], ledger: list[LedgerEntry], resolver: Resolver,
          companies: list[Company]) -> LedgerMatch:
    group_of = {c.code: c.group for c in companies}
    company_vat = {c.code: vatid.normalize(c.vat) for c in companies}
    resolved = {e.entry_id: resolver.resolve(e.supplier_name, e.supplier_vat, group_of[e.company]) for e in ledger}

    buckets: dict[tuple, list[LedgerEntry]] = {}
    for e in ledger:
        buckets.setdefault((group_of[e.company], e.gross < 0, int(abs(e.gross))), []).append(e)

    cost_cache: dict[tuple[str, str], Pair] = {}
    edges = []
    for inv in invoices:
        sk = vatid.normalize(inv.seller.vat_id)
        b = int(abs(inv.total_gross))
        for bb in (b - 1, b, b + 1):
            for e in buckets.get((inv.country, inv.total_gross < 0, bb), []):
                gap = abs(e.gross - inv.total_gross)
                if gap > AMOUNT_TOL:
                    continue
                key, conf, why = resolved[e.entry_id]
                if key is not None and key != sk:
                    continue
                if key is None:
                    conf, why = 0.0, why + "; matched on amount and number only"
                ns = number_similarity(inv.number, e.number)
                dg = abs((e.doc_date - inv.issue_date).days)
                cost = (float(gap / AMOUNT_TOL) * 0.15 + (1 - ns) * 0.5 + min(dg, 30) / 30 * 0.25
                        + (1 - conf) * 0.4)
                if vatid.normalize(inv.buyer.vat_id) != company_vat[e.company]:
                    cost += 0.05
                if e.number.strip().upper() == inv.number.strip().upper():
                    cost -= 0.02  # exact typed number: prefer it over a re-typed double booking
                cost_cache[(inv.register_id, e.entry_id)] = Pair(inv, e, cost, gap, ns, dg, conf, why)
                edges.append((inv.register_id, e.entry_id))

    by_doc, by_entry = {}, {}
    for rows, cols in components(edges):
        for r, c, _ in assign(rows, cols, lambda r, c: (cost_cache[(r, c)].cost if (r, c) in cost_cache else None),
                              UNMATCHED, UNMATCHED):
            p = cost_cache[(r, c)]
            by_doc[r], by_entry[c] = p, p
    return LedgerMatch(by_doc, by_entry, resolved)
