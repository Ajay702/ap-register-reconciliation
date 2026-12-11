"""Scoring against the generator's labels: per-class P/R/F1, auto-clear and false
auto-clear rates, duplicate recall and the money at risk that was caught.

Unit universe: every register chain and every ledger row that is either labelled
NOT_IN_REGISTER or left unmatched by a system. An unmatched ledger row that the truth
says belongs to a booked document is a false escalation (truth CLEAN).
A double booking and the booking it copies are interchangeable: flagging either counts.

Uncertainty: Wilson 95% intervals for proportions (recall, precision, auto-clear and
false auto-clear rates), which stay honest when errors are rare; percentile bootstrap
over units (1,000 resamples, fixed seed) for F1, macro-F1 and money.
"""
from __future__ import annotations

import math
import random
from collections import Counter

from .model import Decision

CLASSES = ["DUPLICATE_RESUBMISSION", "DUPLICATE_REISSUE", "CREDIT_NOT_BOOKED", "PRICE_VARIANCE", "QTY_SHORT",
           "BUYER_VATID_WRONG", "ROUNDING", "MISSING_IN_LEDGER", "NOT_IN_REGISTER"]
DUP = {"DUPLICATE_RESUBMISSION", "DUPLICATE_REISSUE"}
OVERPAY = {"DUPLICATE_RESUBMISSION", "DUPLICATE_REISSUE", "CREDIT_NOT_BOOKED"}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, c - h), min(1.0, c + h)


def align(truth: list[dict], decisions: list[Decision]) -> list[tuple[str, str, float, dict, Decision | None]]:
    """Return (truth label, predicted label, risk_eur, truth row, decision) per unit.
    Predicted label is 'CLEAR' or the reason code (LOW_CONFIDENCE included)."""
    pred = {d.unit: d for d in decisions}
    for t in truth:  # double booking <-> original booking
        if t.get("twin") and t["unit"] not in pred and f"gl:{t['twin']}" in pred:
            pred[t["unit"]] = pred.pop(f"gl:{t['twin']}")
    rows = []
    seen = set()
    for t in truth:
        d = pred.get(t["unit"])
        p = "CLEAR" if d is None or d.action == "clear" else d.reason
        rows.append((t["label"], p, t.get("risk_eur", 0.0), t, d))
        seen.add(t["unit"])
    for u, d in pred.items():
        if u not in seen:  # unmatched ledger row that really belongs to a booked document
            rows.append(("CLEAN", "CLEAR" if d.action == "clear" else d.reason, 0.0,
                         dict(unit=u, label="CLEAN", defect="booked_entry_left_unmatched", note=""), d))
    return rows


def metrics(rows) -> dict:
    n_clean = sum(t == "CLEAN" for t, *_ in rows)
    cleared = [(t, p) for t, p, *_ in rows if p == "CLEAR"]
    ac = sum(t == "CLEAN" for t, _ in cleared)
    fc = sum(t != "CLEAN" for t, _ in cleared)
    out = {"units": len(rows), "clean": n_clean, "defects": len(rows) - n_clean,
           "auto_clear_rate": ac / n_clean if n_clean else 0.0,
           "false_clear_rate": fc / len(cleared) if cleared else 0.0,
           "false_clears": fc, "cleared": len(cleared),
           "escalated": sum(p != "CLEAR" for _, p, *_ in rows)}
    per = {}
    for c in CLASSES:
        tp = sum(t == c and p == c for t, p, *_ in rows)
        fp = sum(t != c and p == c for t, p, *_ in rows)
        fn = sum(t == c and p != c for t, p, *_ in rows)
        pr = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * pr * rc / (pr + rc) if pr + rc else 0.0
        per[c] = dict(support=tp + fn, tp=tp, fp=fp, fn=fn, precision=pr, recall=rc, f1=f1)
    for c, v in per.items():  # Wilson intervals for the proportions
        v["recall_ci"] = list(wilson(v["tp"], v["tp"] + v["fn"]))
        v["precision_ci"] = list(wilson(v["tp"], v["tp"] + v["fp"]))
    out["per_class"] = per
    out["auto_clear_ci"] = list(wilson(ac, n_clean))
    out["false_clear_ci"] = list(wilson(fc, len(cleared)))
    out["macro_f1"] = sum(v["f1"] for v in per.values()) / len(CLASSES)
    dup = [(t, p) for t, p, *_ in rows if t in DUP]
    k = sum(t == p for t, p in dup)
    out["dup_recall"] = k / len(dup) if dup else 0.0
    out["dup_recall_ci"] = list(wilson(k, len(dup)))
    defects = [(t, p) for t, p, *_ in rows if t != "CLEAN"]
    k = sum(p != "CLEAR" for _, p in defects)
    out["defects_escalated"] = k / len(defects) if defects else 0.0
    out["defects_escalated_ci"] = list(wilson(k, len(defects)))
    out["overpay_at_risk_eur"] = sum(r for t, _, r, *_ in rows if t in OVERPAY)
    out["overpay_caught_eur"] = sum(r for t, p, r, *_ in rows if t in OVERPAY and p == t)
    return out


