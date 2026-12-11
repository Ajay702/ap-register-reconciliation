"""Seeded generator of one month of accounts-payable data for three fictional SMEs.

Outputs (in out_dir):
  companies.json, vendors.csv, po_lines.csv, receipts.csv, ledger.csv
  register/{RO,PL,GR}/*.xml + register/manifest.csv   (native XML per register)
  truth.jsonl   (one label per evaluation unit, from the injected defects)

Everything is fictional: names, IDs (check-digit valid), amounts. Labels come only from
what the generator injected, never from the engine.
"""
from __future__ import annotations

import csv
import json
import random
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

from .. import vatid
from ..model import Invoice, Line, Party, VatCategory, r2
from . import writers
from .catalog import COMPANIES, COUNTRY, ITEMS, LEDGER_GR, MONTHS, NAMES, QTYS, SERVICES

# Injected defects per country per month. Labels: the reason code a correct engine must give.
DEFECTS = [
    # (defect type, label, count per country)
    ("dup_resubmission", "DUPLICATE_RESUBMISSION", 12),
    ("zero_reissue_dup", "DUPLICATE_REISSUE", 10),
    ("zero_reissue_booked", "CLEAN", 5),
    ("partial_credit_unbooked", "CREDIT_NOT_BOOKED", 9),
    ("partial_credit_booked", "CLEAN", 8),
    ("price_above_tol", "PRICE_VARIANCE", 12),
    ("price_within_tol", "CLEAN", 10),
    ("qty_short", "QTY_SHORT", 12),
    ("buyer_vat_wrong", "BUYER_VATID_WRONG", 8),
    ("rounding_benign", "CLEAN", 10),
    ("rounding_material", "ROUNDING", 10),
    ("missing_in_ledger", "MISSING_IN_LEDGER", 12),
]
NOT_IN_REGISTER_PER_COUNTRY = 12


@dataclass
class Supplier:
    vat: str  # digits
    name: str
    country: str
    goods: bool
    items: list = field(default_factory=list)  # (code, desc, price, rate)
    services: list = field(default_factory=list)
    numfmt: tuple = ()
    seq: int = 0


@dataclass
class GDoc:
    entity: str  # RO / RO-S ...
    supplier: Supplier
    kind: str
    issue: date
    lines: list  # (code, desc, qty, price, rate) signed
    po: str | None = None  # written into the XML
    po_true: str | None = None
    delivery: str | None = None
    corrects: "GDoc | None" = None
    tax_adjust: dict = field(default_factory=dict)  # rate -> delta (RO/PL), line idx -> delta (GR)
    buyer: tuple | None = None  # (name, vat) override
    reason_text: str | None = None
    book: bool = True
    ledger_recompute: bool = False
    root: "GDoc | None" = None
    label: str = "CLEAN"
    defect: str = "clean"
    risk: D = D(0)
    note: str = ""
    # finalised
    number: str = ""
    register_id: str = ""
    received: date | None = None
    inv: Invoice | None = None


