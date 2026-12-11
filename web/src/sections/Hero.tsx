import { ArrowDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ci, eur, num, pct } from "@/lib/utils";
import { report } from "@/types";

export function Hero() {
  const e = report.engine;
  const b = report.baseline;
  const d = report.dataset;
  const stats = [
    {
      value: pct(e.auto_clear_rate),
      label: "of clean items auto-cleared",
      note: `95% CI ${ci(e.auto_clear_ci)}. Exact-key matching: ${pct(b.auto_clear_rate)}`,
    },
    {
      value: pct(e.false_clear_rate, 2),
      label: "false auto-clears",
      note: `${e.false_clears} of ${num(e.cleared)} cleared items (95% CI ${ci(e.false_clear_ci, 2)}). Budget ${pct(report.budget)}`,
    },
    {
      value: eur(e.overpay_caught_eur),
      label: "of duplicate and over-payments caught",
      note: `of ${eur(e.overpay_at_risk_eur)} at risk. Exact-key matching: ${eur(b.overpay_caught_eur)}`,
    },
  ];
  return (
    <header className="pb-16 pt-10">
      <div className="flex items-baseline justify-between text-[13px] text-ink-faint">
        <span className="font-medium text-ink">Register reconciliation</span>
        <span>Unofficial demo for Outcome1's Accounts Payable Clerk, built from public information</span>
      </div>

      <h1 className="mt-16 max-w-[860px] text-[38px] font-semibold leading-[1.15] tracking-[-0.02em]">
        Match ANAF SPV, KSeF and myDATA to the AP ledger, so no invoice is paid twice
      </h1>
      <p className="mt-5 max-w-[780px] text-[17px] leading-relaxed text-ink-soft">
        In Romania, Poland and Greece the legally valid supplier invoice now sits in a national register, not in the
        inbox. Corrections, resubmissions and hand-typed ledger rows make exact matching miss the expensive cases. This
        engine checks every register document against the ledger, the purchase order and the goods receipt, clears what
        is safe and escalates the rest with evidence.
      </p>

      <div className="mt-10 grid grid-cols-3 gap-4">
        {stats.map((s) => (
          <div key={s.label} className="rounded-lg border border-line bg-white px-5 py-4">
            <div className="text-[30px] font-semibold tracking-[-0.02em]">{s.value}</div>
            <div className="mt-0.5 font-medium">{s.label}</div>
            <div className="mt-2 text-[13px] leading-snug text-ink-faint">{s.note}</div>
          </div>
        ))}
      </div>
      <p className="mt-4 text-[13px] text-ink-faint">
        Held-out {d.month}: {num(d.register_total)} register documents ({num(d.register.RO.documents)} RO UBL,{" "}
        {num(d.register.PL.documents)} PL FA(3), {num(d.register.GR.documents)} GR myDATA), {num(d.ledger_rows)} ledger
        rows, {num(d.po_lines)} PO lines, {num(d.receipts)} goods receipts, {d.defects} labelled defects. Generated
        data, see the limits below.
      </p>

      <div className="mt-8 flex gap-3">
        <Button variant="primary" asChild>
          <a href="#chain">
            See a correction chain <ArrowDown />
          </a>
        </Button>
        <Button asChild>
          <a href="#results">See the measurements</a>
        </Button>
      </div>
    </header>
  );
}
