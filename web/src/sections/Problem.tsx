import { Section, Mono } from "./Section";

const cases = [
  {
    title: "Corrections are separate documents",
    body: (
      <>
        A KSeF <Mono>KOR</Mono>, a UBL <Mono>CreditNote</Mono> and a myDATA <Mono>5.1</Mono> each point at the corrected
        invoice in a different way. A correction to zero followed by a reissue looks like two valid invoices to anything
        that matches documents one by one.
      </>
    ),
  },
  {
    title: "Resubmissions get new numbers",
    body: (
      <>
        A supplier uploads the same invoice again under a new number and a new register id. Supplier, number and total
        no longer form one key, so both get booked. Only the goods receipt shows there was one delivery.
      </>
    ),
  },
  {
    title: "Ledgers are typed by people",
    body: (
      <>
        <Mono>SC STEFANESCU AMBALAJE S.R.L.</Mono>, <Mono>FV 2026/11/123</Mono> for <Mono>FV/2026/11/0123</Mono>, blank
        VAT IDs, Greek names in three spellings, VAT recomputed one cent differently. Exact keys break on clean items
        too, so the exception queue fills with noise.
      </>
    ),
  },
];

export function Problem() {
  return (
    <Section
      step="1. The problem"
      title="Exact matching misses the expensive cases and flags the harmless ones"
      intro="Outcome1 names invoice reconciliation as the main finance task for its digital employees. Since e-invoicing became mandatory, the AP Clerk has to reconcile three national registers with three different XML formats."
    >
      <div className="grid grid-cols-3 gap-4">
        {cases.map((c) => (
          <div key={c.title} className="rounded-lg border border-line bg-white p-5">
            <h3 className="font-medium">{c.title}</h3>
            <p className="mt-2 text-[14px] leading-relaxed text-ink-soft">{c.body}</p>
          </div>
        ))}
      </div>
    </Section>
  );
}