class MonthGen:
    def __init__(self, year: int, month: int, seed: int):
        self.y, self.m = year, month
        self.rng = random.Random(seed)
        self.first = date(year, month, 1)
        nxt = date(year + (month == 12), month % 12 + 1, 1)
        self.days = (nxt - self.first).days
        self.docs: list[GDoc] = []
        self.pos: list[dict] = []
        self.receipts: list[dict] = []
        self.ledger: list[dict] = []
        self.ledger_units: list[dict] = []
        self.suppliers: dict[str, list[Supplier]] = {}
        self.companies: list[dict] = []
        self.po_seq = 0
        self.rc_seq = 0

    # ------------------------------------------------------------------ helpers
    def day(self, lo=1, hi=None) -> date:
        hi = hi or self.days
        return self.first + timedelta(days=self.rng.randint(lo, hi) - 1)

    def clamp(self, d: date) -> date:
        last = self.first + timedelta(days=self.days - 1)
        return min(max(d, self.first), last)

    def price(self, lo, hi) -> D:
        return D(str(round(self.rng.uniform(lo, hi), 2)))

    def make_supplier(self, cc: str, used: set, goods: bool) -> Supplier:
        n = NAMES[cc]
        while True:
            name = n["pattern"].format(root=self.rng.choice(n["roots"]), act=self.rng.choice(n["acts"]),
                                       form=self.rng.choice(n["forms"]))
            if name not in used:
                used.add(name)
                break
        s = Supplier(vat=vatid.make(cc, self.rng), name=name, country=cc, goods=goods)
        code = "".join(ch for ch in unicodedata.normalize("NFKD", name) if ch.isalpha() and ch.isascii())[:3].upper() or "SUP"
        if goods:
            for i, (desc, lo, hi, ri) in enumerate(self.rng.sample(ITEMS[cc], self.rng.randint(3, 6))):
                s.items.append((f"{code}-{self.rng.randint(100, 999)}{i}", desc, self.price(lo, hi),
                                COUNTRY[cc]["rates"][ri]))
        else:
            s.services = [self.rng.choice(SERVICES[cc])]
        r = self.rng
        if cc == "RO":
            ser = (code[:2] + r.choice("ABCDEFGHKMNPRSTV"))
            s.numfmt = r.choice([("{ser} {n:06d}", ser), ("{ser}-{y}-{n:05d}", ser), ("{ser}{n}", ser)])
        elif cc == "PL":
            s.numfmt = r.choice([("FV/{y}/{m:02d}/{n:04d}", ""), ("FS {n}/{m:02d}/{y}", ""), ("{n:05d}/{y}", "")])
        else:
            s.numfmt = ("{ser}-{n}", r.choice(["A", "B", "TIM", "TPY", "ΤΔΑ"]))
        s.seq = r.randint(100, 4000)
        return s

    def next_number(self, s: Supplier, issue: date) -> str:
        s.seq += self.rng.randint(1, 9)
        fmt, ser = s.numfmt
        return fmt.format(ser=ser, n=s.seq, y=issue.year, m=issue.month)

    # ------------------------------------------------------------------ base month
    def build_country(self, cc: str):
        cfg = COUNTRY[cc]
        main_name, sister_name = COMPANIES[cc]
        main_vat, sister_vat = vatid.make(cc, self.rng), vatid.make(cc, self.rng)
        self.companies += [
            dict(code=cc, name=main_name, vat=main_vat, country=cc, currency=cfg["currency"], group=cc),
            dict(code=f"{cc}-S", name=sister_name, vat=sister_vat, country=cc, currency=cfg["currency"], group=cc),
        ]
        used: set = set()
        goods = [self.make_supplier(cc, used, True) for _ in range(34)]
        services = [self.make_supplier(cc, used, False) for _ in range(8)]
        sister_sup = [self.make_supplier(cc, used, False) for _ in range(3)]
        self.suppliers[cc] = goods + services + sister_sup

        for k, s in enumerate(goods):
            if k < 5:  # standing weekly order: identical items and quantities every week
                items = self.rng.sample(s.items, self.rng.randint(1, min(2, len(s.items))))
                plan = [(code, desc, D(self.rng.choice(QTYS)), price, rate) for code, desc, price, rate in items]
                for week in range(4):
                    self.make_po_flow(cc, s, main_vat, plan=plan, day=min(self.days, 3 + 7 * week + self.rng.randint(0, 2)))
            for _ in range(self.rng.randint(12, 20) - (4 if k < 5 else 0)):
                self.make_po_flow(cc, s, main_vat)
        for i, s in enumerate(services + sister_sup):
            entity = cc if i < len(services) else f"{cc}-S"
            self.make_services(cc, s, entity)

    def make_po_flow(self, cc: str, s: Supplier, company_vat: str, plan=None, day=None):
        cfg = COUNTRY[cc]
        inv_date = self.first + timedelta(days=day - 1) if day else self.day(3)
        self.po_seq += 1
        po = f"PO-{cc}-{self.po_seq:05d}"
        po_date = inv_date - timedelta(days=self.rng.randint(4, 14))
        if plan:
            items = [(c, d_, p, r) for c, d_, _, p, r in plan]
        else:
            items = self.rng.sample(s.items, self.rng.randint(1, min(3, len(s.items))))
        lines = []
        for ln, (code, desc, price, rate) in enumerate(items, 1):
            if plan:
                qty = plan[ln - 1][2]
            else:
                qty = D(self.rng.choice(QTYS))
                price = r2(price * D(str(1 + self.rng.uniform(-0.03, 0.03))))  # negotiated per order
            lines.append((code, desc, qty, price, rate))
            self.pos.append(dict(po=po, company=cc, supplier_vat=s.vat, po_date=po_date.isoformat(), line_no=ln,
                                 item_code=code, description=desc, qty=str(qty), unit_price=str(price),
                                 vat_rate=str(rate)))
        split = not plan and all(q[2] % 2 == 0 for q in lines) and self.rng.random() < 0.12
        with_ref = self.rng.random() < cfg["po_ref_share"]
        parts = [(inv_date, [(c, d_, q / 2, p, r) for c, d_, q, p, r in lines]),
                 (self.clamp(inv_date + timedelta(days=self.rng.randint(5, 12))),
                  [(c, d_, q / 2, p, r) for c, d_, q, p, r in lines])] if split else [(inv_date, lines)]
        consolidated = not split and not plan and all(q[2] % 2 == 0 for q in lines) and self.rng.random() < 0.06
        for k, (idate, plines) in enumerate(parts):
            rdate = idate - timedelta(days=self.rng.randint(0, 4))
            if consolidated:  # two receipts, one invoice for both
                half = [(i + 1, q / 2) for i, (_, _, q, _, _) in enumerate(plines)]
                self.new_receipt(cc, po, rdate - timedelta(days=self.rng.randint(5, 9)), half)
                rid = self.new_receipt(cc, po, rdate, half)
            else:
                rid = self.new_receipt(cc, po, rdate, [(i + 1, q) for i, (_, _, q, _, _) in enumerate(plines)])
            doc = GDoc(entity=cc, supplier=s, kind="invoice", issue=idate, lines=[tuple(x) for x in plines],
                       po=po if with_ref else None, po_true=po, delivery=rid,
                       defect="split_delivery" if split else "consolidated_invoice" if consolidated else "clean")
            doc.standing = bool(plan)
            self.docs.append(doc)

    def new_receipt(self, cc, po, rdate, lines) -> str:
        self.rc_seq += 1
        rid = f"{COUNTRY[cc]['receipt']}-{cc}-{self.rc_seq:05d}"
        for ln, q in lines:
            self.receipts.append(dict(receipt_id=rid, po=po, line_no=ln, qty=str(q), date=rdate.isoformat(),
                                      kind="receipt"))
        return rid

    def make_services(self, cc: str, s: Supplier, entity: str):
        desc_t, freq, lo, hi = s.services[0]
        price = self.price(lo, hi)
        rate = COUNTRY[cc]["rates"][0]
        mon = MONTHS[self.m][cc]
        if freq == "weekly":
            starts = list(range(1, self.days - 5, 7))
            periods = [(a, a + 6) for a in starts]
        elif freq == "monthly":
            periods = [(1, self.days)]
        else:
            periods = [(a, a) for a in sorted(self.rng.sample(range(1, self.days + 1), self.rng.randint(5, 9)))]
        for a, b in periods:
            desc = desc_t.format(a=f"{a:02d}", b=f"{b:02d}", mm=f"{self.m:02d}", mon=mon)
            issue = self.clamp(self.first + timedelta(days=b - 1 + self.rng.randint(0, 2)))
            amount = price if freq != "trip" else self.price(lo, hi)
            self.docs.append(GDoc(entity=entity, supplier=s, kind="invoice", issue=issue,
                                  lines=[(None, desc, D(1), amount, rate)], defect="service"))

    # ------------------------------------------------------------------ defects
    def inject(self, cc: str):
        r = self.rng
        sister_vat = next(c["vat"] for c in self.companies if c["code"] == f"{cc}-S")
        sister_name = next(c["name"] for c in self.companies if c["code"] == f"{cc}-S")
        main_name = next(c["name"] for c in self.companies if c["code"] == cc)
        pool = [d for d in self.docs if d.entity == cc and d.defect == "clean" and d.supplier.country == cc]
        services = [d for d in self.docs if d.entity == cc and d.defect == "service" and d.supplier.country == cc]
        r.shuffle(pool)
        r.shuffle(services)

        def take():
            return pool.pop()

        for defect, label, n in DEFECTS:
            for _ in range(n):
                if defect == "missing_in_ledger" and services and r.random() < 0.25:
                    d = services.pop()
                else:
                    d = take()
                d.defect, d.label = defect, label
                getattr(self, "_" + defect)(cc, d, sister=(sister_name, sister_vat), main_name=main_name)
        # NOT_IN_REGISTER: ledger entries without any register document
        for i in range(NOT_IN_REGISTER_PER_COUNTRY):
            self._not_in_register(cc, i)

    def _dup_resubmission(self, cc, a: GDoc, **_):
        lines = list(a.lines)
        gap = self.rng.randint(0, 3) if self.rng.random() < 0.85 else self.rng.randint(8, 12)
        if self.rng.random() < 0.3:  # resubmitted with an edited line text
            k = self.rng.randrange(len(lines))
            c0, d0, q0, p0, r0 = lines[k]
            lines[k] = (c0, d0 + {"RO": " (retransmis)", "PL": " (ponownie)", "GR": " (επανέκδοση)"}[cc], q0, p0, r0)
        b = GDoc(entity=a.entity, supplier=a.supplier, kind="invoice",
                 issue=self.clamp(a.issue + timedelta(days=gap)),
                 lines=lines, po=a.po, po_true=a.po_true, book=self.rng.random() < 0.5,
                 label="DUPLICATE_RESUBMISSION", defect="dup_resubmission",
                 note="same invoice resubmitted to the register under a new number")
        b.dup_of = a
        b.risk = a_gross(b)
        a.has_copy = True
        self.docs.append(b)
        a.defect, a.label = "clean", "CLEAN"  # the original stays clean; the copy is the defect
        self._late = getattr(self, "_late", set()) | {id(b)}

    def _zero_reissue(self, cc, a: GDoc, booked: bool):
        # Original went out with a wrong price on one line; it is zeroed and reissued correctly.
        k = self.rng.randrange(len(a.lines))
        good = list(a.lines)
        c0, d0, q0, p0, r0 = a.lines[k]
        a.lines[k] = (c0, d0, q0, r2(p0 * D(str(1 + self.rng.uniform(0.04, 0.10)))), r0)
        corr_date = self.clamp(a.issue + timedelta(days=self.rng.randint(2, 6)))
        corr = self.correction(cc, a, corr_date, {i: D(0) for i in range(len(a.lines))},
                               "Anulare factură: preț eronat" if cc == "RO" else
                               "Korekta do zera: błędna cena" if cc == "PL" else "Ακύρωση: λάθος τιμή")
        corr.book = booked
        reissue = GDoc(entity=a.entity, supplier=a.supplier, kind="invoice",
                       issue=self.clamp(corr_date + timedelta(days=self.rng.randint(0, 2))), lines=good,
                       po=a.po, po_true=a.po_true, delivery=a.delivery, defect="reissue_of_zeroed",
                       note="reissue after a correction to zero")
        a.delivery = None
        a.reissue = reissue
        self.docs += [corr, reissue]
        if not booked:
            a.risk = a_gross(a)
            a.note = "correction to zero and reissue; ledger holds the original and the reissue, not the correction"
        else:
            a.note = "correction to zero and reissue, all three booked"

    def _zero_reissue_dup(self, cc, a, **_):
        self._zero_reissue(cc, a, booked=False)

    def _zero_reissue_booked(self, cc, a, **_):
        self._zero_reissue(cc, a, booked=True)

    def correction(self, cc, a: GDoc, cdate: date, new_qty: dict, reason: str) -> GDoc:
        lines = []
        for i, (c, d_, q, p, rt) in enumerate(a.lines):
            if i not in new_qty:
                continue
            if cc == "PL":  # KOR: after row + negated before row
                lines.append((c, d_, new_qty[i], p, rt))
                lines.append((c, d_, -q, p, rt))
            else:
                lines.append((c, d_, -(q - new_qty[i]), p, rt))
        corr = GDoc(entity=a.entity, supplier=a.supplier, kind="correction" if cc == "PL" else "credit",
                    issue=cdate, lines=lines, po=a.po, po_true=a.po_true, corrects=a, reason_text=reason,
                    defect="correction")
        return corr

    def _partial_credit(self, cc, a: GDoc, booked: bool):
        k = self.rng.randrange(len(a.lines))
        q = a.lines[k][2]
        ret = max(D(1), (q * D(str(self.rng.uniform(0.1, 0.3)))).to_integral())
        cdate = self.clamp(a.issue + timedelta(days=self.rng.randint(3, 9)))
        corr = self.correction(cc, a, cdate, {k: q - ret},
                               "Retur marfă neconformă" if cc == "RO" else
                               "Zwrot towaru" if cc == "PL" else "Επιστροφή ελαττωματικών")
        corr.book = booked
        self.docs.append(corr)
        # The warehouse records the return against the original receipt.
        self.receipts.append(dict(receipt_id=a.delivery, po=a.po_true, line_no=k + 1, qty=str(-ret),
                                  date=cdate.isoformat(), kind="return"))
        if not booked:
            c, d_, _, p, rt = a.lines[k]
            a.risk = r2(ret * p * (1 + rt / 100))
            a.note = f"credit note for {ret} returned units is in the register but not in the ledger"
        else:
            a.note = "partial credit note, booked"

    def _partial_credit_unbooked(self, cc, a, **_):
        self._partial_credit(cc, a, booked=False)

    def _partial_credit_booked(self, cc, a, **_):
        self._partial_credit(cc, a, booked=True)

    def _price_var(self, a: GDoc, lo, hi):
        k = self.rng.randrange(len(a.lines))
        c, d_, q, p, rt = a.lines[k]
        newp = r2(p * D(str(1 + self.rng.uniform(lo, hi))))
        if newp == p:
            newp = p + D("0.01")
        a.lines[k] = (c, d_, q, newp, rt)
        return q * (newp - p) * (1 + rt / 100), (newp - p) / p

    def _price_above_tol(self, cc, a, **_):
        extra, pct = self._price_var(a, 0.023, 0.15)
        a.risk = r2(extra)
        a.note = f"unit price {pct:.1%} above the PO"

    def _price_within_tol(self, cc, a, **_):
        _, pct = self._price_var(a, 0.002, 0.015)
        a.note = f"unit price {pct:.1%} above the PO, inside the 2% tolerance"

    def _qty_short(self, cc, a, **_):
        k = self.rng.randrange(len(a.lines))
        q = a.lines[k][2]
        short = max(D(1), (q * D(str(self.rng.uniform(0.04, 0.25)))).to_integral())
        for rc in self.receipts:
            if rc["receipt_id"] == a.delivery and rc["line_no"] == k + 1:
                rc["qty"] = str(q - short)
        c, d_, _, p, rt = a.lines[k]
        a.risk = r2(short * p * (1 + rt / 100))
        a.note = f"invoiced {q}, received {q - short}"

    def _buyer_vat_wrong(self, cc, a, sister, main_name, **_):
        a.buyer = (main_name, sister[1])
        a.note = "buyer VAT ID belongs to the sister company; PO and booking are the parent's"
        a.risk = D(-1)  # filled with the VAT amount at finalise

    def _rounding_benign(self, cc, a, **_):
        if cc == "GR":
            a.tax_adjust = {self.rng.randrange(len(a.lines)): D(self.rng.choice(["0.01", "-0.01"]))}
        else:
            a.tax_adjust = {a.lines[0][4]: D(self.rng.choice(["0.01", "-0.01"]))}
        a.ledger_recompute = True
        a.note = "VAT 1 cent off the exact figure; the ledger recomputed VAT"

    def _rounding_material(self, cc, a, **_):
        delta = D(str(round(self.rng.uniform(0.03, 0.6), 2))) * self.rng.choice([1, -1])
        if cc == "GR":
            a.tax_adjust = {self.rng.randrange(len(a.lines)): delta}
        else:
            a.tax_adjust = {a.lines[0][4]: delta}
        a.risk = abs(delta)
        a.note = f"stated VAT {delta:+} off the rate x taxable amount; the ledger copied it"

    def _missing_in_ledger(self, cc, a, **_):
        a.book = False
        a.note = "in the register, never booked"

    def _not_in_register(self, cc, i):
        self.ledger_units.append(dict(cc=cc, i=i))  # materialised after finalise (needs numbers)

    # ------------------------------------------------------------------ finalise
    def finalise(self):
        # Numbers in issue order per supplier (copies and reissues get later numbers).
        by_sup: dict[int, list[GDoc]] = {}
        for d in self.docs:
            by_sup.setdefault(id(d.supplier), []).append(d)
        late = getattr(self, "_late", set())
        for docs in by_sup.values():
            docs.sort(key=lambda d: (d.issue, id(d) in late))
            for d in docs:
                d.number = self.next_number(d.supplier, d.issue)
        # Register ids in upload order per country.
        for cc in COUNTRY:
            docs = [d for d in self.docs if d.supplier.country == cc]
            for d in docs:
                d.received = d.issue + timedelta(days=self.rng.randint(0, 4))
                if getattr(d, "dup_of", None) is not None:  # the copy reaches the register after the original
                    d.received = max(d.received, d.dup_of.received + timedelta(days=self.rng.randint(0, 3)))
            docs.sort(key=lambda d: (d.received, d.issue))
            idx = self.rng.randint(5_100_000_000, 5_200_000_000) if cc == "RO" else 400_001_900_000_000
            for d in docs:
                idx += self.rng.randint(1, 900)
                if cc == "PL":
                    d.register_id = (f"{d.supplier.vat}-{d.issue:%Y%m%d}-"
                                     f"{self.rng.getrandbits(48):012X}-{self.rng.getrandbits(8):02X}")
                else:
                    d.register_id = str(idx)
        comp = {c["code"]: c for c in self.companies}
        # Corrections reference their target; chain roots for the truth units.
        for d in sorted(self.docs, key=lambda d: d.corrects is not None):
            if d.corrects is not None:
                d.root = d.corrects.root or d.corrects
            d.inv = build_invoice(d, comp)
        for d in self.docs:
            if d.label == "BUYER_VATID_WRONG":
                d.risk = abs(d.inv.total_vat)

    # ------------------------------------------------------------------ ledger
    def ledger_entry(self, d: GDoc, comp: dict, seq: int, variant: bool = True, store: bool = True) -> dict:
        r = self.rng
        cc = d.supplier.country
        inv = d.inv
        net, vat, gross = inv.total_net, inv.total_vat, inv.total_gross
        if d.ledger_recompute:
            vat = sum((r2(c.taxable * c.rate / 100) for c in inv.vat), D(0))
            gross = net + vat
        name, vat_typed, number, ddate = d.supplier.name, typed_vat(cc, d.supplier.vat, r), d.number, d.issue
        variants = []
        if variant:
            if r.random() < 0.45:
                name, variants = ledger_name(cc, name, r), variants + ["name"]
            if r.random() < 0.18:
                vat_typed, variants = "", variants + ["vat_blank"]
            x = r.random()
            if x < 0.22:
                number, variants = number_variant(number, r), variants + ["number_format"]
            elif x < 0.25:
                number, variants = number_typo(number, r), variants + ["number_typo"]
            if r.random() < 0.3:
                ddate, variants = d.issue + timedelta(days=r.randint(1, 7)), variants + ["posting_date"]
        if store:
            d.ledger_variants = variants
        booked_in = d.entity  # buyer-VAT defects are still booked by the parent company
        return dict(entry_id=f"GL-{cc}-{seq:05d}", company=booked_in, supplier_name=name, supplier_vat=vat_typed,
                    number=number, doc_date=ddate.isoformat(), net=f"{net:.2f}", vat=f"{vat:.2f}",
                    gross=f"{gross:.2f}", currency=inv.currency,
                    po=(d.po_true or "") if r.random() < 0.5 else "", kind="credit" if inv.total_gross < 0 else "invoice")

    def build_ledger(self):
        comp = {c["code"]: c for c in self.companies}
        rows = []  # (date, entry, doc or None, truth or None)
        for d in sorted(self.docs, key=lambda d: d.issue):
            if d.book:
                e = self.ledger_entry(d, comp, 0)
                rows.append((date.fromisoformat(e["doc_date"]), e, d, None))
        # NOT_IN_REGISTER entries: invented invoices, plus ledger double bookings of real ones.
        self.nir_truth = []
        for spec in self.ledger_units:
            cc = spec["cc"]
            booked = [d for d in self.docs if d.supplier.country == cc and d.book and d.kind == "invoice"
                      and d.entity == cc and d.label == "CLEAN" and d.defect in ("clean", "split_delivery", "service")
                      and not getattr(d, "has_copy", False)]
            if self.rng.random() < 0.35:
                src = self.rng.choice(booked)
                e = self.ledger_entry(src, comp, 0, store=False)
                e["number"] = number_variant(src.number, self.rng)
                e["doc_date"] = (src.issue + timedelta(days=self.rng.randint(6, 15))).isoformat()
                defect, note = "ledger_double_booking", f"second booking of {src.number}"
                risk = D(e["gross"])
                twin_src = src
            else:
                s = self.rng.choice([x for x in self.suppliers[cc] if x.goods])
                lines = [(c, d_, D(self.rng.choice(QTYS)), p, rt)
                         for c, d_, p, rt in self.rng.sample(s.items, self.rng.randint(1, min(2, len(s.items))))]
                fake = GDoc(entity=cc, supplier=s, kind="invoice", issue=self.day(), lines=lines)
                fake.number = fmt_unused(s, fake.issue, self.rng)
                fake.register_id = "none"
                fake.inv = build_invoice(fake, comp)
                e = self.ledger_entry(fake, comp, 0, store=False)
                defect, note = "not_in_register", "booked from a PDF; no register document exists"
                risk = fake.inv.total_gross
                twin_src = None
            t = dict(unit="", kind="ledger", label="NOT_IN_REGISTER", defect=defect, country=cc,
                     risk_eur=float(r2(risk / COUNTRY[cc]["fx"])), docs=[], ledger=[], note=note)
            t["_src"] = twin_src
            self.nir_truth.append(t)
            rows.append((date.fromisoformat(e["doc_date"]), e, None, t))
        rows.sort(key=lambda t: (t[0], t[1]["supplier_name"], t[1]["number"]))
        seqs = {cc: 0 for cc in COUNTRY}
        for _, e, d, t in rows:
            cc = e["company"][:2]
            seqs[cc] += 1
            e["entry_id"] = f"GL-{cc}-{seqs[cc]:05d}"
            if d is not None:
                d.ledger_id = e["entry_id"]
            if t is not None:
                t["unit"], t["ledger"] = f"gl:{e['entry_id']}", [e["entry_id"]]
        self.ledger = [e for _, e, _, _ in rows]
        for t in self.nir_truth:  # a double booking and its original are interchangeable
            src = t.pop("_src")
            t["twin"] = getattr(src, "ledger_id", None) if src is not None else None

    # ------------------------------------------------------------------ write
    def write(self, out: Path):
        out.mkdir(parents=True, exist_ok=True)
        (out / "companies.json").write_text(json.dumps(self.companies, ensure_ascii=False, indent=1))
        vendors = [dict(vat=COUNTRY[s.country]["prefix"] + s.vat if s.country != "PL" else s.vat, name=s.name,
                        country=s.country, po_required=int(s.goods))
                   for cc in COUNTRY for s in self.suppliers[cc]]
        _csv(out / "vendors.csv", vendors)
        _csv(out / "po_lines.csv", self.pos)
        _csv(out / "receipts.csv", self.receipts)
        _csv(out / "ledger.csv", self.ledger)
        manifest = []
        for d in self.docs:
            cc = d.supplier.country
            folder = out / "register" / cc
            folder.mkdir(parents=True, exist_ok=True)
            if cc == "RO":
                data = writers.write_ubl(d.inv)
            elif cc == "PL":
                data = writers.write_ksef(d.inv, d.corrects.issue if d.corrects else None)
            else:
                data = writers.write_mydata(d.inv, f"{self.rng.getrandbits(160):040X}")
            fname = f"{d.register_id}.xml"
            (folder / fname).write_bytes(data)
            manifest.append(dict(country=cc, register_id=d.register_id, file=f"{cc}/{fname}",
                                 received=d.received.isoformat()))
        manifest.sort(key=lambda m: (m["country"], m["received"], m["register_id"]))
        _csv(out / "register" / "manifest.csv", manifest)
        # Truth: one unit per register chain (root invoice + its corrections) and per orphan ledger entry.
        units = []
        for d in self.docs:
            if d.corrects is not None:
                continue
            chain = [x for x in self.docs if x is d or x.root is d]
            cc = d.supplier.country
            units.append(dict(
                unit=f"reg:{d.register_id}", kind="chain", label=d.label, defect=d.defect, country=cc,
                risk_eur=float(r2(D(d.risk) / COUNTRY[cc]["fx"])),
                docs=[x.register_id for x in chain],
                ledger=[getattr(x, "ledger_id", None) for x in chain if getattr(x, "ledger_id", None)],
                variants=sorted({v for x in chain for v in getattr(x, "ledger_variants", [])}),
                reissue=getattr(d, "reissue", None).register_id if getattr(d, "reissue", None) else None,
                dup_of=d.dup_of.register_id if getattr(d, "dup_of", None) else None,
                po=d.po_true, standing_order=bool(getattr(d, "standing", False)), note=d.note))
        units += self.nir_truth
        with open(out / "truth.jsonl", "w") as f:
            for u in units:
                f.write(json.dumps(u, ensure_ascii=False) + "\n")
        return dict(register_docs=len(self.docs), ledger_entries=len(self.ledger), units=len(units),
                    defects=sum(u["label"] != "CLEAN" for u in units))


