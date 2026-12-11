"""Invoice <-> PO <-> goods receipt (three-way) matching.

The unit of matching is a *delivery*: one goods receipt (and any later returns booked
against it). Each effective invoice is assigned to at most one delivery by min-cost
assignment over (supplier, item, quantity, price, date). An explicit PO reference on
the invoice restricts candidates to that PO; without one (always the case for myDATA,
and common elsewhere) the PO is inferred and the confidence reflects how clear the
choice was. Split deliveries fall out naturally (two receipts, two invoices); a
resubmitted duplicate is left without a delivery because its twin already took it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from . import vatid
from .assign import assign
from .chains import Chain, EffLine
from .identity import name_similarity
from .model import POLine, ReceiptRow

PRICE_TOL = Decimal("0.02")  # 2% above PO price
# Leaving an invoice or a receipt unmatched costs 0.30 / 0.20, so a pair is only accepted
# below 0.50. Higher, and a stray receipt with nothing to explain it would 'pull' a
# poorly fitting invoice away from its real receipt.
UNMATCHED_INVOICE = 0.30
UNMATCHED_RECEIPT = 0.20


@dataclass
class Delivery:
    receipt_id: str
    po: str
    company: str
    supplier: str
    rdate: date
    qty: dict[int, Decimal] = field(default_factory=dict)  # PO line -> net received
    returns: dict[int, Decimal] = field(default_factory=dict)


@dataclass
class LineCheck:
    eff: EffLine
    po_line: POLine | None
    received: Decimal | None


@dataclass
class ThreeWay:
    chain: Chain
    delivery: Delivery | None
    cost: float
    explicit: bool
    confidence: float
    checks: list[LineCheck]
    runner_up: float | None = None


def build_deliveries(receipts: list[ReceiptRow], po_lines: list[POLine]) -> dict[str, Delivery]:
    po_head = {p.po: p for p in po_lines}
    out: dict[str, Delivery] = {}
    for r in sorted(receipts, key=lambda r: r.rdate):
        head = po_head[r.po]
        d = out.setdefault(r.receipt_id, Delivery(r.receipt_id, r.po, head.company, vatid.normalize(head.supplier_vat), r.rdate))
        d.qty[r.line_no] = d.qty.get(r.line_no, Decimal(0)) + r.qty
        if r.kind == "return":
            d.returns[r.line_no] = d.returns.get(r.line_no, Decimal(0)) + r.qty
    return out


def map_lines(eff: list[EffLine], pol: list[POLine]) -> list[tuple[EffLine, POLine | None]]:
    """Item code first; otherwise description similarity plus price closeness."""
    out = []
    for e in eff:
        best, best_s = None, 0.0
        for p in pol:
            if e.code and e.code == p.item_code:
                best, best_s = p, 2.0
                break
            s = name_similarity(e.description, p.description)
            if p.unit_price and abs(e.price - p.unit_price) / p.unit_price > Decimal("0.25"):
                s -= 0.3
            if s > best_s:
                best, best_s = p, s
        out.append((e, best if best_s >= 0.6 else None))
    return out


def match(chains: list[Chain], deliveries: dict[str, Delivery], po_lines: list[POLine],
          group_of: dict[str, str]) -> dict[str, ThreeWay]:
    lines_by_po: dict[str, list[POLine]] = {}
    for p in po_lines:
        lines_by_po.setdefault(p.po, []).append(p)
    dels_by_sup: dict[str, list[Delivery]] = {}
    for d in deliveries.values():
        dels_by_sup.setdefault(d.supplier, []).append(d)

    work = [c for c in chains if not c.zeroed and not c.orphan and c.gross > 0]
    by_sup: dict[str, list[Chain]] = {}
    for c in work:
        by_sup.setdefault(vatid.normalize(c.root.seller.vat_id), []).append(c)

    known = set(lines_by_po)
    rank = {c.unit: i for i, c in enumerate(sorted(work, key=lambda c: (c.root.received, c.root.register_id)))}
    cache: dict[tuple[str, str], tuple[float, list]] = {}

    def cost(c: Chain, d: Delivery):
        key = (c.unit, d.receipt_id)
        if key in cache:
            return cache[key][0]
        val = _cost(c, d, lines_by_po.get(d.po, []), group_of, known)
        if val is None:
            cache[key] = (None, [])
            return None
        x, checks = val
        x += rank[c.unit] * 1e-5  # tie-break: the earlier upload takes the receipt
        cache[key] = (x, checks)
        return x

    out: dict[str, ThreeWay] = {}
    for sup, cs in by_sup.items():
        ds = dels_by_sup.get(sup, [])
        if not ds:
            continue
        pairs = assign(cs, ds, cost, UNMATCHED_INVOICE, UNMATCHED_RECEIPT)
        for c, d, x in pairs:
            explicit = bool(c.root.po_ref) and c.root.po_ref == d.po
            alts = sorted(v for v in (cost(c, o) for o in ds if o is not d) if v is not None)
            runner = alts[0] if alts else None
            if explicit:
                conf = 1.0
            else:
                margin = (runner - x) if runner is not None else 0.6
                conf = max(0.0, min(1.0, (1 - x) * (0.6 + 0.4 * min(1.0, margin / 0.3))))
            out[c.unit] = ThreeWay(c, d, x, explicit, round(conf, 4), cache[(c.unit, d.receipt_id)][1], runner)
    _absorb_consolidated(out, deliveries)
    return out


def _absorb_consolidated(out: dict[str, "ThreeWay"], deliveries: dict[str, Delivery]):
    """One invoice for two receipts on the same PO: let a short invoice absorb an unused
    receipt of the same PO when that closes the gap exactly or partly."""
    used = {t.delivery.receipt_id for t in out.values()}
    spare_by_po: dict[str, list[Delivery]] = {}
    for d in sorted(deliveries.values(), key=lambda d: d.rdate):
        if d.receipt_id not in used:
            spare_by_po.setdefault(d.po, []).append(d)
    for t in out.values():
        short = [ch for ch in t.checks if ch.po_line is not None and ch.eff.qty > (ch.received or 0)]
        if not short or not spare_by_po.get(t.delivery.po):
            continue
        spare = spare_by_po[t.delivery.po]
        merged = Delivery(t.delivery.receipt_id, t.delivery.po, t.delivery.company, t.delivery.supplier,
                          t.delivery.rdate, dict(t.delivery.qty), dict(t.delivery.returns))
        taken = []
        for d in list(spare):
            if all((merged.qty.get(ch.po_line.line_no, 0)) >= ch.eff.qty for ch in short):
                break
            for ln, q in d.qty.items():
                merged.qty[ln] = merged.qty.get(ln, Decimal(0)) + q
            taken.append(d)
            spare.remove(d)
        if taken:
            merged.receipt_id = " + ".join([t.delivery.receipt_id] + [d.receipt_id for d in taken])
            merged.rdate = min([t.delivery.rdate] + [d.rdate for d in taken])
            t.delivery = merged
            for ch in t.checks:
                if ch.po_line is not None:
                    ch.received = merged.qty.get(ch.po_line.line_no)


def _cost(c: Chain, d: Delivery, pol: list[POLine], group_of, known: set) -> tuple[float, list[LineCheck]] | None:
    root = c.root
    if root.po_ref in known and root.po_ref != d.po:
        # explicit reference to a known PO: only that PO's deliveries are candidates
        return None
    if group_of.get(d.company) != root.country:
        return None
    eff = c.effective_lines()
    mapped = map_lines(eff, pol)
    hit = [(e, p) for e, p in mapped if p is not None]
    if not hit:
        return None
    m = len(hit) / len(eff)
    inv_qty = sum((e.qty for e in eff), Decimal(0)) or Decimal(1)
    q_err = sum((abs(e.qty - d.qty.get(p.line_no, Decimal(0))) for e, p in hit), Decimal(0)) / inv_qty
    p_err = sum((abs(e.price - p.unit_price) / p.unit_price for e, p in hit), Decimal(0)) / len(hit)
    # receipt lines the invoice does not explain (a bigger delivery is a worse fit)
    rec_lines = [ln for ln, q in d.qty.items() if q > 0]
    covered = {p.line_no for _, p in hit}
    cov = len(covered & set(rec_lines)) / len(rec_lines) if rec_lines else 1.0
    days = (root.issue_date - d.rdate).days
    if -2 <= days <= 10:
        date_pen = 0.0
    elif days < -2:  # invoiced before the goods arrived
        date_pen = min(1.0, (-2 - days) / 10)
    else:
        date_pen = min(1.0, (days - 10) / 20)
    x = ((1 - m) + (1 - cov) * 0.8 + float(min(q_err, Decimal(1))) * 0.6
         + float(min(p_err, Decimal("0.5"))) * 0.5 + date_pen * 0.3)
    checks = [LineCheck(e, p, d.qty.get(p.line_no) if p else None) for e, p in mapped]
    return x, checks
