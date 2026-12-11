"""AADE myDATA InvoicesDoc (as returned by RequestDocs), invoice v1.0 namespace.

Format facts the engine has to live with:
- The issuer block carries only VAT number, country and branch, no name, so Greek
  supplier identity is VAT-only on the register side.
- VAT is stated per line (vatAmount) and summed, not computed per category.
- There is no unit price, only quantity and netValue.
- There is no buyer order (PO) reference, so every GR invoice is matched to its goods
  receipt by supplier, items and quantities.
- Credit notes (type 5.1) point at the corrected invoice through correlatedInvoices (MARK).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..model import CENT, Invoice, Line, Party, VatCategory

NS = {"d": "http://www.aade.gr/myDATA/invoice/v1.0"}
VAT_CATEGORY = {"1": Decimal("24"), "2": Decimal("13"), "3": Decimal("6"), "7": Decimal("0")}


def _t(el, path, default=None):
    x = el.find(path, NS)
    return x.text.strip() if x is not None and x.text else default


def parse(root) -> Invoice:
    inv = root.find(".//d:invoice", NS)
    hdr = inv.find("d:invoiceHeader", NS)
    itype = _t(hdr, "d:invoiceType")
    credit = itype.startswith("5.")
    sign = Decimal(-1) if credit else Decimal(1)
    lines, by_rate = [], {}
    for d in inv.findall("d:invoiceDetails", NS):
        qty = Decimal(_t(d, "d:quantity", "1"))
        net = Decimal(_t(d, "d:netValue"))
        rate = VAT_CATEGORY[_t(d, "d:vatCategory")]
        vat_amt = Decimal(_t(d, "d:vatAmount", "0"))
        lines.append(Line(
            line_no=int(_t(d, "d:lineNumber")),
            item_code=None,
            description=_t(d, "d:itemDescr", ""),
            qty=sign * qty,
            unit_price=(net / qty).quantize(CENT) if qty else net,
            net=sign * net,
            vat_rate=rate,
            vat_amount=sign * vat_amt,
        ))
        t = by_rate.setdefault(rate, [Decimal(0), Decimal(0)])
        t[0] += sign * net
        t[1] += sign * vat_amt
    s = inv.find("d:invoiceSummary", NS)
    issuer, cp = inv.find("d:issuer", NS), inv.find("d:counterpart", NS)
    series, aa = _t(hdr, "d:series", ""), _t(hdr, "d:aa", "")
    return Invoice(
        source="mydata",
        register_id=_t(inv, "d:mark", ""),
        country="GR",
        number=f"{series}-{aa}" if series else aa,
        issue_date=date.fromisoformat(_t(hdr, "d:issueDate")),
        kind="credit" if credit else "invoice",
        currency=_t(hdr, "d:currency", "EUR"),
        seller=Party(name="", vat_id=_t(issuer, "d:vatNumber", ""), country=_t(issuer, "d:country", "GR")),
        buyer=Party(name=_t(cp, "d:name", "") or "", vat_id=_t(cp, "d:vatNumber", ""), country=_t(cp, "d:country", "GR")),
        lines=lines,
        vat=[VatCategory(r, v[0], v[1]) for r, v in sorted(by_rate.items())],
        total_net=sign * Decimal(_t(s, "d:totalNetValue")),
        total_vat=sign * Decimal(_t(s, "d:totalVatAmount")),
        total_gross=sign * Decimal(_t(s, "d:totalGrossValue")),
        po_ref=None,
        corrects_id=_t(hdr, "d:correlatedInvoices"),
    )