def a_gross(d: GDoc) -> D:
    """Gross of a document before finalise (used for amounts at risk)."""
    net = sum((r2(q * p) for _, _, q, p, _ in d.lines), D(0))
    rates = {}
    for _, _, q, p, rt in d.lines:
        rates[rt] = rates.get(rt, D(0)) + r2(q * p)
    return net + sum((r2(v * k / 100) for k, v in rates.items()), D(0))


def build_invoice(d: GDoc, comp: dict) -> Invoice:
    cc = d.supplier.country
    cfg = COUNTRY[cc]
    lines, cats = [], {}
    for i, (code, desc, q, p, rt) in enumerate(d.lines, 1):
        net = r2(q * p)
        lv = None
        if cc == "GR":
            lv = r2(net * rt / 100) + d.tax_adjust.get(i - 1, D(0))
        lines.append(Line(i, code if cc != "GR" else None, desc, q, p, net, rt, lv))
        c = cats.setdefault(rt, [D(0), D(0)])
        c[0] += net
        if lv is not None:
            c[1] += lv
    vat = []
    for rt, (taxable, tax) in sorted(cats.items(), key=lambda t: -t[0]):
        if cc != "GR":
            tax = r2(taxable * rt / 100) + d.tax_adjust.get(rt, D(0))
        vat.append(VatCategory(rt, taxable, tax))
    company = comp[d.entity]
    buyer = Party(*(d.buyer or (company["name"], company["vat"])), cc)
    if cc == "RO":
        buyer.vat_id = "RO" + buyer.vat_id
    total_net = sum((c.taxable for c in vat), D(0))
    total_vat = sum((c.tax for c in vat), D(0))
    corr = d.corrects
    return Invoice(
        source=cfg["source"], register_id=d.register_id, country=cc, number=d.number, issue_date=d.issue,
        kind=d.kind, currency=cfg["currency"],
        seller=Party(d.supplier.name if cc != "GR" else "", ("RO" + d.supplier.vat) if cc == "RO" else d.supplier.vat, cc),
        buyer=buyer, lines=lines, vat=vat, total_net=total_net, total_vat=total_vat,
        total_gross=total_net + total_vat, po_ref=d.po,
        corrects_id=corr.register_id if corr is not None and cc != "RO" else None,
        corrects_number=corr.number if corr is not None and cc != "GR" else None,
        received=d.received, correction_reason=d.reason_text)


