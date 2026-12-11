"""Supplier identity: name folding, Greek transliteration, fuzzy similarity, and a
resolver that maps a typed ledger supplier (name and maybe VAT ID) to the vendor master.

Every resolution returns a confidence and the reason, so a cleared match can show
*why* 'SC STEFANESCU AMBALAJE S.R.L.' is the same supplier as 'Ștefănescu Ambalaje SRL'.
"""
from __future__ import annotations

import re
import unicodedata

from . import vatid
from .model import Vendor

# ELOT 743-style Greek to Latin. Ledgers in Greece mix Greek and several Latin spellings,
# so the resolver folds both sides through this map and then compares fuzzily.
_GR_DIGRAPHS = {"ου": "ou", "αι": "ai", "ει": "ei", "οι": "oi", "μπ": "b", "ντ": "d", "γκ": "g"}
_GR = dict(zip("αβγδεζηθικλμνξοπρσςτυφχψω",
               ["a", "v", "g", "d", "e", "z", "i", "th", "i", "k", "l", "m", "n", "x", "o", "p",
                "r", "s", "s", "t", "y", "f", "ch", "ps", "o"]))

# Legal-form tokens that carry no identity (after dots are removed).
LEGAL_FORMS = {
    "srl", "sa", "sc", "snc", "pfa", "ii",  # RO
    "sp", "z", "oo", "zoo", "spzoo", "spj", "spk", "phu", "fhu", "ppuh",  # PL
    "ae", "epe", "ike", "oe", "ee", "mike",  # GR (after transliteration)
    "ltd", "gmbh", "sro", "co",
}


def translit_greek(s: str) -> str:
    s = s.lower()
    for k, v in _GR_DIGRAPHS.items():
        s = s.replace(k, v)
    return "".join(_GR.get(ch, ch) for ch in s)


def fold(s: str) -> str:
    """Lower-case, strip accents and diacritics (ș ț ł ż ά), transliterate Greek."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("ł", "l").replace("Ł", "L")
    return translit_greek(s)


def name_tokens(name: str) -> list[str]:
    s = fold(name)
    s = s.replace(".", "")  # S.R.L. -> srl, Α.Ε. -> ae, Sp. z o.o. -> sp z oo
    toks = re.findall(r"[a-z0-9]+", s)
    return [t for t in toks if t not in LEGAL_FORMS]


def _trigrams(s: str) -> set[str]:
    s = f"  {s} "
    return {s[i:i + 3] for i in range(len(s) - 2)}


def name_similarity(a: str, b: str) -> float:
    """Max of token Jaccard and character-trigram Jaccard on folded names."""
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return 0.0
    tok = len(set(ta) & set(tb)) / len(set(ta) | set(tb))
    ga, gb = _trigrams(" ".join(ta)), _trigrams(" ".join(tb))
    tri = len(ga & gb) / len(ga | gb)
    return max(tok, tri)


class Resolver:
    """Maps a ledger supplier (typed name + optional VAT) to a vendor master record."""

    def __init__(self, vendors: list[Vendor]):
        self.by_vat = {vatid.normalize(v.vat): v for v in vendors}
        self.vendors = vendors

    def resolve(self, name: str, vat: str, country: str) -> tuple[str | None, float, str]:
        v = vatid.normalize(vat)
        if v and v in self.by_vat:
            return v, 1.0, "VAT ID matches vendor master"
        cands = [(name_similarity(name, x.name), x) for x in self.vendors if x.country == country]
        cands.sort(key=lambda t: -t[0])
        if not cands:
            return None, 0.0, "no vendor in country"
        best, second = cands[0][0], (cands[1][0] if len(cands) > 1 else 0.0)
        if best >= 0.5 and best - second >= 0.1:
            # Confidence is bounded below 1: a name match is weaker evidence than a VAT ID.
            conf = round(min(0.95, 0.55 + 0.4 * best), 3)
            why = f"name match {best:.2f} (next best {second:.2f})"
            if v:
                why += f"; typed VAT {vat!r} not in vendor master"
                conf = round(conf * 0.85, 3)
            return vatid.normalize(cands[0][1].vat), conf, why
        return None, 0.0, f"no confident name match (best {best:.2f})"
