"""Canonical, EN 16931-shaped invoice model shared by all three register formats.

Sign convention: every amount is the effect on the buyer's payable. Invoices are
positive; credit notes and corrections carry negative quantities and amounts, so a
correction chain can be resolved by plain summation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
ZERO = Decimal("0")


def r2(x) -> Decimal:
    """Round to cents, half away from zero (the rounding RO/PL/GR rules assume)."""
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Party:
    name: str
    vat_id: str
    country: str


@dataclass
class Line:
    line_no: int
    item_code: str | None
    description: str
    qty: Decimal
    unit_price: Decimal
    net: Decimal
    vat_rate: Decimal
    vat_amount: Decimal | None = None  # only formats with per-line VAT (myDATA)


@dataclass
class VatCategory:
    rate: Decimal
    taxable: Decimal
    tax: Decimal


@dataclass
class Invoice:
    source: str  # ubl-ro | ksef-fa3 | mydata
    register_id: str  # ANAF upload index, KSeF number or myDATA MARK
    country: str
    number: str
    issue_date: date
    kind: str  # invoice | credit | correction
    currency: str
    seller: Party
    buyer: Party
    lines: list[Line]
    vat: list[VatCategory]
    total_net: Decimal
    total_vat: Decimal
    total_gross: Decimal
    po_ref: str | None = None
    corrects_id: str | None = None  # register id of the corrected document (KSeF no., MARK)
    corrects_number: str | None = None  # invoice number of the corrected document (UBL)
    received: date | None = None
    file: str = ""
    correction_reason: str | None = None

    @property
    def is_correction(self) -> bool:
        return self.kind in ("credit", "correction")


@dataclass
class LedgerEntry:
    entry_id: str
    company: str
    supplier_name: str
    supplier_vat: str
    number: str
    doc_date: date
    net: Decimal
    vat: Decimal
    gross: Decimal
    currency: str
    po: str
    kind: str


@dataclass
class POLine:
    po: str
    company: str
    supplier_vat: str
    po_date: date
    line_no: int
    item_code: str
    description: str
    qty: Decimal
    unit_price: Decimal
    vat_rate: Decimal


@dataclass
class ReceiptRow:
    receipt_id: str
    po: str
    line_no: int
    qty: Decimal
    rdate: date
    kind: str  # receipt | return


@dataclass
class Vendor:
    vat: str
    name: str
    country: str
    po_required: bool


@dataclass
class Company:
    code: str
    name: str
    vat: str
    country: str
    currency: str
    group: str


@dataclass
class Decision:
    unit: str  # reg:<root register id> | gl:<ledger entry id>
    action: str  # clear | escalate
    reason: str | None
    score: float
    country: str
    docs: list[str] = field(default_factory=list)
    ledger: list[str] = field(default_factory=list)
    evidence: dict = field(default_factory=dict)
    amount_eur: float = 0.0
