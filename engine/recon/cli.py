"""Command line.

  python3 -m recon generate            # calibration month (Oct 2026) + held-out month (Nov 2026)
  python3 -m recon run DIR [--tau T]   # reconcile one month, write out/<month>/workbook.csv
  python3 -m recon evaluate [--check]  # calibrate on Oct, score Nov vs baseline, write the report
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import xml.dom.minidom
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from . import baseline
from .classify import FX_EUR
from .evaluate import CLASSES, align, bootstrap, calibrate, confusion, metrics, wilson
from .generator.gen import generate
from .loader import load_truth
from .pipeline import apply_gate, run, write_workbook

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "generated"
OUT = ROOT / "out"
REPORT = ROOT / "web" / "src" / "data" / "report.json"
CAL = ("2026-10", 2026, 10, 202610)
HELD = ("2026-11", 2026, 11, 202611)
BUDGET = 0.005  # false auto-clear budget
FLOOR = 0.50  # policy: a match resting on amount and number alone is never auto-cleared
TARGETS = dict(dup_recall=0.95, macro_f1_gain=0.25, false_clear_max=0.005, auto_clear_min=0.70)


def cmd_generate(_):
    for name, y, m, seed in (CAL, HELD):
        print(name, generate(DATA / name, y, m, seed))


def cmd_run(a):
    r = run(Path(a.dir), a.tau)
    out = OUT / Path(a.dir).name
    write_workbook(r, out)
    c = Counter(d.reason or "CLEAR" for d in r.decisions)
    print(f"{len(r.decisions)} items -> {out/'workbook.csv'}")
    for k, v in c.most_common():
        print(f"  {k:24s} {v}")


def _excerpt(path: Path, keep: list[str]) -> str:
    pretty = xml.dom.minidom.parse(str(path)).toprettyxml(indent="  ")
    lines = [ln for ln in pretty.splitlines() if ln.strip() and any(re.search(rf"<(\w+:)?{k}[ >]", ln) for k in keep)]
    return "\n".join(lines)


KEEP = {
    "ksef-fa3": ["P_1", "P_2", "RodzajFaktury", "P_7", "PrzyczynaKorekty", "NrFaKorygowanej", "NrKSeFFaKorygowanej",
                 "P_8B", "P_9A", "P_11", "StanPrzed", "P_15"],
    "ubl-ro": ["cbc:ID", "cbc:IssueDate", "cbc:InvoiceTypeCode", "cbc:CreditNoteTypeCode", "cbc:PayableAmount"],
    "mydata": ["mark", "series", "aa", "invoiceType", "correlatedInvoices", "totalGrossValue"],
}


def cmd_evaluate(a):
    t0 = time.time()
    for name, y, m, seed in (CAL, HELD):
        if not (DATA / name / "truth.jsonl").exists() or a.regenerate:
            generate(DATA / name, y, m, seed)

    # 1. calibrate the auto-clear threshold on October
    cal_run = run(DATA / CAL[0], tau=0.0)
    cal_truth = load_truth(DATA / CAL[0])
    cal_rows = align(cal_truth, cal_run.decisions)
    cand = [(t, d) for t, p, _, _, d in cal_rows if d is not None and d.action == "clear"]
    tau, curve = calibrate(cand, BUDGET, FLOOR)

    # 2. held-out November: engine with the frozen threshold, and the baseline
    held = run(DATA / HELD[0], tau=0.0)
    truth = load_truth(DATA / HELD[0])
    apply_gate(held.decisions, tau)
    write_workbook(held, OUT / HELD[0])
    eng_rows = align(truth, held.decisions)
    base_dec, base_matched = baseline.run(held.chains, held.month.ledger)
    base_rows = align(truth, base_dec)
    me, mb = metrics(eng_rows), metrics(base_rows)
    ce, cb = bootstrap(eng_rows), bootstrap(base_rows)
    robust = robustness(tau) if not a.quick else []

    checks = [
        dict(name="Duplicate and reissue recall", target=f">= {TARGETS['dup_recall']:.2f}",
             value=me["dup_recall"], ok=me["dup_recall"] >= TARGETS["dup_recall"]),
        dict(name="Macro-F1 gain over baseline", target=f">= +{TARGETS['macro_f1_gain']:.2f}",
             value=me["macro_f1"] - mb["macro_f1"], ok=me["macro_f1"] - mb["macro_f1"] >= TARGETS["macro_f1_gain"]),
        dict(name="False auto-clear rate", target=f"<= {TARGETS['false_clear_max']:.1%}",
             value=me["false_clear_rate"], ok=me["false_clear_rate"] <= TARGETS["false_clear_max"]),
        dict(name="Auto-clear rate of clean items", target=f">= {TARGETS['auto_clear_min']:.0%}",
             value=me["auto_clear_rate"], ok=me["auto_clear_rate"] >= TARGETS["auto_clear_min"]),
    ]

    report = build_report(held, truth, eng_rows, base_rows, base_matched, me, mb, ce, cb, tau, curve, checks, cal_run)
    report["robustness"] = robust
    if robust:
        print(f"robustness over {len(robust)} more seeds: macro-F1 {min(x['macro_f1'] for x in robust):.3f}-"
              f"{max(x['macro_f1'] for x in robust):.3f}, false auto-clear max {max(x['false_clear_rate'] for x in robust):.4f}, "
              f"dup recall min {min(x['dup_recall'] for x in robust):.3f}")
    copy_samples(report)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    (OUT / "metrics.json").write_text(json.dumps(dict(engine=me, baseline=mb, engine_ci=ce, baseline_ci=cb, tau=tau,
                                                      calibration=curve, checks=checks,
                                                      confusion_engine=confusion(eng_rows),
                                                      confusion_baseline=confusion(base_rows)), indent=1, default=str))

    print(f"auto-clear threshold (calibrated on {CAL[0]}): {tau:.2f}")
    print(f"held-out {HELD[0]}: {me['units']} items, {me['defects']} labelled defects")
    print(f"{'':28s}{'engine':>18s}{'baseline':>18s}")
    for k, lab in (("auto_clear_rate", "auto-clear rate (clean)"), ("false_clear_rate", "false auto-clear rate"),
                   ("macro_f1", "macro-F1 (9 classes)"), ("dup_recall", "duplicate/reissue recall"),
                   ("defects_escalated", "defects escalated (any)")):
        lo, hi = me.get(k + "_ci") or (me["auto_clear_ci"] if k == "auto_clear_rate" else ce[k])
        print(f"{lab:28s}{me[k]:>11.3f} [{lo:.3f},{hi:.3f}]{mb[k]:>8.3f}")
    print(f"{'overpayments caught (EUR)':28s}{me['overpay_caught_eur']:>18,.0f}{mb['overpay_caught_eur']:>18,.0f}"
          f"   of {me['overpay_at_risk_eur']:,.0f}")
    print(f"{'class':26s}{'support':>8s}{'P':>7s}{'R':>7s}{'F1':>7s}{'base F1':>9s}")
    for c in CLASSES:
        e, b = me["per_class"][c], mb["per_class"][c]
        print(f"{c:26s}{e['support']:>8d}{e['precision']:>7.2f}{e['recall']:>7.2f}{e['f1']:>7.2f}{b['f1']:>9.2f}")
    for ch in checks:
        print(f"[{'PASS' if ch['ok'] else 'FAIL'}] {ch['name']}: {ch['value']:.4f} (target {ch['target']})")
    print(f"report -> {REPORT.relative_to(ROOT)}  ({time.time() - t0:.1f}s)")
    if a.check and not all(ch["ok"] for ch in checks):
        sys.exit(1)


def copy_samples(report: dict):
    """Keep a few generated register files in the repo (data/generated is not committed)."""
    import shutil
    dst = ROOT / "data" / "samples"
    if dst.exists():
        shutil.rmtree(dst)
    src = DATA / HELD[0] / "register"
    files = {f"PL/{d['ksef']}.xml": f"ksef-chain-{d['role']}.xml" for d in report["drilldown"]["documents"]}
    for p in report["evidence"]:
        for i, d in enumerate(p.get("documents", [])):
            files.setdefault(d["file"], f"{p['reason'].lower()}-{d['file'].split('/')[0].lower()}-{i + 1}.xml")
    for rel, name in files.items():
        (dst / rel.split("/")[0]).mkdir(parents=True, exist_ok=True)
        shutil.copy(src / rel, dst / rel.split("/")[0] / name)


ROBUST_SEEDS = [11, 23, 37, 41, 53, 67, 79, 83, 97, 101]


def robustness(tau: float) -> list[dict]:
    """Same frozen threshold on 10 further generated Novembers: how much do results move?"""
    import shutil
    import tempfile
    out = []
    tmp = Path(tempfile.mkdtemp(prefix="recon-robust-"))
    for seed in ROBUST_SEEDS:
        d = tmp / f"seed-{seed}"
        generate(d, 2026, 11, seed)
        r = run(d, tau=0.0)
        apply_gate(r.decisions, tau)
        rows = align(load_truth(d), r.decisions)
        mx = metrics(rows)
        bdec, _ = baseline.run(r.chains, r.month.ledger)
        bx = metrics(align(load_truth(d), bdec))
        out.append(dict(seed=seed, units=mx["units"], defects=mx["defects"], macro_f1=mx["macro_f1"],
                        baseline_macro_f1=bx["macro_f1"], dup_recall=mx["dup_recall"],
                        auto_clear_rate=mx["auto_clear_rate"], false_clear_rate=mx["false_clear_rate"],
                        false_clears=mx["false_clears"], errors=sum(("CLEAR" if t == "CLEAN" else t) != p for t, p, *_ in rows)))
        shutil.rmtree(d)
    shutil.rmtree(tmp, ignore_errors=True)
    return out


def build_report(held, truth, eng_rows, base_rows, base_matched, me, mb, ce, cb, tau, curve, checks, cal_run):
    tmap = {t["unit"]: t for t in truth}
    dec = {d.unit: d for d in held.decisions}
    chains = {c.unit: c for c in held.chains}
    folder = DATA / HELD[0] / "register"
    m = held.month

    # dataset
    kinds = Counter((i.country, i.kind) for i in m.invoices)
    defects = Counter(t["defect"] for t in truth)
    dataset = dict(
        month="November 2026", calibration_month="October 2026",
        register={cc: dict(documents=sum(v for (c, _), v in kinds.items() if c == cc),
                           corrections=sum(v for (c, k), v in kinds.items() if c == cc and k != "invoice"))
                  for cc in ("RO", "PL", "GR")},
        register_total=len(m.invoices), ledger_rows=len(m.ledger), po_lines=len(m.po_lines),
        receipts=len({r.receipt_id for r in m.receipts}), units=me["units"], defects=me["defects"],
        injected=[dict(defect=k, count=v, label=next(t["label"] for t in truth if t["defect"] == k))
                  for k, v in sorted(defects.items(), key=lambda kv: -kv[1])],
        fx=dict((k, str(v)) for k, v in FX_EUR.items()),
    )

    # drill-down: a KSeF correction-to-zero-and-reissue chain
    base_doc = {reg: eid for eid, reg in base_matched.items()}
    # prefer a chain where the baseline really pays both the original and the reissue
    pl = [u for u, t in tmap.items() if t["label"] == "DUPLICATE_REISSUE" and t["country"] == "PL"
          and dec.get(u) and dec[u].reason == "DUPLICATE_REISSUE"]
    pl.sort(key=lambda u: not (chains[u].root.register_id in base_doc and chains[u].reissue is not None
                               and chains[u].reissue.register_id in base_doc))
    pick = pl[0]
    c = chains[pick]
    docs = c.docs + ([c.reissue] if c.reissue else [])
    drill = dict(
        unit=pick, supplier=dec[pick].evidence["supplier"],
        documents=[dict(role=("original" if d is c.root else "reissue" if d is c.reissue else "correction"),
                        number=d.number, ksef=d.register_id, kind=d.kind, date=str(d.issue_date),
                        gross=f"{d.total_gross:.2f}", reason=d.correction_reason,
                        xml=_excerpt(folder / "PL" / d.file, KEEP["ksef-fa3"]),
                        ledger=(lambda p: dict(entry=p.entry.entry_id, number=p.entry.number, gross=f"{p.entry.gross:.2f}",
                                               date=str(p.entry.doc_date)) if p else None)(held.lm.by_doc.get(d.register_id)),
                        baseline=("cleared for payment against " + base_doc[d.register_id]) if d.register_id in base_doc
                        else "no exact ledger key: sent to the 'missing in ledger' queue")
                   for d in docs],
        engine=dec[pick].evidence,
        baseline_payable=f"{sum(d.total_gross for d in docs if d.register_id in base_doc and d.total_gross > 0):.2f}",
        engine_payable=f"{(c.reissue.total_gross if c.reissue else 0):.2f}",
        currency="PLN",
    )

    # one evidence pack per reason code (correct predictions only), varied countries
    prefer = dict(DUPLICATE_RESUBMISSION="RO", DUPLICATE_REISSUE="GR", CREDIT_NOT_BOOKED="RO", PRICE_VARIANCE="GR",
                  QTY_SHORT="PL", BUYER_VATID_WRONG="PL", ROUNDING="GR", MISSING_IN_LEDGER="PL",
                  NOT_IN_REGISTER="RO", LOW_CONFIDENCE="GR")
    packs = []
    for reason in CLASSES + ["LOW_CONFIDENCE"]:
        cands = [(t, d) for t, p, _, row, d in eng_rows if p == reason and d is not None and (t == reason or reason == "LOW_CONFIDENCE")]
        # a representative case: preferred country, then a material amount (or, for the gate, a near miss)
        cands.sort(key=lambda x: (x[1].country != prefer[reason],
                                  -x[1].score if reason == "LOW_CONFIDENCE" else -x[1].amount_eur, x[1].unit))
        if cands:
            d = cands[0][1]
            packs.append(dict(d.evidence, reason=reason, unit=d.unit, country=d.country, amount_eur=d.amount_eur))
    cleared = next((d for d in held.decisions if d.action == "clear" and tmap.get(d.unit, {}).get("defect") == "zero_reissue_booked"), None)

    # misses: every held-out unit where the engine's call differs from the label, with a diagnosed cause
    copy_of = {f"reg:{t['dup_of']}": u for u, t in tmap.items() if t.get("dup_of")}

    def why(row, p) -> str:
        u, t = row["unit"], row.get("label")
        if row.get("defect") == "ledger_double_booking" and p == "CLEAR":
            return (f"A second ledger booking of {row['note'].replace('second booking of ', '')} was paired with a "
                    f"different register document of the same supplier and amount, so the double booking went unflagged.")
        pair = None
        if t == "DUPLICATE_RESUBMISSION" and row.get("dup_of"):
            pair = (chains.get(f"reg:{row['dup_of']}"), chains.get(u))
        elif t == "CLEAN" and p == "DUPLICATE_RESUBMISSION" and u in copy_of:
            pair = (chains.get(u), chains.get(copy_of[u]))
        if pair and all(pair):
            o, c = pair
            if o.root.received == c.root.received and o.root.issue_date == c.root.issue_date:
                return (f"Original {o.root.number} and copy {c.root.number} were issued and uploaded on the same day. The "
                        f"register export carries no time, so the engine gave the goods receipt to the copy and "
                        f"called the original the duplicate.")
            from .identity import name_similarity
            sims = [name_similarity(a.description, b.description) for a, b in
                    zip(sorted(o.effective_lines(), key=lambda e: e.qty), sorted(c.effective_lines(), key=lambda e: e.qty))]
            if sims and min(sims) < 0.75:
                return (f"The copy {c.root.number} came back with edited line text; similarity {min(sims):.2f} fell under "
                        f"the 0.75 threshold, so it was escalated for having no goods receipt instead of as a duplicate.")
            gap = (c.root.issue_date - o.root.issue_date).days
            if gap > 21:
                return f"The copy was issued {gap} days after the original, outside the 21-day duplicate window."
        return row.get("note") or ""

    misses = []
    for t, p, r, row, d in eng_rows:
        tl = "CLEAR" if t == "CLEAN" else t
        if tl != p:
            misses.append(dict(unit=row["unit"], truth=t, predicted=p, defect=row.get("defect"), note=row.get("note", ""),
                               country=row.get("country", d.country if d else ""),
                               standing_order=bool(row.get("standing_order")), why=why(row, p),
                               score=round(d.score, 3) if d else None,
                               engine_said=d.evidence.get("headline", "") if d else "matched to a register document",
                               kind=("false auto-clear" if p == "CLEAR" else "false escalation" if t == "CLEAN"
                                     else "wrong reason")))
    order = {"false auto-clear": 0, "wrong reason": 1, "false escalation": 2}
    misses.sort(key=lambda x: (order[x["kind"]], x["truth"], x["predicted"]))

    def side(mx, cx):
        return dict(auto_clear_rate=mx["auto_clear_rate"], auto_clear_ci=mx["auto_clear_ci"],
                    false_clear_rate=mx["false_clear_rate"], false_clear_ci=mx["false_clear_ci"],
                    false_clears=mx["false_clears"], cleared=mx["cleared"], escalated=mx["escalated"],
                    macro_f1=mx["macro_f1"], macro_f1_ci=cx["macro_f1"], dup_recall=mx["dup_recall"],
                    dup_recall_ci=mx["dup_recall_ci"], defects_escalated=mx["defects_escalated"],
                    defects_escalated_ci=mx["defects_escalated_ci"], overpay_caught_eur=mx["overpay_caught_eur"],
                    overpay_caught_ci=cx["overpay_caught_eur"], overpay_at_risk_eur=mx["overpay_at_risk_eur"])

    per_class = [dict(reason=c, support=me["per_class"][c]["support"],
                      engine=dict(**{k: me["per_class"][c][k] for k in ("precision", "recall", "f1", "recall_ci", "precision_ci")},
                                  f1_ci=ce["per_class"][c]["f1"]),
                      baseline=dict(**{k: mb["per_class"][c][k] for k in ("precision", "recall", "f1")},
                                    f1_ci=cb["per_class"][c]["f1"]))
                 for c in CLASSES]
    return dict(dataset=dataset, tau=tau, budget=BUDGET, floor=FLOOR,
                calibration=[x for x in curve if x["tau"] in (0.0, 0.25, 0.5, 0.6, 0.7, 0.8, 0.9)],
                engine=side(me, ce), baseline=side(mb, cb), per_class=per_class, checks=checks,
                drilldown=drill, evidence=packs, cleared_example=dict(cleared.evidence, unit=cleared.unit) if cleared else None,
                misses=misses[:40], misses_total=len(misses),
                miss_counts=dict(Counter(x["kind"] for x in misses)))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="recon")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("generate").set_defaults(fn=cmd_generate)
    r = sub.add_parser("run")
    r.add_argument("dir")
    r.add_argument("--tau", type=float, default=FLOOR)
    r.set_defaults(fn=cmd_run)
    e = sub.add_parser("evaluate")
    e.add_argument("--check", action="store_true", help="exit 1 if a target is missed")
    e.add_argument("--regenerate", action="store_true")
    e.add_argument("--quick", action="store_true", help="skip the 10-seed robustness run")
    e.set_defaults(fn=cmd_evaluate)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