def _from_counts(cnt: dict, money: float) -> dict:
    """Metrics from a (truth, pred) -> count table; same definitions as metrics()."""
    clean = sum(v for (t, _), v in cnt.items() if t == "CLEAN")
    cleared = sum(v for (_, p), v in cnt.items() if p == "CLEAR")
    ac = cnt.get(("CLEAN", "CLEAR"), 0)
    out = dict(auto_clear_rate=ac / clean if clean else 0.0,
               false_clear_rate=(cleared - ac) / cleared if cleared else 0.0, overpay_caught_eur=money)
    f1s, per = [], {}
    for c in CLASSES:
        tp = cnt.get((c, c), 0)
        fp = sum(v for (t, p), v in cnt.items() if p == c and t != c)
        fn = sum(v for (t, p), v in cnt.items() if t == c and p != c)
        pr = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * pr * rc / (pr + rc) if pr + rc else 0.0
        per[c] = (pr, rc, f1)
        f1s.append(f1)
    out["macro_f1"] = sum(f1s) / len(f1s)
    dup = sum(v for (t, _), v in cnt.items() if t in DUP)
    out["dup_recall"] = sum(cnt.get((c, c), 0) for c in DUP) / dup if dup else 0.0
    dfx = sum(v for (t, _), v in cnt.items() if t != "CLEAN")
    out["defects_escalated"] = sum(v for (t, p), v in cnt.items() if t != "CLEAN" and p != "CLEAR") / dfx if dfx else 0.0
    out["per"] = per
    return out


def bootstrap(rows, b: int = 1000, seed: int = 7) -> dict:
    """Percentile bootstrap over units, computed from resampled confusion counts."""
    rng = random.Random(seed)
    keys = ["auto_clear_rate", "false_clear_rate", "macro_f1", "dup_recall", "overpay_caught_eur",
            "defects_escalated"]
    samples = {k: [] for k in keys}
    per = {c: [] for c in CLASSES}
    pairs = [(t, p) for t, p, *_ in rows]
    caught = [r if (t in OVERPAY and p == t) else 0.0 for t, p, r, *_ in rows]
    n = len(rows)
    for _ in range(b):
        cnt: dict = {}
        money = 0.0
        for _ in range(n):
            i = rng.randrange(n)
            k = pairs[i]
            cnt[k] = cnt.get(k, 0) + 1
            money += caught[i]
        m = _from_counts(cnt, money)
        for k in keys:
            samples[k].append(m[k])
        for c in CLASSES:
            per[c].append(m["per"][c])

    def ci(xs):
        xs = sorted(xs)
        return [xs[int(0.025 * len(xs))], xs[min(len(xs) - 1, int(0.975 * len(xs)))]]

    out = {k: ci(v) for k, v in samples.items()}
    out["per_class"] = {c: {"precision": ci([x[0] for x in v]), "recall": ci([x[1] for x in v]),
                            "f1": ci([x[2] for x in v])} for c, v in per.items()}
    return out


def calibrate(rows, budget: float, floor: float, grid=None) -> tuple[float, list[dict]]:
    """Pick the lowest score threshold whose false auto-clear rate on the calibration
    month stays within `budget` (Wilson upper bound), never below the policy floor.
    rows: (truth label, decision) for every candidate the rules would clear."""
    grid = grid or [round(x * 0.05, 2) for x in range(0, 20)]
    table = []
    n_clean = sum(t == "CLEAN" for t, _ in rows)
    chosen = None
    for tau in grid:
        cleared = [(t, d) for t, d in rows if d.score >= tau]
        fc = sum(t != "CLEAN" for t, _ in cleared)
        ac = sum(t == "CLEAN" for t, _ in cleared)
        lo, hi = wilson(fc, len(cleared))
        table.append(dict(tau=tau, cleared=len(cleared), false_clears=fc,
                          false_clear_rate=fc / len(cleared) if cleared else 0.0, false_clear_upper=hi,
                          auto_clear_rate=ac / n_clean if n_clean else 0.0))
        if chosen is None and hi <= budget:
            chosen = tau
    tau = max(chosen if chosen is not None else 1.0, floor)
    return tau, table


def confusion(rows) -> dict:
    c = Counter((t, p) for t, p, *_ in rows)
    return {f"{t}|{p}": v for (t, p), v in sorted(c.items())}
