"""VAT ID normalisation and national check-digit rules (RO CIF, PL NIP, GR AFM)."""
from __future__ import annotations

import random
import re

PREFIXES = ("RO", "PL", "EL", "GR")


def normalize(vat: str | None) -> str:
    """'RO 1234-567', 'ro1234567' and '1234567' all become '1234567'."""
    s = re.sub(r"[^A-Za-z0-9]", "", vat or "").upper()
    if len(s) > 2 and s[:2] in PREFIXES and s[2:].isdigit():
        s = s[2:]
    return s


def ro_valid(cif: str) -> bool:
    """Romanian CIF: 2-10 digits, control key 753217532, (sum*10) mod 11, 10 -> 0."""
    if not cif.isdigit() or not 2 <= len(cif) <= 10:
        return False
    body = cif[:-1].zfill(9)
    s = sum(int(a) * int(b) for a, b in zip(body, "753217532"))
    c = s * 10 % 11
    return (0 if c == 10 else c) == int(cif[-1])


def pl_valid(nip: str) -> bool:
    """Polish NIP: 10 digits, weights 6 5 7 2 3 4 5 6 7, mod 11 (10 is never valid)."""
    if not nip.isdigit() or len(nip) != 10:
        return False
    s = sum(int(d) * w for d, w in zip(nip, (6, 5, 7, 2, 3, 4, 5, 6, 7))) % 11
    return s != 10 and s == int(nip[9])


def gr_valid(afm: str) -> bool:
    """Greek AFM: 9 digits, sum d_i * 2^(8-i), mod 11 mod 10."""
    if not afm.isdigit() or len(afm) != 9 or afm == "000000000":
        return False
    s = sum(int(afm[i]) * 2 ** (8 - i) for i in range(8))
    return (s % 11) % 10 == int(afm[8])


def valid(country: str, vat: str) -> bool:
    v = normalize(vat)
    return {"RO": ro_valid, "PL": pl_valid, "GR": gr_valid}[country](v)


def make(country: str, rng: random.Random) -> str:
    """Generate a fictional but check-digit-valid ID (digits only, no prefix)."""
    while True:
        if country == "RO":
            body = str(rng.randint(10_000_000, 49_999_999))
            for d in "0123456789":
                if ro_valid(body + d):
                    return body + d
        elif country == "PL":
            body = str(rng.randint(100_000_000, 999_999_999))
            for d in "0123456789":
                if pl_valid(body + d):
                    return body + d
        else:
            body = str(rng.randint(80_000_000, 99_999_999))
            for d in "0123456789":
                if gr_valid(body + d):
                    return body + d
