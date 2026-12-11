"""KSeF logical structure FA(3) (namespace http://crd.gov.pl/wzor/2025/06/25/13775/).

Correction model: RodzajFaktury=KOR with DaneFaKorygowanej pointing at the corrected
invoice's KSeF number. Line rows marked StanPrzed=1 are the state *before* correction;
the canonical lines are 'after rows' plus negated 'before rows', so they sum to the delta.
P_13_x / P_14_x / P_15 on a KOR already hold the differences.

VAT rate buckets in FA(3): P_13_1/P_14_1 basic rate (23%), P_13_2/P_14_2 first reduced
rate (8%), P_13_3/P_14_3 second reduced rate (5%).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..model import Invoice, Line, Party, VatCategory

FA3 = "http://crd.gov.pl/wzor/2025/06/25/13775/"
NS = {"fa": FA3}
RATE_FIELDS = [("1", Decimal("23")), ("2", Decimal("8")), ("3", Decimal("5"))]


def _t(el, path, default=None):
    x = el.find(path, NS)
    return x.text.strip() if x is not None and x.text else default


def _party(el) -> Party:
    return Party(
        name=_t(el, "fa:DaneIdentyfikacyjne/fa:Nazwa", ""),
        vat_id=_t(el, "fa:DaneIdentyfikacyjne/fa:NIP", ""),
        country=_t(el, "fa:Adres/fa:KodKraju", "PL"),
    )


def parse(root) -> Invoice:
    fa = root.find("fa:Fa", NS)
    kind = {"VAT": "invoice", "KOR": "correction"}.get(_t(fa, "fa:RodzajFaktury"), "invoice")
    lines = []
    for w in fa.findall("fa:FaWiersz", NS):
        before = _t(w, "fa:StanPrzed") == "1"
        s = Decimal(-1) if before else Decimal(1)
        lines.append(Line(
            line_no=int(_t(w, "fa:NrWierszaFa")),
            item_code=_t(w, "fa:Indeks"),
            description=_t(w, "fa:P_7", ""),
            qty=s * Decimal(_t(w, "fa:P_8B", "0")),
            unit_price=Decimal(_t(w, "fa:P_9A", "0")),
            net=s * Decimal(_t(w, "fa:P_11", "0")),
            vat_rate=Decimal(_t(w, "fa:P_12", "0")),
        ))
    vat = []
    for suffix, rate in RATE_FIELDS:
        taxable = _t(fa, f"fa:P_13_{suffix}")
        if taxable is not None:
            vat.append(VatCategory(rate, Decimal(taxable), Decimal(_t(fa, f"fa:P_14_{suffix}", "0"))))
    net = sum((c.taxable for c in vat), Decimal(0))
    tax = sum((c.tax for c in vat), Decimal(0))
    kor = fa.find("fa:DaneFaKorygowanej", NS)
    return Invoice(
        source="ksef-fa3",
        register_id="",
        country="PL",
        number=_t(fa, "fa:P_2"),
        issue_date=date.fromisoformat(_t(fa, "fa:P_1")),
        kind=kind,
        currency=_t(fa, "fa:KodWaluty", "PLN"),
        seller=_party(root.find("fa:Podmiot1", NS)),
        buyer=_party(root.find("fa:Podmiot2", NS)),
        lines=lines,
        vat=vat,
        total_net=net,
        total_vat=tax,
        total_gross=Decimal(_t(fa, "fa:P_15")),
        po_ref=_t(fa, "fa:WarunkiTransakcji/fa:Zamowienia/fa:NrZamowienia"),
        corrects_id=_t(kor, "fa:NrKSeFFaKorygowanej") if kor is not None else None,
        corrects_number=_t(kor, "fa:NrFaKorygowanej") if kor is not None else None,
        correction_reason=_t(fa, "fa:PrzyczynaKorekty"),
    )
