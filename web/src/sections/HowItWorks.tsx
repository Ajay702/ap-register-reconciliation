import { Mono, Section } from "./Section";

const steps = [
  {
    file: "parsers/",
    title: "Read three formats into one model",
    body: "UBL 2.1 CIUS-RO, KSeF FA(3) and myDATA InvoicesDoc become one EN 16931-shaped invoice. Credits and corrections carry negative amounts, so a chain resolves by summing.",
  },
  {
    file: "rules.py",
    title: "Check the document itself",
    body: "Line, VAT and total sums; VAT per category (RO, PL) or per line (GR) within one cent; RO CIF, PL NIP and GR AFM check digits.",
  },
  {
    file: "chains.py",
    title: "Resolve corrections",
    body: "Links each correction by KSeF number, myDATA MARK or UBL billing reference, computes the effective state, and infers unlinked reissues by assignment.",
  },
  {
    file: "match_ledger.py, threeway.py",
    title: "Match as min-cost assignments",
    body: "Register to ledger, blocked on supplier identity and amount; invoice to goods receipt over items, quantities, price and dates. Every pair keeps its cost breakdown.",
  },
  {
    file: "classify.py, pipeline.py",
    title: "Decide and gate",
    body: "Reason codes in a fixed priority order, each with evidence, the human decision needed and an owner; clears only above the calibrated confidence threshold.",
  },
];

const limits = [
  "All data is generated. Real AP data is confidential, so the labels test the defect types written into the generator, by the same author as the engine. Expect lower numbers on real ledgers.",
  "Formats follow the public FA(3) structure, the CIUS-RO orders and the myDATA v1.0.9 documentation, but the files are not validated against the official XSDs, and EN 16931 rules come from public descriptions, not the paid standard.",
  "Ledger, PO and receipt CSVs are a simple stand-in for an ERP export. A real integration needs a mapping per ERP.",
  "Euro amounts use fixed illustrative rates (4.97 RON, 4.25 PLN). Retrieval from SPV, KSeF and myDATA is out of scope; the engine starts from downloaded XML.",
];

export function HowItWorks() {
  return (
    <Section
      step="6. How it would plug in"
      title="A stdlib Python engine the AP Clerk can call once a day per company"
      intro={
        <>
          Input: the register XML downloaded from SPV, KSeF or myDATA, plus a ledger, PO and goods-receipt export. Output:
          one decision per item in <Mono>workbook.csv</Mono> and <Mono>decisions.jsonl</Mono>. Clears go to the action
          log with their evidence; escalations go to the named person in each role's boundary of authority.
        </>
      }
    >
      <ol className="grid grid-cols-1 gap-0 divide-y divide-line rounded-lg border border-line bg-white">
        {steps.map((s, i) => (
          <li key={s.title} className="grid grid-cols-[32px_250px_1fr] gap-4 px-5 py-3.5 text-[14px]">
            <span className="text-ink-faint">{i + 1}</span>
            <div>
              <div className="font-medium">{s.title}</div>
              <Mono className="text-ink-faint">{s.file}</Mono>
            </div>
            <p className="text-ink-soft">{s.body}</p>
          </li>
        ))}
      </ol>

      <h3 className="mt-10 font-medium">Limits</h3>
      <ul className="mt-3 max-w-[860px] list-disc space-y-1.5 pl-5 text-[14px] text-ink-soft">
        {limits.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ul>
    </Section>
  );
}
