"""Document-level business rules, reproduced from public descriptions of EN 16931 BR-CO
rules, the CIUS-RO orders (OMF 1366/2021, 4092/2022) and the myDATA documentation.

Tolerance: one cent per VAT category (RO, PL) or per line (GR, where VAT is stated per
line). Anything above that is a real VAT figure the buyer would deduct wrongly.
"""
from __future__ import annotations

from decimal import Decimal

from . import vatid
from .model import Invoice, r2

VAT_TOL = Decimal("0.01")


def check(inv: Invoice) -> list[dict]:
    """Return failed rules only; each has rule, detail, expected, stated."""
    fails = []
    lines_net = sum((ln.net for ln in inv.lines), Decimal(0))
    if lines_net != inv.total_net:
        fails.append(dict(rule="BR-CO-10", detail="sum of line net amounts = invoice net total",
                          expected=str(lines_net), stated=str(inv.total_net)))
    cats_tax = sum((c.tax for c in inv.vat), Decimal(0))
    if cats_tax != inv.total_vat:
        fails.append(dict(rule="BR-CO-14", detail="invoice VAT total = sum of VAT category amounts",
                          expected=str(cats_tax), stated=str(inv.total_vat)))
    if inv.total_net + inv.total_vat != inv.total_gross:
        fails.append(dict(rule="BR-CO-15", detail="gross = net + VAT",
                          expected=str(inv.total_net + inv.total_vat), stated=str(inv.total_gross)))
    if inv.source == "mydata":
        for ln in inv.lines:
            exp = r2(ln.net * ln.vat_rate / 100)
            if ln.vat_amount is not None and abs(ln.vat_amount - exp) > VAT_TOL:
                fails.append(dict(rule="myDATA line VAT", detail=f"line {ln.line_no}: vatAmount = netValue x {ln.vat_rate}%",
                                  expected=str(exp), stated=str(ln.vat_amount), gap=str(ln.vat_amount - exp)))
    else:
        for c in inv.vat:
            exp = r2(c.taxable * c.rate / 100)
            if abs(c.tax - exp) > VAT_TOL:
                fails.append(dict(rule="BR-CO-17", detail=f"VAT {c.rate}% category amount = taxable x rate",
                                  expected=str(exp), stated=str(c.tax), gap=str(c.tax - exp)))
    for role, party in (("seller", inv.seller), ("buyer", inv.buyer)):
        if not vatid.valid(inv.country, party.vat_id):
            fails.append(dict(rule="VATID", detail=f"{role} VAT ID check digit ({inv.country})",
                              expected="valid", stated=party.vat_id))
    return fails


def within_tolerance_gaps(inv: Invoice) -> list[str]:
    """Benign one-cent rounding gaps worth showing as evidence on a cleared item."""
    notes = []
    if inv.source == "mydata":
        for ln in inv.lines:
            exp = r2(ln.net * ln.vat_rate / 100)
            if ln.vat_amount is not None and 0 < abs(ln.vat_amount - exp) <= VAT_TOL:
                notes.append(f"line {ln.line_no} VAT {ln.vat_amount} vs {exp} (within 0.01)")
    else:
        for c in inv.vat:
            exp = r2(c.taxable * c.rate / 100)
            if 0 < abs(c.tax - exp) <= VAT_TOL:
                notes.append(f"VAT {c.rate}%: {c.tax} vs {exp} (within 0.01)")
    return notes
