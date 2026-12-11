import itertools
import random
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from recon import vatid
from recon.assign import assign, hungarian
from recon.chains import Chain, norm_number, resolve
from recon.generator import writers
from recon.identity import Resolver, name_similarity
from recon.model import Invoice, Line, Party, Vendor, VatCategory, r2
from recon.parsers import ksef_fa3, mydata, ubl_ro
from recon import rules


def make_invoice(country, number, lines, kind="invoice", register_id="", corrects_id=None, corrects_number=None,
                 issue=date(2026, 11, 5), tax_adjust=D(0), seller_vat=None, line_vat_adjust=None):
    """lines: (code, desc, qty, price, rate), signed like the canonical model."""
    src = {"RO": "ubl-ro", "PL": "ksef-fa3", "GR": "mydata"}[country]
    cur = {"RO": "RON", "PL": "PLN", "GR": "EUR"}[country]
    seller_vat = seller_vat or vatid.make(country, random.Random(1))
    buyer_vat = vatid.make(country, random.Random(2))
    ls, cats = [], {}
    for i, (code, desc, q, p, rt) in enumerate(lines, 1):
        net = r2(q * p)
        lv = r2(net * rt / 100) + ((line_vat_adjust or {}).get(i, D(0))) if country == "GR" else None
        ls.append(Line(i, code if country != "GR" else None, desc, q, p, net, rt, lv))
        c = cats.setdefault(rt, [D(0), D(0)])
        c[0] += net
        c[1] += lv or D(0)
    vat = []
    for rt, (tx, t) in cats.items():
        vat.append(VatCategory(rt, tx, t if country == "GR" else r2(tx * rt / 100) + tax_adjust))
    net = sum((c.taxable for c in vat), D(0))
    tax = sum((c.tax for c in vat), D(0))
    return Invoice(src, register_id, country, number, issue, kind, cur,
                   Party("Supplier Test SRL" if country != "GR" else "", ("RO" if country == "RO" else "") + seller_vat, country),
                   Party("Buyer Test", ("RO" if country == "RO" else "") + buyer_vat, country),
                   ls, vat, net, tax, net + tax, po_ref="PO-1" if country != "GR" else None,
                   corrects_id=corrects_id, corrects_number=corrects_number, received=issue)


def roundtrip(inv: Invoice) -> Invoice:
    if inv.country == "RO":
        out = ubl_ro.parse(ET.fromstring(writers.write_ubl(inv)))
    elif inv.country == "PL":
        out = ksef_fa3.parse(ET.fromstring(writers.write_ksef(inv)))
    else:
        out = mydata.parse(ET.fromstring(writers.write_mydata(inv, "AB12")))
    out.register_id = out.register_id or inv.register_id
    out.received = inv.received
    return out


class VatIdTests(unittest.TestCase):
    def test_generated_ids_valid_and_single_digit_change_invalid(self):
        rng = random.Random(3)
        for cc in ("RO", "PL", "GR"):
            for _ in range(50):
                v = vatid.make(cc, rng)
                self.assertTrue(vatid.valid(cc, v), (cc, v))
                bad = v[:-1] + str((int(v[-1]) + 1) % 10)
                self.assertFalse(vatid.valid(cc, bad), (cc, bad))

    def test_normalize_prefixes_and_spaces(self):
        self.assertEqual(vatid.normalize("RO 1234-567"), "1234567")
        self.assertEqual(vatid.normalize("el123456789"), "123456789")
        self.assertEqual(vatid.normalize("PL1234567890"), "1234567890")


