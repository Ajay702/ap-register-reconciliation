import { Check, X } from "lucide-react";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { ci, eur, f2, num, pct } from "@/lib/utils";
import { REASON_LABEL, report } from "@/types";
import { Section } from "./Section";

export function Results() {
  const e = report.engine;
  const b = report.baseline;
  const d = report.dataset;
  const rows = [
    { label: "Clean items auto-cleared", eng: pct(e.auto_clear_rate), eci: ci(e.auto_clear_ci), base: pct(b.auto_clear_rate) },
    {
      label: "False auto-clear rate (cleared items that were defects)",
      eng: pct(e.false_clear_rate, 2),
      eci: ci(e.false_clear_ci, 2),
      base: pct(b.false_clear_rate, 1),
    },
    { label: "Defects escalated, any reason", eng: pct(e.defects_escalated), eci: ci(e.defects_escalated_ci), base: pct(b.defects_escalated) },
    { label: "Duplicates and reissues caught with the right code", eng: pct(e.dup_recall), eci: ci(e.dup_recall_ci), base: pct(b.dup_recall) },
    {
      label: "Macro-F1 over the 9 reason codes",
      eng: f2(e.macro_f1),
      eci: `${f2(e.macro_f1_ci[0])}–${f2(e.macro_f1_ci[1])}`,
      base: f2(b.macro_f1),
    },
    {
      label: "Duplicate and over-payments caught",
      eng: eur(e.overpay_caught_eur),
      eci: `${eur(e.overpay_caught_ci[0])}–${eur(e.overpay_caught_ci[1])}`,
      base: eur(b.overpay_caught_eur),
    },
  ];
  const rob = report.robustness;
  return (
    <Section
      id="results"
      step="4. The result"
      title="On a held-out month, it clears 96% of clean items and catches the duplicates exact keys cannot see"
      intro={
        <>
          The auto-clear threshold was frozen on {d.calibration_month} and applied once to {d.month}. Labels come from the
          {" "}{d.defects} defects the generator injected into {num(d.units)} items. Proportions carry Wilson 95% intervals,
          F1 and money a 1,000-sample bootstrap.
        </>
      }
    >
      <div className="grid grid-cols-4 gap-3">
        {report.checks.map((c) => (
          <div key={c.name} className="rounded-lg border border-line bg-white px-4 py-3 text-[14px]">
            <div className="flex items-center gap-1.5 font-medium">
              {c.ok ? <Check className="size-4 text-accent" /> : <X className="size-4" />}
              {c.ok ? "Target met" : "Target missed"}
            </div>
            <div className="mt-1 text-ink-soft">{c.name}</div>
            <div className="mt-1 font-mono text-[13px]">
              {c.name.includes("rate") ? pct(c.value, 2) : f2(c.value)} <span className="text-ink-faint">({c.target})</span>
            </div>
          </div>
        ))}
      </div>

      <div className="mt-8 rounded-lg border border-line bg-white px-5 py-2">
        <Table>
          <THead>
            <TR>
              <TH className="w-[44%]">Measure</TH>
              <TH>This engine</TH>
              <TH>95% interval</TH>
              <TH>Exact-key baseline</TH>
            </TR>
          </THead>
          <TBody>
            {rows.map((r) => (
              <TR key={r.label}>
                <TD>{r.label}</TD>
                <TD className="font-medium">{r.eng}</TD>
                <TD className="font-mono text-[13px] text-ink-faint">{r.eci}</TD>
                <TD className="text-ink-soft">{r.base}</TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </div>

      <h3 className="mt-12 font-medium">By reason code</h3>
      <div className="mt-3 rounded-lg border border-line bg-white px-5 py-2">
        <Table>
          <THead>
            <TR>
              <TH className="w-[32%]">Reason code</TH>
              <TH>Labelled</TH>
              <TH>Precision</TH>
              <TH>Recall</TH>
              <TH>F1 (95% interval)</TH>
              <TH>Baseline F1</TH>
            </TR>
          </THead>
          <TBody>
            {report.per_class.map((c) => (
              <TR key={c.reason}>
                <TD>
                  {REASON_LABEL[c.reason]}
                  <span className="ml-2 font-mono text-[11px] text-ink-faint">{c.reason}</span>
                </TD>
                <TD>{c.support}</TD>
                <TD>{f2(c.engine.precision)}</TD>
                <TD>{f2(c.engine.recall)}</TD>
                <TD>
                  <span className="font-medium">{f2(c.engine.f1)}</span>{" "}
                  <span className="font-mono text-[12px] text-ink-faint">
                    {f2(c.engine.f1_ci[0])}–{f2(c.engine.f1_ci[1])}
                  </span>
                </TD>
                <TD className="text-ink-soft">{f2(c.baseline.f1)}</TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </div>
      <p className="mt-3 max-w-[820px] text-[13px] text-ink-faint">
        The baseline has only two outcomes, matched or not, so it scores on the two "missing" codes alone. It also
        leaves {pct(1 - b.auto_clear_rate, 0)} of clean items in the queue, mostly because of typed number formats and
        one-cent VAT differences.
      </p>

      <div className="mt-12 grid grid-cols-2 gap-6">
        <div>
          <h3 className="font-medium">How the auto-clear threshold was set</h3>
          <p className="mt-1 text-[14px] text-ink-soft">
            Each clear carries a confidence from supplier identity, number and date agreement and how sure the PO link
            is. On {d.calibration_month} no defect cleared at any threshold, so the policy floor of{" "}
            {f2(report.floor)} applies: a match that rests on amount and number alone is never auto-cleared.
          </p>
          <div className="mt-3 rounded-lg border border-line bg-white px-4 py-1">
            <Table>
              <THead>
                <TR>
                  <TH>Threshold</TH>
                  <TH>Cleared</TH>
                  <TH>Defects cleared</TH>
                  <TH>Upper 95%</TH>
                  <TH>Clean cleared</TH>
                </TR>
              </THead>
              <TBody>
                {report.calibration.map((c) => (
                  <TR key={c.tau} className={c.tau === report.tau ? "font-medium" : "text-ink-soft"}>
                    <TD>{f2(c.tau)}{c.tau === report.tau ? " (used)" : ""}</TD>
                    <TD>{num(c.cleared)}</TD>
                    <TD>{c.false_clears}</TD>
                    <TD>{pct(c.false_clear_upper, 2)}</TD>
                    <TD>{pct(c.auto_clear_rate)}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </div>
        </div>
        <div>
          <h3 className="font-medium">Ten more generated months, same frozen threshold</h3>
          <p className="mt-1 text-[14px] text-ink-soft">
            To check that {d.month} is not a lucky draw, the generator ran with ten other seeds.
          </p>
          {rob.length === 0 ? (
            <p className="mt-3 text-[14px] text-ink-faint">Robustness run skipped (evaluate --quick).</p>
          ) : (
            <div className="mt-3 rounded-lg border border-line bg-white px-4 py-1">
              <Table>
                <THead>
                  <TR>
                    <TH>Measure</TH>
                    <TH>Worst</TH>
                    <TH>Median</TH>
                    <TH>Best</TH>
                  </TR>
                </THead>
                <TBody>
                  {(
                    [
                      ["Macro-F1", (x) => x.macro_f1, f2, false],
                      ["Duplicate recall", (x) => x.dup_recall, (v: number) => pct(v), false],
                      ["Clean items auto-cleared", (x) => x.auto_clear_rate, (v: number) => pct(v), false],
                      ["False auto-clear rate", (x) => x.false_clear_rate, (v: number) => pct(v, 2), true],
                      ["Baseline macro-F1", (x) => x.baseline_macro_f1, f2, false],
                    ] as [string, (x: (typeof rob)[number]) => number, (v: number) => string, boolean][]
                  ).map(([label, get, fmt, lowerIsBetter]) => {
                    const v = rob.map(get).sort((a, b) => a - b);
                    const [worst, best] = lowerIsBetter ? [v[v.length - 1], v[0]] : [v[0], v[v.length - 1]];
                    return (
                      <TR key={label}>
                        <TD>{label}</TD>
                        <TD>{fmt(worst)}</TD>
                        <TD className="text-ink-soft">{fmt(v[Math.floor(v.length / 2)])}</TD>
                        <TD className="text-ink-soft">{fmt(best)}</TD>
                      </TR>
                    );
                  })}
                </TBody>
              </Table>
            </div>
          )}
        </div>
      </div>
    </Section>
  );
}
