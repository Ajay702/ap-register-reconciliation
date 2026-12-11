import { useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { ChevronDown, ChevronRight, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { report, type DrillDoc } from "@/types";
import { Mono, Section } from "./Section";

const money = (s: string) => Number(s).toLocaleString("en-GB", { minimumFractionDigits: 2 });
const ROLE = { original: "Original invoice", correction: "KOR correction", reissue: "Reissued invoice" };

function DocCard({ d }: { d: DrillDoc }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-lg border border-line bg-white">
      <div className="px-4 pt-3.5 pb-3">
        <div className="text-[13px] text-ink-faint">
          {ROLE[d.role]} · {d.date}
        </div>
        <div className="mt-1 flex items-baseline justify-between gap-3">
          <span className="font-medium">{d.number}</span>
          <span className="font-mono text-[14px]">{money(d.gross)}</span>
        </div>
        <div className="mt-1 truncate font-mono text-[12px] text-ink-faint" title={d.ksef}>
          KSeF {d.ksef}
        </div>
        {d.reason && <div className="mt-1 text-[13px] text-ink-soft">PrzyczynaKorekty: {d.reason}</div>}
        <button
          onClick={() => setOpen(!open)}
          className="mt-2 inline-flex items-center gap-1 text-[13px] text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
          {open ? "Hide FA(3) XML" : "Show FA(3) XML"}
        </button>
      </div>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.18 }}
            className="overflow-hidden border-t border-line bg-paper"
          >
            <pre className="whitespace-pre-wrap break-all px-4 py-3 font-mono text-[12px] leading-[1.5] text-ink-soft">
              {d.xml.replace(/^\s+/gm, "").replace(/\n(<P_7>)/g, "\n\n$1")}
            </pre>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function ChainDemo() {
  const dd = report.drilldown;
  const [orig, kor, reissue] = ["original", "correction", "reissue"].map((r) => dd.documents.find((d) => d.role === r)!);
  const link = dd.engine.rows?.find((r) => r.label === "Reissue link")?.values[0] ?? "";
  const [step, setStep] = useState(1);

  const steps = [
    {
      title: "Parse",
      body: (
        <>
          Three FA(3) files become one canonical model. The KOR's rows marked <Mono>StanPrzed=1</Mono> are the state
          before correction, so its lines sum to a delta of <Mono>{money(kor.gross)}</Mono>.
        </>
      ),
    },
    {
      title: "Resolve the chain",
      body: (
        <>
          <Mono>NrKSeFFaKorygowanej</Mono> points the KOR at {orig.number}, so the effective liability of {orig.number}{" "}
          is <Mono>0.00</Mono>. KSeF does not link the reissue; it is inferred: {link.replace(/ \(link cost.*\)/, "")}.
        </>
      ),
    },
    {
      title: "Match the ledger",
      body: (
        <>
          {orig.ledger?.entry} ↔ {orig.number} and {reissue.ledger?.entry} ↔ {reissue.number} pair up by min-cost
          assignment. The KOR has no ledger row, so the ledger still carries {money(orig.gross)} for an invoice that no
          longer exists.
        </>
      ),
    },
    {
      title: "Decide",
      body: (
        <>
          Escalate as <span className="font-medium">zeroed and reissued</span> to the {dd.engine.owner}.{" "}
          {dd.engine.decision}.
        </>
      ),
    },
  ];

  return (
    <Section
      id="chain"
      step="2. The fix, on one real example"
      title="One KSeF correction chain, two answers"
      intro={
        <>
          {dd.supplier} invoiced {orig.number} with a wrong unit price, corrected it to zero with a KOR and reissued it as{" "}
          {reissue.number}. The clerk booked both invoices from the PDFs. All three documents are in KSeF.
        </>
      }
    >
      <div className="grid grid-cols-3 items-start gap-4">
        {[orig, kor, reissue].map((d) => (
          <DocCard key={d.ksef} d={d} />
        ))}
      </div>

      <div className="mt-6 grid grid-cols-2 items-start gap-4">
        <div className="rounded-lg border border-line bg-white p-5">
          <h3 className="font-medium">Exact-key matching</h3>
          <p className="text-[13px] text-ink-faint">supplier VAT + invoice number + gross total</p>
          <ul className="mt-4 space-y-3 text-[14px]">
            {[orig, kor, reissue].map((d) => (
              <li key={d.ksef} className="flex gap-3">
                <span className="w-[136px] shrink-0 font-mono text-[13px]">{d.number}</span>
                <span className="text-ink-soft">{d.baseline}</span>
              </li>
            ))}
          </ul>
          <div className="mt-6 border-t border-line pt-4">
            <div className="text-[13px] text-ink-faint">Cleared for payment</div>
            <div className="mt-0.5 text-[24px] font-semibold tracking-[-0.01em]">
              {money(dd.baseline_payable)} {dd.currency}
            </div>
            <p className="mt-1 text-[13px] text-ink-soft">
              Two liabilities for one delivery. The correction sits in a separate queue with no link to either invoice.
            </p>
          </div>
        </div>

        <div className="rounded-lg border border-line bg-white p-5">
          <div className="flex items-start justify-between">
            <div>
              <h3 className="font-medium">This engine</h3>
              <p className="text-[13px] text-ink-faint">step {step} of {steps.length}</p>
            </div>
            <div className="flex gap-2">
              <Button size="sm" variant="ghost" onClick={() => setStep(1)} disabled={step === 1} aria-label="Start over">
                <RotateCcw />
              </Button>
              <Button size="sm" variant="primary" onClick={() => setStep(Math.min(steps.length, step + 1))} disabled={step === steps.length}>
                Next step
              </Button>
            </div>
          </div>
          <ol className="mt-4 space-y-3">
            {steps.map((s, i) => (
              <AnimatePresence key={s.title} initial={false}>
                {i < step && (
                  <motion.li
                    initial={{ opacity: 0, y: 4 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.2 }}
                    className="flex gap-3 text-[14px]"
                  >
                    <span
                      className={cn(
                        "mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full border text-[12px]",
                        i === step - 1 ? "border-accent text-accent" : "border-line text-ink-faint",
                      )}
                    >
                      {i + 1}
                    </span>
                    <div>
                      <div className="font-medium">{s.title}</div>
                      <div className="text-ink-soft">{s.body}</div>
                    </div>
                  </motion.li>
                )}
              </AnimatePresence>
            ))}
          </ol>
          {step === steps.length && (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              className="mt-5 border-t border-line pt-4"
            >
              <div className="text-[13px] text-ink-faint">Payable after the decision</div>
              <div className="mt-0.5 text-[24px] font-semibold tracking-[-0.01em]">
                {money(dd.engine_payable)} {dd.currency}
              </div>
              <p className="mt-1 text-[13px] text-ink-soft">One liability: the reissue. Routed to a named person with the evidence below.</p>
            </motion.div>
          )}
        </div>
      </div>
    </Section>
  );
}