class ParserRoundTripTests(unittest.TestCase):
    def test_ubl_invoice_and_credit_note(self):
        inv = make_invoice("RO", "ABC 000123", [("X-1", "Cutie carton", D(10), D("4.55"), D(21)),
                                                ("X-2", "Cafea boabe 1 kg", D(3), D("80.10"), D(11))])
        out = roundtrip(inv)
        self.assertEqual((out.total_net, out.total_vat, out.total_gross), (inv.total_net, inv.total_vat, inv.total_gross))
        self.assertEqual([l.item_code for l in out.lines], ["X-1", "X-2"])
        self.assertEqual(out.po_ref, "PO-1")
        cn = make_invoice("RO", "ABC 000130", [("X-1", "Cutie carton", D(-2), D("4.55"), D(21))], kind="credit",
                          corrects_number="ABC 000123")
        out = roundtrip(cn)
        self.assertEqual(out.kind, "credit")
        self.assertLess(out.total_gross, 0)  # credit notes carry positive XML amounts, negative canonical ones
        self.assertEqual(out.lines[0].qty, D(-2))
        self.assertEqual(out.corrects_number, "ABC 000123")

    def test_ksef_kor_before_after_rows(self):
        kor = make_invoice("PL", "FV/2026/11/0099",
                           [("T-1", "Taśma", D(0), D("5.00"), D(23)), ("T-1", "Taśma", D(-40), D("5.00"), D(23))],
                           kind="correction", corrects_id="123-20261101-ABC-01", corrects_number="FV/2026/11/0042")
        out = roundtrip(kor)
        self.assertEqual(out.kind, "correction")
        self.assertEqual(sum(l.qty for l in out.lines), D(-40))  # after (0) minus before (40)
        self.assertEqual(out.total_gross, D("-246.00"))
        self.assertEqual(out.corrects_id, "123-20261101-ABC-01")

    def test_mydata_per_line_vat_and_no_unit_price(self):
        inv = make_invoice("GR", "A-77", [(None, "Ζάχαρη 1 kg", D(120), D("1.07"), D(13))], register_id="400001900000123")
        out = roundtrip(inv)
        self.assertEqual(out.register_id, "400001900000123")  # the MARK travels inside the document
        self.assertEqual(out.lines[0].vat_amount, r2(D("128.40") * 13 / 100))
        self.assertEqual(out.lines[0].unit_price, D("1.07"))
        self.assertEqual(out.number, "A-77")


class RuleTests(unittest.TestCase):
    def test_one_cent_is_tolerated_three_cents_is_not(self):
        lines = [("X", "Item", D(7), D("3.33"), D(21))]
        self.assertEqual(rules.check(make_invoice("RO", "A1", lines, tax_adjust=D("0.01"))), [])
        fails = rules.check(make_invoice("RO", "A1", lines, tax_adjust=D("0.03")))
        self.assertEqual([f["rule"] for f in fails], ["BR-CO-17"])

    def test_greek_vat_is_checked_per_line(self):
        lines = [(None, "Α", D(3), D("2.35"), D(24)), (None, "Β", D(1), D("9.99"), D(24))]
        self.assertEqual(rules.check(make_invoice("GR", "A-1", lines, line_vat_adjust={2: D("0.01")})), [])
        fails = rules.check(make_invoice("GR", "A-1", lines, line_vat_adjust={2: D("0.05")}))
        self.assertEqual(fails[0]["rule"], "myDATA line VAT")


class ChainTests(unittest.TestCase):
    def setUp(self):
        self.vat = vatid.make("PL", random.Random(9))

    def test_kor_to_zero_resolves_and_reissue_is_inferred(self):
        a = make_invoice("PL", "FV/1", [("T-1", "Taśma", D(40), D("5.30"), D(23))], register_id="K1",
                         seller_vat=self.vat, issue=date(2026, 11, 3))
        kor = make_invoice("PL", "FV/2", [("T-1", "Taśma", D(0), D("5.30"), D(23)), ("T-1", "Taśma", D(-40), D("5.30"), D(23))],
                           kind="correction", register_id="K2", corrects_id="K1", seller_vat=self.vat, issue=date(2026, 11, 6))
        b = make_invoice("PL", "FV/3", [("T-1", "Taśma", D(40), D("5.00"), D(23))], register_id="K3",
                         seller_vat=self.vat, issue=date(2026, 11, 7))
        other = make_invoice("PL", "FV/4", [("Z-9", "Other", D(1), D("1.00"), D(23))], register_id="K4",
                             seller_vat=self.vat, issue=date(2026, 11, 7))
        chains = {c.root.register_id: c for c in resolve([a, kor, b, other])}
        self.assertEqual(set(chains), {"K1", "K3", "K4"})
        self.assertTrue(chains["K1"].zeroed)
        self.assertEqual(chains["K1"].gross, 0)
        self.assertIs(chains["K1"].reissue, b)

    def test_ubl_credit_links_by_number_and_reduces_quantity(self):
        a = make_invoice("RO", "ARF-0042", [("X", "Palet", D(20), D("50.00"), D(21))], register_id="5100")
        cn = make_invoice("RO", "ARF-0050", [("X", "Palet", D(-5), D("50.00"), D(21))], kind="credit",
                          register_id="5101", corrects_number="ARF 42", seller_vat=vatid.normalize(a.seller.vat_id))
        chains = resolve([a, cn])
        self.assertEqual(len(chains), 1)
        eff = chains[0].effective_lines()
        self.assertEqual(eff[0].qty, D(15))
        self.assertFalse(chains[0].zeroed)

    def test_number_normalisation(self):
        self.assertEqual(norm_number("FV/2026/11/0123"), norm_number("fv 2026-11-123"))
        self.assertNotEqual(norm_number("FV/2026/11/0123"), norm_number("FV/2026/11/0124"))


