"""Load one month of AP data (register XML + CSVs) into canonical objects."""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from .model import Company, Invoice, LedgerEntry, POLine, ReceiptRow, Vendor
from .parsers import parse_file


@dataclass
class Month:
    companies: list[Company]
    vendors: list[Vendor]
    invoices: list[Invoice]
    ledger: list[LedgerEntry]
    po_lines: list[POLine]
    receipts: list[ReceiptRow]


def _rows(path: Path):
    with open(path, newline="") as f:
        yield from csv.DictReader(f)


def load(d: Path) -> Month:
    d = Path(d)
    companies = [Company(**c) for c in json.loads((d / "companies.json").read_text())]
    vendors = [Vendor(r["vat"], r["name"], r["country"], r["po_required"] == "1") for r in _rows(d / "vendors.csv")]
    invoices = [parse_file(d / "register" / r["file"], r["register_id"], date.fromisoformat(r["received"]))
                for r in _rows(d / "register" / "manifest.csv")]
    ledger = [LedgerEntry(r["entry_id"], r["company"], r["supplier_name"], r["supplier_vat"], r["number"],
                          date.fromisoformat(r["doc_date"]), Decimal(r["net"]), Decimal(r["vat"]),
                          Decimal(r["gross"]), r["currency"], r["po"], r["kind"]) for r in _rows(d / "ledger.csv")]
    po_lines = [POLine(r["po"], r["company"], r["supplier_vat"], date.fromisoformat(r["po_date"]), int(r["line_no"]),
                       r["item_code"], r["description"], Decimal(r["qty"]), Decimal(r["unit_price"]),
                       Decimal(r["vat_rate"])) for r in _rows(d / "po_lines.csv")]
    receipts = [ReceiptRow(r["receipt_id"], r["po"], int(r["line_no"]), Decimal(r["qty"]),
                           date.fromisoformat(r["date"]), r["kind"]) for r in _rows(d / "receipts.csv")]
    return Month(companies, vendors, invoices, ledger, po_lines, receipts)


def load_truth(d: Path) -> list[dict]:
    with open(Path(d) / "truth.jsonl") as f:
        return [json.loads(x) for x in f if x.strip()]