# ---------------------------------------------------------------------- ledger noise
def typed_vat(cc: str, digits: str, r: random.Random) -> str:
    pre = COUNTRY[cc]["prefix"]
    return r.choice([digits, pre + digits, f"{pre} {digits}", digits])


def ledger_name(cc: str, name: str, r: random.Random) -> str:
    if cc == "GR" and r.random() < 0.75:
        s = "".join(LEDGER_GR.get(ch, ch) for ch in name.lower())
        s = s.replace(".", "").upper() if r.random() < 0.5 else s.title()
        return s
    s = "".join(ch for ch in unicodedata.normalize("NFKD", name) if not unicodedata.combining(ch))
    s = s.replace("ł", "l").replace("Ł", "L")
    if r.random() < 0.08:  # acronym, e.g. 'SAL SRL'
        toks = [t for t in s.replace(".", "").split() if t.upper() not in ("SRL", "SA", "SP", "Z", "OO", "SPJ")]
        return "".join(t[0] for t in toks).upper() + " " + s.split()[-1].upper()
    opts = [s, s.upper(), name.replace("S.R.L.", "SRL").replace("Sp. z o.o.", "sp. z o.o."),
            ("SC " + s.upper()) if cc == "RO" else s.replace("Sp. z o.o.", "SP Z OO"),
            " ".join(s.split()[:-1]) if len(s.split()) > 2 else s]
    return r.choice(opts)


