"""UBL 2.1 Invoice / CreditNote under the Romanian CIUS-RO profile (RO e-Factura, ANAF SPV).

Correction model: a CreditNote (type 381) whose cac:BillingReference points at the
corrected invoice *number*. SPV does not link documents by upload index, so the chain
is resolved by seller + number later on.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..model import Invoice, Line, Party, VatCategory

NS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}


def _t(el, path: str, default: str | None = None) -> str | None:
    x = el.find(path, NS)
    return x.text.strip() if x is not None and x.text else default


def _party(el) -> Party:
    p = el.find("cac:Party", NS)
    return Party(
        name=_t(p, "cac:PartyLegalEntity/cbc:RegistrationName", ""),
        vat_id=_t(p, "cac:PartyTaxScheme/cbc:CompanyID", "") or _t(p, "cac:PartyLegalEntity/cbc:CompanyID", ""),
        country=_t(p, "cac:PostalAddress/cac:Country/cbc:IdentificationCode", "RO"),
    )


def parse(root) -> Invoice:
    credit = root.tag.endswith("}CreditNote")
    sign = Decimal(-1) if credit else Decimal(1)
    line_tag, qty_tag = ("cac:CreditNoteLine", "cbc:CreditedQuantity") if credit else ("cac:InvoiceLine", "cbc:InvoicedQuantity")
    lines = []
    for ln in root.findall(line_tag, NS):
        qty = Decimal(_t(ln, qty_tag))
        lines.append(Line(
            line_no=int(_t(ln, "cbc:ID")),
            item_code=_t(ln, "cac:Item/cac:SellersItemIdentification/cbc:ID"),
            description=_t(ln, "cac:Item/cbc:Name", ""),
            qty=sign * qty,
            unit_price=Decimal(_t(ln, "cac:Price/cbc:PriceAmount")),
            net=sign * Decimal(_t(ln, "cbc:LineExtensionAmount")),
            vat_rate=Decimal(_t(ln, "cac:Item/cac:ClassifiedTaxCategory/cbc:Percent", "0")),
        ))
    vat = [VatCategory(
        rate=Decimal(_t(st, "cac:TaxCategory/cbc:Percent", "0")),
        taxable=sign * Decimal(_t(st, "cbc:TaxableAmount")),
        tax=sign * Decimal(_t(st, "cbc:TaxAmount")),
    ) for st in root.findall("cac:TaxTotal/cac:TaxSubtotal", NS)]
    mt = "cac:LegalMonetaryTotal/"
    return Invoice(
        source="ubl-ro",
        register_id="",
        country="RO",
        number=_t(root, "cbc:ID"),
        issue_date=date.fromisoformat(_t(root, "cbc:IssueDate")),
        kind="credit" if credit else "invoice",
        currency=_t(root, "cbc:DocumentCurrencyCode", "RON"),
        seller=_party(root.find("cac:AccountingSupplierParty", NS)),
        buyer=_party(root.find("cac:AccountingCustomerParty", NS)),
        lines=lines,
        vat=vat,
        total_net=sign * Decimal(_t(root, mt + "cbc:TaxExclusiveAmount")),
        total_vat=sign * Decimal(_t(root, "cac:TaxTotal/cbc:TaxAmount", "0")),
        total_gross=sign * Decimal(_t(root, mt + "cbc:TaxInclusiveAmount")),
        po_ref=_t(root, "cac:OrderReference/cbc:ID"),
        corrects_number=_t(root, "cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID"),
        correction_reason=_t(root, "cbc:Note"),
    )