class AssignTests(unittest.TestCase):
    def test_hungarian_matches_brute_force(self):
        rng = random.Random(5)
        for _ in range(40):
            n = rng.randint(1, 6)
            a = [[rng.random() for _ in range(n)] for _ in range(n)]
            sol = hungarian(a)
            best = min(sum(a[i][p[i]] for i in range(n)) for p in itertools.permutations(range(n)))
            self.assertAlmostEqual(sum(a[i][sol[i]] for i in range(n)), best, places=9)

    def test_global_assignment_beats_greedy_and_respects_unmatched(self):
        costs = {("r1", "c1"): 0.1, ("r1", "c2"): 0.2, ("r2", "c1"): 0.15}
        out = assign(["r1", "r2"], ["c1", "c2"], lambda r, c: costs.get((r, c)), 0.5, 0.5)
        self.assertEqual(sorted((r, c) for r, c, _ in out), [("r1", "c2"), ("r2", "c1")])
        out = assign(["r1"], ["c1"], lambda r, c: 1.5, 0.5, 0.5)
        self.assertEqual(out, [])  # costlier than leaving both open


class IdentityTests(unittest.TestCase):
    def test_romanian_and_greek_variants(self):
        self.assertGreater(name_similarity("SC STEFANESCU AMBALAJE S.R.L.", "Ștefănescu Ambalaje SRL"), 0.9)
        self.assertGreater(name_similarity("PAPADOPOULOS SYSKEVASIES AE", "Παπαδόπουλος Συσκευασίες Α.Ε."), 0.6)
        self.assertLess(name_similarity("Nowak Transport Sp. z o.o.", "Kowalski Chemia S.A."), 0.3)

    def test_resolver_prefers_vat_then_confident_name(self):
        rng = random.Random(11)  # fictional, check-digit-valid IDs
        a, b = vatid.make("RO", rng), vatid.make("RO", rng)
        vendors = [Vendor("RO" + a, "Ștefănescu Ambalaje SRL", "RO", True),
                   Vendor("RO" + b, "Bucegi Logistică SA", "RO", True)]
        r = Resolver(vendors)
        self.assertEqual(r.resolve("anything", a, "RO")[1], 1.0)
        key, conf, _ = r.resolve("SC STEFANESCU AMBALAJE SRL", "", "RO")
        self.assertEqual(key, a)
        self.assertLess(conf, 1.0)
        self.assertIsNone(r.resolve("XYZ SRL", "", "RO")[0])


class EndToEndTests(unittest.TestCase):
    def test_generated_month_is_reconciled(self):
        from recon.evaluate import align, metrics
        from recon.generator.gen import generate
        from recon.loader import load_truth
        from recon.pipeline import run
        with tempfile.TemporaryDirectory() as d:
            generate(Path(d), 2026, 11, 4242)
            r = run(Path(d), tau=0.5)
            m = metrics(align(load_truth(Path(d)), r.decisions))
        self.assertGreater(m["macro_f1"], 0.9)
        self.assertLess(m["false_clear_rate"], 0.01)
        self.assertGreater(m["dup_recall"], 0.9)


if __name__ == "__main__":
    unittest.main()