def number_variant(num: str, r: random.Random) -> str:
    import re
    parts = re.findall(r"[A-Za-zΑ-Ωα-ω]+|\d+", num)
    out = []
    for p in parts:
        if p.isdigit() and len(p) > 1 and p.startswith("0") and r.random() < 0.7:
            p = p.lstrip("0") or "0"
        elif p.isdigit() and len(p) < 6 and r.random() < 0.2:
            p = "0" + p
        out.append(p)
    return r.choice([" ", "/", "-", ""]).join(out)


def number_typo(num: str, r: random.Random) -> str:
    digits = [i for i, ch in enumerate(num) if ch.isdigit()]
    i = r.choice(digits[-3:])
    ch = str((int(num[i]) + r.randint(1, 8)) % 10)
    return num[:i] + ch + num[i + 1:]


def fmt_unused(s: Supplier, issue: date, r: random.Random) -> str:
    fmt, ser = s.numfmt
    return fmt.format(ser=ser, n=s.seq + r.randint(200, 900), y=issue.year, m=issue.month)


def _csv(path: Path, rows: list[dict]):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def generate(out: Path, year: int, month: int, seed: int) -> dict:
    g = MonthGen(year, month, seed)
    for cc in COUNTRY:
        g.build_country(cc)
    for cc in COUNTRY:
        g.inject(cc)
    g.finalise()
    g.build_ledger()
    return g.write(out)
