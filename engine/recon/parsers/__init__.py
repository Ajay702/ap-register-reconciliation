"""Parsers from the three national register formats into the canonical model."""
from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET

from ..model import Invoice
from . import ksef_fa3, mydata, ubl_ro


def parse_file(path: Path, register_id: str, received) -> Invoice:
    root = ET.parse(path).getroot()
    tag = root.tag
    if tag.endswith("}Invoice") or tag.endswith("}CreditNote"):
        inv = ubl_ro.parse(root)
    elif tag.endswith("}Faktura"):
        inv = ksef_fa3.parse(root)
    elif tag.endswith("}RequestedDoc") or tag.endswith("}InvoicesDoc"):
        inv = mydata.parse(root)
    else:
        raise ValueError(f"unknown register document root {tag} in {path}")
    if inv.source != "mydata":  # myDATA carries its MARK inside the document
        inv.register_id = register_id
    inv.received = received
    inv.file = path.name
    return inv
