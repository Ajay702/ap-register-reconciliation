"""End-to-end run over one month: parse -> chains -> ledger match -> 3-way -> classify -> gate."""
from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from . import vatid
from .chains import Chain, resolve
from .classify import Classifier
from .identity import Resolver
from .loader import Month, load
from .match_ledger import LedgerMatch, match as match_ledger
from .model import Decision
from .threeway import build_deliveries, match as match_threeway


@dataclass
class Run:
    month: Month
    chains: list[Chain]
    lm: LedgerMatch
    tw: dict
    decisions: list[Decision]


def run(month_dir: Path, tau: float = 0.0) -> Run:
    m = load(month_dir)
    chains = resolve(m.invoices)
    resolver = Resolver(m.vendors)
    lm = match_ledger(m.invoices, m.ledger, resolver, m.companies)
    deliveries = build_deliveries(m.receipts, m.po_lines)
    group_of = {c.code: c.group for c in m.companies}
    tw = match_threeway(chains, deliveries, m.po_lines, group_of)
    cl = Classifier(chains, lm, tw, deliveries, m.companies, m.vendors, m.ledger)
    decisions = [cl.decide(c) for c in chains]
    by_seller: dict = {}
    for i in m.invoices:
        by_seller.setdefault(vatid.normalize(i.seller.vat_id), []).append(i)
    decisions += [cl.decide_orphan(e, by_seller) for e in m.ledger if e.entry_id not in lm.by_entry]
    apply_gate(decisions, tau)
    return Run(m, chains, lm, tw, decisions)


def apply_gate(decisions: list[Decision], tau: float):
    """Auto-clear only when no rule fired AND the match confidence reaches tau."""
    for d in decisions:
        if d.action == "clear" and d.score < tau:
            d.action, d.reason = "escalate", "LOW_CONFIDENCE"
            d.evidence = dict(d.evidence, headline=f"Matched, but confidence {d.score:.2f} is below the "
                                                   f"auto-clear threshold {tau:.2f}",
                              decision="Confirm the match by hand", owner="AP clerk",
                              rule="Auto-clear gate", tolerance=f"confidence >= {tau:.2f}")


def write_workbook(r: Run, out: Path):
    """Reconciliation workbook: one row per decision (CSV) plus full evidence (JSONL)."""
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "workbook.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["unit", "country", "action", "reason", "score", "owner", "amount_at_risk_eur", "documents",
                    "ledger_entries", "headline", "decision_needed"])
        for d in r.decisions:
            ev = d.evidence
            w.writerow([d.unit, d.country, d.action, d.reason or "", f"{d.score:.3f}", ev.get("owner", ""),
                        f"{d.amount_eur:.2f}", " ".join(x["number"] for x in ev.get("documents", [])),
                        " ".join(d.ledger), ev.get("headline", ""), ev.get("decision", "")])
    with open(out / "decisions.jsonl", "w") as f:
        for d in r.decisions:
            f.write(json.dumps(asdict(d), ensure_ascii=False, default=str) + "\n")
