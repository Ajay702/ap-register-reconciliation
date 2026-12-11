"""Reason codes, evidence packs and the clear score.

Every register chain and every unmatched ledger row ends as one Decision:
  clear     -> with the evidence that made it safe (pairs, tolerances, receipts)
  escalate  -> with ONE reason code, what was compared, which rule tripped, the human
               decision needed and the role that owns it.
Checks run in a fixed priority order so that, for example, a resubmitted duplicate is
reported as a duplicate and not as the quantity shortfall it also causes.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from . import rules, vatid
from .chains import Chain
from .identity import name_similarity
from .match_ledger import LedgerMatch
from .model import Decision, Invoice, LedgerEntry
from .threeway import PRICE_TOL, ThreeWay

FX_EUR = {"RO": Decimal("4.97"), "PL": Decimal("4.25"), "GR": Decimal("1")}  # fixed, illustrative
DUP_WINDOW = timedelta(days=7)  # services: no receipt to tell copies from repeat bills
GOODS_WINDOW = timedelta(days=21)  # goods: the receipt count decides

OWNER = {
    "DUPLICATE_RESUBMISSION": "AP lead",
    "DUPLICATE_REISSUE": "AP lead",
    "CREDIT_NOT_BOOKED": "AP clerk",
    "PRICE_VARIANCE": "Buyer who raised the PO",
    "QTY_SHORT": "Warehouse lead",
    "BUYER_VATID_WRONG": "Finance controller",
    "ROUNDING": "Finance controller",
    "MISSING_IN_LEDGER": "AP clerk",
    "NOT_IN_REGISTER": "Finance controller",
    "LOW_CONFIDENCE": "AP clerk",
}
REGISTER = {"RO": "ANAF SPV", "PL": "KSeF", "GR": "myDATA"}


def eur(cc: str, x: Decimal) -> float:
    return float((abs(x) / FX_EUR[cc]).quantize(Decimal("0.01")))


def fmt(x: Decimal | None, cur: str = "") -> str:
    if x is None:
        return "-"
    return f"{x:,.2f} {cur}".strip()


def doc_label(inv: Invoice) -> str:
    kind = {"invoice": "invoice", "credit": "credit note", "correction": "KOR correction"}[inv.kind]
    return f"{inv.number} ({kind})"


def _same_items(a: Chain, b: Chain) -> bool:
    """Same quantities line for line and the same items (code, or near-identical text)."""
    ea = sorted(a.effective_lines(), key=lambda e: (e.qty, e.net))
    eb = sorted(b.effective_lines(), key=lambda e: (e.qty, e.net))
    if len(ea) != len(eb):
        return False
    for x, y in zip(ea, eb):
        if x.qty != y.qty or abs(x.net - y.net) > Decimal("0.05"):
            return False
        if x.code and y.code:
            if x.code != y.code:
                return False
        elif name_similarity(x.description, y.description) < 0.75:
            return False
    return True


def find_duplicates(chains: list[Chain], tw: dict[str, ThreeWay], po_required: dict[str, bool]) -> dict[str, Chain]:
    """Return unit -> original chain for every chain judged a resubmitted duplicate.

    Candidates share supplier, gross and line quantities; items must agree by code or by
    near-identical text (resubmissions often carry an edited description). For goods the
    goods receipt is the decisive evidence, so the window is wide: a twin is a duplicate
    only if there are fewer receipts than invoices. Services have no receipt, so a tight
    7-day window keeps weekly identical bills apart.
    """
    groups: dict[tuple, list[Chain]] = {}
    for c in chains:
        if c.zeroed or c.orphan or c.gross <= 0:
            continue
        qtys = tuple(sorted(e.qty for e in c.effective_lines()))
        groups.setdefault((vatid.normalize(c.root.seller.vat_id), c.gross, qtys), []).append(c)
    dups: dict[str, Chain] = {}
    for (seller, _, _), cs in groups.items():
        if len(cs) < 2:
            continue
        goods = po_required.get(seller, False)
        window = GOODS_WINDOW if goods else DUP_WINDOW
        cs.sort(key=lambda c: (c.root.received, c.root.register_id))
        clusters: list[list[Chain]] = []
        for c in cs:
            for cl in clusters:
                if abs((c.root.issue_date - cl[0].root.issue_date).days) <= window.days and _same_items(cl[0], c):
                    cl.append(c)
                    break
            else:
                clusters.append([c])
        for cl in clusters:
            if len(cl) < 2:
                continue
            if goods:
                received = [c for c in cl if c.unit in tw]
                spare = [c for c in cl if c.unit not in tw]
                n_dup = len(cl) - max(len(received), 1)
                original = received[0] if received else cl[0]
                spare = [x for x in spare if x is not original]
                for c in spare[len(spare) - n_dup:] if n_dup > 0 else []:
                    dups[c.unit] = original
            else:
                for c in cl[1:]:
                    dups[c.unit] = cl[0]
    return dups


class Classifier:
    def __init__(self, chains, lm: LedgerMatch, tw, deliveries, companies, vendors, ledger: list[LedgerEntry]):
        self.chains = chains
        self.lm = lm
        self.tw = tw
        self.deliveries = deliveries
        self.company = {c.code: c for c in companies}
        self.group_vats = {vatid.normalize(c.vat): c for c in companies}
        self.po_required = {vatid.normalize(v.vat): v.po_required for v in vendors}
        self.vendor_name = {vatid.normalize(v.vat): v.name for v in vendors}
        self.ledger = {e.entry_id: e for e in ledger}
        self.dups = find_duplicates(chains, tw, self.po_required)
        self.chain_of_doc = {d.register_id: c for c in chains for d in c.docs}

    # ------------------------------------------------------------------ chains
    def decide(self, c: Chain) -> Decision:
        root, cc = c.root, c.root.country
        cur = root.currency
        dec = Decision(unit=c.unit, action="escalate", reason=None, score=0.0, country=cc,
                       docs=[d.register_id for d in c.docs],
                       ledger=[self.lm.by_doc[d.register_id].entry.entry_id for d in c.docs if d.register_id in self.lm.by_doc])
        pairs = {d.register_id: self.lm.by_doc.get(d.register_id) for d in c.docs}
        t = self.tw.get(c.unit)
        seller = vatid.normalize(root.seller.vat_id)
        supplier = self.vendor_name.get(seller, root.seller.name or seller)
        base = dict(supplier=supplier, register=REGISTER[cc], country=cc, currency=cur,
                    documents=[dict(number=d.number, kind=d.kind, date=str(d.issue_date), gross=fmt(d.total_gross, cur),
                                    register_id=d.register_id, file=f"{cc}/{d.file}",
                                    ledger=pairs[d.register_id].entry.entry_id if pairs[d.register_id] else None)
                               for d in c.docs])

        # 1. buyer VAT ID belongs to the company that ordered and booked the goods?
        owner = None
        if pairs[root.register_id]:
            owner = self.company[pairs[root.register_id].entry.company]
        elif t is not None:
            owner = self.company[t.delivery.company]
        buyer = vatid.normalize(root.buyer.vat_id)
        if owner is not None and buyer != vatid.normalize(owner.vat):
            billed = self.group_vats.get(buyer)
            return self._esc(dec, "BUYER_VATID_WRONG", base, root,
                             headline=f"Invoice is addressed to {billed.name if billed else 'an unknown buyer'}, "
                                      f"but {owner.name} ordered and booked it",
                             columns=["Invoice", "Ordered / booked by"],
                             rows=[("Buyer VAT ID", root.buyer.vat_id, owner.vat, True),
                                   ("Buyer name on invoice", root.buyer.name or "-", owner.name, False),
                                   ("PO", root.po_ref or (t.delivery.po if t else "-"), t.delivery.po if t else "-", False),
                                   ("VAT on invoice", fmt(root.total_vat, cur), "", False)],
                             rule="Buyer VAT ID must be the entity that owns the PO and the booking",
                             tolerance="exact match, no tolerance",
                             decision=f"Ask the supplier to correct the buyer to {owner.name}; do not deduct "
                                      f"{fmt(root.total_vat, cur)} VAT until the corrected invoice is in {REGISTER[cc]}",
                             risk=root.total_vat)

        # 2. resubmitted duplicate
        if c.unit in self.dups:
            o = self.dups[c.unit]
            p_o, p_c = pairs.get(root.register_id), self.lm.by_doc.get(o.root.register_id)
            booked = "booked as " + p_c.entry.entry_id if p_c else "not booked"
            return self._esc(dec, "DUPLICATE_RESUBMISSION", base, root,
                             headline=f"Same invoice uploaded again under a new number ({o.root.number} → {root.number})",
                             columns=[f"Original {o.root.number}", f"Copy {root.number}"],
                             rows=[("Register id", o.root.register_id, root.register_id, False),
                                   ("Issue date", str(o.root.issue_date), str(root.issue_date), False),
                                   ("Lines (item x qty)", _lines(o), _lines(c), True),
                                   ("Gross", fmt(o.gross, cur), fmt(c.gross, cur), True),
                                   ("Goods receipt", self.tw[o.unit].delivery.receipt_id if o.unit in self.tw else "-",
                                    "none left", True),
                                   ("Ledger", booked, p_o.entry.entry_id if p_o else "not booked", False)],
                             rule="Same supplier, same items, quantities and total, and fewer goods receipts than invoices",
                             tolerance="quantities and gross identical; item text similarity >= 0.75; within 21 days (goods) or 7 days (services)",
                             decision=(f"Block payment of {root.number}" + (f" and reverse ledger entry {p_o.entry.entry_id}" if p_o else " and do not book it")
                                       + f"; ask the supplier to cancel it in {REGISTER[cc]}"),
                             risk=c.gross)

        # 3. ledger coverage of the chain
        p_root = pairs[root.register_id]
        if p_root is None and not c.orphan:
            reason = "MISSING_IN_LEDGER"
            return self._esc(dec, reason, base, root,
                             headline=f"{doc_label(root)} is in {REGISTER[cc]} but not in the ledger",
                             columns=[REGISTER[cc], "Ledger"],
                             rows=[("Number", root.number, "no entry", True),
                                   ("Gross", fmt(c.gross, cur), "-", True),
                                   ("Issue date", str(root.issue_date), "-", False),
                                   ("Goods receipt", t.delivery.receipt_id if t else "-", "", False)],
                             rule="Every register invoice must be booked exactly once",
                             tolerance=f"ledger rows with the same supplier and gross within {fmt(Decimal('0.05'))}",
                             decision="Book it, or record why not (disputed, not ours)",
                             risk=Decimal(0))
        missing = [d for d in c.corrections if pairs[d.register_id] is None]
        if missing:
            kor = missing[0]
            if c.zeroed and c.reissue is not None and self.lm.by_doc.get(c.reissue.register_id):
                re_pair = self.lm.by_doc[c.reissue.register_id]
                return self._esc(dec, "DUPLICATE_REISSUE", base, root,
                                 headline=f"{root.number} was corrected to zero and reissued as {c.reissue.number}, "
                                          f"but the ledger still carries both",
                                 columns=[f"{REGISTER[cc]} (effective)", "Ledger"],
                                 rows=[(f"Original {root.number}", fmt(root.total_gross, cur), p_root.entry.entry_id + " " + fmt(p_root.entry.gross, cur), True),
                                       (f"Correction {kor.number}", fmt(kor.total_gross, cur), "not booked", True),
                                       ("Effective liability of the original", fmt(c.gross, cur), fmt(p_root.entry.gross, cur), True),
                                       (f"Reissue {c.reissue.number}", fmt(c.reissue.total_gross, cur), re_pair.entry.entry_id + " " + fmt(re_pair.entry.gross, cur), False),
                                       ("Reissue link", c.reissue_evidence, "", False)],
                                 rule="Correction chain resolves to zero; the reissue replaces it",
                                 tolerance="effective gross of the chain = 0.00",
                                 decision=f"Book correction {kor.number} (or reverse {p_root.entry.entry_id}); pay only {c.reissue.number}",
                                 risk=root.total_gross)
            return self._esc(dec, "CREDIT_NOT_BOOKED", base, root,
                             headline=f"{doc_label(kor)} against {root.number} is in {REGISTER[cc]} but not booked",
                             columns=[REGISTER[cc], "Ledger"],
                             rows=[(f"Invoice {root.number}", fmt(root.total_gross, cur), p_root.entry.entry_id, False),
                                   (f"{doc_label(kor)}", fmt(kor.total_gross, cur), "not booked", True),
                                   ("Effective payable", fmt(c.gross, cur), fmt(p_root.entry.gross, cur), True),
                                   ("Reason given", kor.correction_reason or "-", "", False)],
                             rule="Every correction in the register must be booked against its invoice",
                             tolerance="chain gross vs booked gross within 0.05",
                             decision=f"Book {kor.number} before the next payment run (payable drops by {fmt(-kor.total_gross, cur)})",
                             risk=kor.total_gross)

        # 4. document arithmetic / VAT rounding
        for d in c.docs:
            fails = [f for f in rules.check(d) if f["rule"] != "VATID"]
            if fails:
                f = fails[0]
                return self._esc(dec, "ROUNDING", base, root,
                                 headline=f"{doc_label(d)}: stated VAT differs from the rate times the base by {f.get('gap', '')}",
                                 columns=["Stated", "Recomputed"],
                                 rows=[(f["detail"], f["stated"], f["expected"], True),
                                       ("Net", fmt(d.total_net, cur), "", False),
                                       ("VAT total", fmt(d.total_vat, cur), "", False)],
                                 rule=f"{f['rule']}: {f['detail']}",
                                 tolerance="0.01 per VAT category (RO, PL) or per line (GR)",
                                 decision="Accept and book the stated VAT, or ask the supplier for a corrected invoice",
                                 risk=abs(Decimal(f.get("gap", "0"))))

        # 5. three-way checks
        if t is not None:
            for chk in t.checks:
                if chk.po_line is None:
                    continue
                var = (chk.eff.price - chk.po_line.unit_price) / chk.po_line.unit_price
                if var > PRICE_TOL:
                    extra = (chk.eff.price - chk.po_line.unit_price) * chk.eff.qty * (1 + chk.eff.rate / 100)
                    return self._esc(dec, "PRICE_VARIANCE", base, root,
                                     headline=f"{chk.eff.description}: invoiced {var:.1%} above the PO price",
                                     columns=["Invoice", f"PO {t.delivery.po}"],
                                     rows=[("Item", chk.eff.description, chk.po_line.description, False),
                                           ("Unit price", fmt(chk.eff.price, cur), fmt(chk.po_line.unit_price, cur), True),
                                           ("Quantity", str(chk.eff.qty), str(chk.po_line.qty), False),
                                           ("PO link", "explicit reference" if t.explicit else f"inferred (confidence {t.confidence:.2f})", "", False)],
                                     rule="Unit price may exceed the PO price by at most 2%",
                                     tolerance="+2.0% of PO unit price",
                                     decision=f"Approve the new price or ask for a credit of {fmt(extra, cur)}",
                                     risk=extra)
            for chk in t.checks:
                if chk.po_line is None:
                    continue
                rec = chk.received or Decimal(0)
                if chk.eff.qty > rec:
                    short = chk.eff.qty - rec
                    val = short * chk.eff.price * (1 + chk.eff.rate / 100)
                    return self._esc(dec, "QTY_SHORT", base, root,
                                     headline=f"{chk.eff.description}: invoiced {chk.eff.qty}, received {rec}",
                                     columns=["Invoice", f"Receipt {t.delivery.receipt_id}"],
                                     rows=[("Item", chk.eff.description, chk.po_line.description, False),
                                           ("Quantity", str(chk.eff.qty), str(rec), True),
                                           ("Receipt date", str(root.issue_date), str(t.delivery.rdate), False),
                                           ("PO link", "explicit reference" if t.explicit else f"inferred (confidence {t.confidence:.2f})", "", False)],
                                     rule="Invoiced quantity may not exceed the quantity received",
                                     tolerance="0 units",
                                     decision=f"Confirm the shortfall with the warehouse; hold {fmt(val, cur)} or request a credit note",
                                     risk=val)
        elif self.po_required.get(seller, False) and not c.zeroed and c.gross > 0:
            return self._esc(dec, "QTY_SHORT", base, root,
                             headline=f"No goods receipt matches {root.number}",
                             columns=["Invoice", "Goods receipts"],
                             rows=[("Lines", _lines(c), "no matching receipt", True),
                                   ("PO reference", root.po_ref or "none on the invoice", "", False)],
                             rule="Goods invoices are paid against a goods receipt",
                             tolerance="0 units",
                             decision="Confirm delivery with the warehouse before paying",
                             risk=c.gross)

        # 6. clear, with a confidence score and the evidence that made it safe
        qs = [pairs[d.register_id].quality for d in c.docs if pairs[d.register_id]]
        score = min(qs) if qs else 0.0
        if t is not None:
            score *= t.confidence
        checks = []
        for d in c.docs:
            p = pairs[d.register_id]
            checks.append(f"{doc_label(d)} = ledger {p.entry.entry_id}: gross gap {fmt(p.amount_gap)}, "
                          f"number match {p.number_sim:.2f}, {p.date_gap} days apart, supplier: {p.id_why}")
            checks += rules.within_tolerance_gaps(d)
        if c.zeroed:
            checks.append(f"chain resolves to 0.00; reissue: {c.reissue.number if c.reissue else 'none'}")
        if t is not None:
            checks.append(f"goods receipt {t.delivery.receipt_id} on PO {t.delivery.po} "
                          f"({'explicit reference' if t.explicit else f'inferred, confidence {t.confidence:.2f}'}); "
                          f"quantities and prices within tolerance")
        dec.action, dec.score = "clear", round(score, 4)
        dec.evidence = dict(base, headline="Matched to the ledger" + (" and a goods receipt" if t else ""), checks=checks)
        return dec

    def _esc(self, dec, reason, base, root, headline, columns, rows, rule, tolerance, decision, risk):
        dec.reason = reason
        dec.amount_eur = eur(root.country, Decimal(risk))
        dec.evidence = dict(base, headline=headline, columns=columns,
                            rows=[dict(label=r[0], values=[str(v) for v in r[1:-1]], tripped=r[-1]) for r in rows],
                            rule=rule, tolerance=tolerance, decision=decision, owner=OWNER[reason])
        return dec

    # ------------------------------------------------------------------ ledger rows with no register document
    def decide_orphan(self, e: LedgerEntry, invoices_by_seller: dict[str, list[Invoice]]) -> Decision:
        cc = e.company[:2]
        key, conf, why = self.lm.resolved[e.entry_id]
        near = sorted(invoices_by_seller.get(key or "", []), key=lambda i: abs(i.total_gross - e.gross))[:1]
        rows = [("Supplier", e.supplier_name, self.vendor_name.get(key, "unresolved") if key else "unresolved", False),
                ("Number", e.number, near[0].number if near else "-", True),
                ("Gross", fmt(e.gross, e.currency), fmt(near[0].total_gross, e.currency) if near else "-", True),
                ("Date", str(e.doc_date), str(near[0].issue_date) if near else "-", False)]
        dec = Decision(unit=f"gl:{e.entry_id}", action="escalate", reason="NOT_IN_REGISTER", score=0.0, country=cc,
                       ledger=[e.entry_id], amount_eur=eur(cc, e.gross))
        already = near[0] and self.lm.by_doc.get(near[0].register_id) if near else None
        note = (f"; nearest register document {near[0].number} is already booked as {already.entry.entry_id}"
                if already else "")
        dec.evidence = dict(supplier=e.supplier_name, register=REGISTER[cc], country=cc, currency=e.currency,
                            documents=[], headline=f"Ledger entry {e.entry_id} ({e.number}) has no document in {REGISTER[cc]}{note}",
                            columns=["Ledger", f"Closest in {REGISTER[cc]}"],
                            rows=[dict(label=r[0], values=[str(v) for v in r[1:-1]], tripped=r[-1]) for r in rows],
                            rule="Since e-invoicing became mandatory, only the register copy is a valid invoice",
                            tolerance="same supplier, gross within 0.05",
                            decision=f"Hold payment; ask the supplier to upload the invoice to {REGISTER[cc]}, or reverse it if it is a double booking",
                            owner=OWNER["NOT_IN_REGISTER"], supplier_resolution=why)
        return dec


def _lines(c: Chain) -> str:
    return "; ".join(f"{e.description} x {e.qty}" for e in c.effective_lines())
