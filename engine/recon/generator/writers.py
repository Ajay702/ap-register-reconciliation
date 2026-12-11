"""Serialise canonical invoices into the three native register formats.

The generator writes native XML and the engine reads it back through the parsers, so
the evaluation exercises the real parsing path, not an in-memory shortcut.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from decimal import Decimal

from ..model import Invoice

UBL_INV = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
UBL_CN = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
FA3 = "http://crd.gov.pl/wzor/2025/06/25/13775/"
MYD = "http://www.aade.gr/myDATA/invoice/v1.0"

ET.register_namespace("cac", CAC)
ET.register_namespace("cbc", CBC)
CIUS_RO = "urn:cen.eu:en16931:2017#compliant#urn:efactura.mfinante.ro:CIUS-RO:1.0.1"


def _m(x: Decimal) -> str:
    return f"{abs(x):.2f}"


def _q(x: Decimal) -> str:
    x = abs(x)
    return str(int(x)) if x == x.to_integral() else f"{x:.3f}"


def _sub(parent, tag, text=None, **attrs):
    el = ET.SubElement(parent, tag, {k.replace("_", ""): v for k, v in attrs.items()})
    if text is not None:
        el.text = str(text)
    return el


# --------------------------------------------------------------------------- UBL CIUS-RO
def _ubl_party(parent, tag, party, county):
    p = _sub(_sub(parent, f"{{{CAC}}}{tag}"), f"{{{CAC}}}Party")
    a = _sub(p, f"{{{CAC}}}PostalAddress")
    _sub(a, f"{{{CBC}}}StreetName", "Str. Industriilor 14")
    _sub(a, f"{{{CBC}}}CityName", county[1])
    _sub(a, f"{{{CBC}}}CountrySubentity", county[0])  # CIUS-RO: ISO 3166-2 code, e.g. RO-BV
    _sub(_sub(a, f"{{{CAC}}}Country"), f"{{{CBC}}}IdentificationCode", "RO")
    ts = _sub(p, f"{{{CAC}}}PartyTaxScheme")
    _sub(ts, f"{{{CBC}}}CompanyID", party.vat_id)
    _sub(_sub(ts, f"{{{CAC}}}TaxScheme"), f"{{{CBC}}}ID", "VAT")
    le = _sub(p, f"{{{CAC}}}PartyLegalEntity")
    _sub(le, f"{{{CBC}}}RegistrationName", party.name)


def write_ubl(inv: Invoice, county=("RO-BV", "BRASOV")) -> bytes:
    credit = inv.kind == "credit"
    root = ET.Element(f"{{{UBL_CN if credit else UBL_INV}}}{'CreditNote' if credit else 'Invoice'}")
    cur = inv.currency
    _sub(root, f"{{{CBC}}}CustomizationID", CIUS_RO)
    _sub(root, f"{{{CBC}}}ID", inv.number)
    _sub(root, f"{{{CBC}}}IssueDate", inv.issue_date.isoformat())
    _sub(root, f"{{{CBC}}}{'CreditNoteTypeCode' if credit else 'InvoiceTypeCode'}", "381" if credit else "380")
    if inv.correction_reason:
        _sub(root, f"{{{CBC}}}Note", inv.correction_reason)
    _sub(root, f"{{{CBC}}}DocumentCurrencyCode", cur)
    if inv.po_ref:
        _sub(_sub(root, f"{{{CAC}}}OrderReference"), f"{{{CBC}}}ID", inv.po_ref)
    if inv.corrects_number:
        r = _sub(_sub(root, f"{{{CAC}}}BillingReference"), f"{{{CAC}}}InvoiceDocumentReference")
        _sub(r, f"{{{CBC}}}ID", inv.corrects_number)
    _ubl_party(root, "AccountingSupplierParty", inv.seller, county)
    _ubl_party(root, "AccountingCustomerParty", inv.buyer, ("RO-B", "SECTOR1"))
    tt = _sub(root, f"{{{CAC}}}TaxTotal")
    _sub(tt, f"{{{CBC}}}TaxAmount", _m(inv.total_vat), currencyID=cur)
    for c in inv.vat:
        st = _sub(tt, f"{{{CAC}}}TaxSubtotal")
        _sub(st, f"{{{CBC}}}TaxableAmount", _m(c.taxable), currencyID=cur)
        _sub(st, f"{{{CBC}}}TaxAmount", _m(c.tax), currencyID=cur)
        tc = _sub(st, f"{{{CAC}}}TaxCategory")
        _sub(tc, f"{{{CBC}}}ID", "S")
        _sub(tc, f"{{{CBC}}}Percent", str(c.rate))
        _sub(_sub(tc, f"{{{CAC}}}TaxScheme"), f"{{{CBC}}}ID", "VAT")
    mt = _sub(root, f"{{{CAC}}}LegalMonetaryTotal")
    for tag, val in (("LineExtensionAmount", inv.total_net), ("TaxExclusiveAmount", inv.total_net),
                     ("TaxInclusiveAmount", inv.total_gross), ("PayableAmount", inv.total_gross)):
        _sub(mt, f"{{{CBC}}}{tag}", _m(val), currencyID=cur)
    for ln in inv.lines:
        el = _sub(root, f"{{{CAC}}}{'CreditNoteLine' if credit else 'InvoiceLine'}")
        _sub(el, f"{{{CBC}}}ID", ln.line_no)
        _sub(el, f"{{{CBC}}}{'CreditedQuantity' if credit else 'InvoicedQuantity'}", _q(ln.qty), unitCode="H87")
        _sub(el, f"{{{CBC}}}LineExtensionAmount", _m(ln.net), currencyID=cur)
        it = _sub(el, f"{{{CAC}}}Item")
        _sub(it, f"{{{CBC}}}Name", ln.description)
        if ln.item_code:
            _sub(_sub(it, f"{{{CAC}}}SellersItemIdentification"), f"{{{CBC}}}ID", ln.item_code)
        ct = _sub(it, f"{{{CAC}}}ClassifiedTaxCategory")
        _sub(ct, f"{{{CBC}}}ID", "S")
        _sub(ct, f"{{{CBC}}}Percent", str(ln.vat_rate))
        _sub(_sub(ct, f"{{{CAC}}}TaxScheme"), f"{{{CBC}}}ID", "VAT")
        _sub(_sub(el, f"{{{CAC}}}Price"), f"{{{CBC}}}PriceAmount", f"{ln.unit_price:.2f}", currencyID=cur)
    ET.register_namespace("", UBL_CN if credit else UBL_INV)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8")


# --------------------------------------------------------------------------- KSeF FA(3)
def _f(parent, tag, text=None, **attrs):
    return _sub(parent, f"{{{FA3}}}{tag}", text, **attrs)


def write_ksef(inv: Invoice, corrected_issue_date=None) -> bytes:
    root = ET.Element(f"{{{FA3}}}Faktura")
    h = _f(root, "Naglowek")
    _f(h, "KodFormularza", "FA", kodSystemowy="FA (3)", wersjaSchemy="1-0E")
    _f(h, "WariantFormularza", "3")
    _f(h, "DataWytworzeniaFa", f"{inv.issue_date.isoformat()}T09:30:00Z")
    _f(h, "SystemInfo", "fictional-erp 4.2")
    for tag, party in (("Podmiot1", inv.seller), ("Podmiot2", inv.buyer)):
        p = _f(root, tag)
        di = _f(p, "DaneIdentyfikacyjne")
        _f(di, "NIP", party.vat_id)
        _f(di, "Nazwa", party.name)
        a = _f(p, "Adres")
        _f(a, "KodKraju", "PL")
        _f(a, "AdresL1", "ul. Przemysłowa 7, 00-950 Warszawa")
        if tag == "Podmiot2":
            _f(p, "JST", "2")
            _f(p, "GV", "2")
    fa = _f(root, "Fa")
    _f(fa, "KodWaluty", inv.currency)
    _f(fa, "P_1", inv.issue_date.isoformat())
    _f(fa, "P_2", inv.number)
    rates = {c.rate: c for c in inv.vat}
    for suffix, rate in (("1", Decimal("23")), ("2", Decimal("8")), ("3", Decimal("5"))):
        if rate in rates:  # signed: KOR holds the differences
            _f(fa, f"P_13_{suffix}", f"{rates[rate].taxable:.2f}")
            _f(fa, f"P_14_{suffix}", f"{rates[rate].tax:.2f}")
    _f(fa, "P_15", f"{inv.total_gross:.2f}")
    ad = _f(fa, "Adnotacje")
    for tag, val in (("P_16", "2"), ("P_17", "2"), ("P_18", "2"), ("P_18A", "2")):
        _f(ad, tag, val)
    _f(_f(ad, "Zwolnienie"), "P_19N", "1")
    _f(_f(ad, "NoweSrodkiTransportu"), "P_22N", "1")
    _f(ad, "P_23", "2")
    _f(_f(ad, "PMarzy"), "P_PMarzyN", "1")
    _f(fa, "RodzajFaktury", "KOR" if inv.kind == "correction" else "VAT")
    if inv.kind == "correction":
        _f(fa, "PrzyczynaKorekty", inv.correction_reason or "Korekta")
        _f(fa, "TypKorekty", "2")
        d = _f(fa, "DaneFaKorygowanej")
        _f(d, "DataWystFaKorygowanej", (corrected_issue_date or inv.issue_date).isoformat())
        _f(d, "NrFaKorygowanej", inv.corrects_number)
        _f(d, "NrKSeF", "1")
        _f(d, "NrKSeFFaKorygowanej", inv.corrects_id)
    for ln in inv.lines:
        w = _f(fa, "FaWiersz")
        _f(w, "NrWierszaFa", ln.line_no)
        _f(w, "P_7", ln.description)
        if ln.item_code:
            _f(w, "Indeks", ln.item_code)
        _f(w, "P_8A", "szt.")
        _f(w, "P_8B", _q(ln.qty))
        _f(w, "P_9A", f"{ln.unit_price:.2f}")
        _f(w, "P_11", _m(ln.net))
        _f(w, "P_12", str(ln.vat_rate))
        if inv.kind == "correction" and (ln.qty < 0 or ln.net < 0):
            _f(w, "StanPrzed", "1")
    if inv.po_ref:
        z = _f(_f(fa, "WarunkiTransakcji"), "Zamowienia")
        _f(z, "DataZamowienia", inv.issue_date.isoformat())
        _f(z, "NrZamowienia", inv.po_ref)
    ET.register_namespace("", FA3)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8")


# --------------------------------------------------------------------------- myDATA
VAT_CAT = {Decimal("24"): "1", Decimal("13"): "2", Decimal("6"): "3", Decimal("0"): "7"}


def _d(parent, tag, text=None):
    return _sub(parent, f"{{{MYD}}}{tag}", text)


def write_mydata(inv: Invoice, uid: str) -> bytes:
    root = ET.Element(f"{{{MYD}}}RequestedDoc")
    i = _d(_d(root, "invoicesDoc"), "invoice")
    _d(i, "uid", uid)
    _d(i, "mark", inv.register_id)
    for tag, party in (("issuer", inv.seller), ("counterpart", inv.buyer)):
        p = _d(i, tag)
        _d(p, "vatNumber", party.vat_id)
        _d(p, "country", "GR")
        _d(p, "branch", "0")
    h = _d(i, "invoiceHeader")
    series, _, aa = inv.number.partition("-")
    _d(h, "series", series)
    _d(h, "aa", aa)
    _d(h, "issueDate", inv.issue_date.isoformat())
    _d(h, "invoiceType", "5.1" if inv.kind == "credit" else "1.1")
    _d(h, "currency", inv.currency)
    if inv.corrects_id:
        _d(h, "correlatedInvoices", inv.corrects_id)
    pm = _d(_d(i, "paymentMethods"), "paymentMethodDetails")
    _d(pm, "type", "5")
    _d(pm, "amount", _m(inv.total_gross))
    for ln in inv.lines:
        d = _d(i, "invoiceDetails")
        _d(d, "lineNumber", ln.line_no)
        _d(d, "itemDescr", ln.description)
        _d(d, "quantity", _q(ln.qty))
        _d(d, "measurementUnit", "1")
        _d(d, "netValue", _m(ln.net))
        _d(d, "vatCategory", VAT_CAT[ln.vat_rate])
        _d(d, "vatAmount", _m(ln.vat_amount))
    s = _d(i, "invoiceSummary")
    _d(s, "totalNetValue", _m(inv.total_net))
    _d(s, "totalVatAmount", _m(inv.total_vat))
    for tag in ("totalWithheldAmount", "totalFeesAmount", "totalStampDutyAmount",
                "totalOtherTaxesAmount", "totalDeductionsAmount"):
        _d(s, tag, "0.00")
    _d(s, "totalGrossValue", _m(inv.total_gross))
    ET.register_namespace("", MYD)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8")

