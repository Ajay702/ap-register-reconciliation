import type { ReactNode } from "react";
import { Check } from "lucide-react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { cn, eur } from "@/lib/utils";
import { REASON_LABEL, report, type Evidence } from "@/types";
import { Mono, Section } from "./Section";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[140px_1fr] gap-4 py-2 text-[14px]">
      <div className="text-ink-faint">{label}</div>
      <div>{children}</div>
    </div>
  );
}

function Pack({ e }: { e: Evidence }) {
  return (
    <div className="rounded-lg border border-line bg-white p-6">
      <div className="text-[13px] text-ink-faint">
        {e.supplier} · {e.register} · {e.documents.map((d) => d.number).join(", ") || e.unit.replace("gl:", "")}
      </div>
      <h3 className="mt-1 text-[17px] font-medium leading-snug">{e.headline}</h3>

      {e.rows && e.columns && (
        <div className="mt-4">
          <Table>
            <THead>
              <TR>
                <TH className="w-[30%]">Compared</TH>
                {e.columns.map((c) => (
                  <TH key={c}>{c}</TH>
                ))}
              </TR>
            </THead>
            <TBody>
              {e.rows.map((r) => (
                <TR key={r.label}>
                  <TD className={cn("text-ink-soft", r.tripped && "font-medium text-ink")}>
                    {r.tripped && <span className="mr-2 inline-block size-1.5 rounded-full bg-ink align-middle" />}
                    {r.label}
                  </TD>
                  {r.values.map((v, i) => (
                    <TD key={i} className={cn("font-mono text-[13px]", r.tripped ? "text-ink" : "text-ink-soft")}>
                      {v}
                    </TD>
                  ))}
                </TR>
              ))}
            </TBody>
          </Table>
          <p className="mt-2 text-[12px] text-ink-faint">Rows marked with a dot are the comparisons that tripped.</p>
        </div>
      )}

      {e.checks && (
        <ul className="mt-4 space-y-2 text-[14px]">
          {e.checks.map((c) => (
            <li key={c} className="flex gap-2 text-ink-soft">
              <Check className="mt-1 size-3.5 shrink-0 text-accent" />
              {c}
            </li>
          ))}
        </ul>
      )}

      <div className="mt-4 divide-y divide-line border-t border-line">
        {e.rule && <Field label="Rule">{e.rule}</Field>}
        {e.tolerance && <Field label="Tolerance">{e.tolerance}</Field>}
        {e.decision && <Field label="Decision needed">{e.decision}</Field>}
        {e.owner && <Field label="Routed to">{e.owner}</Field>}
        {e.amount_eur !== undefined && e.amount_eur > 0 && <Field label="At risk">{eur(e.amount_eur)}</Field>}
      </div>
    </div>
  );
}

export function EvidencePacks() {
  const packs = report.evidence;
  const cleared = report.cleared_example;
  const first = packs[0]?.reason ?? "cleared";
  return (
    <Section
      step="3. What the AP Clerk hands to a person"
      title="Every exception comes with its evidence, the rule that tripped and an owner"
      intro={
        <>
          One real example per reason code from the held-out month. Each is a JSON record in{" "}
          <Mono>out/2026-11/decisions.jsonl</Mono>, shaped for a traceable action and a named escalation.
        </>
      }
    >
      {packs.length === 0 ? (
        <p className="text-ink-soft">No exceptions in this run.</p>
      ) : (
        <Tabs defaultValue={first} orientation="vertical" className="grid grid-cols-[220px_1fr] gap-6">
          <TabsList className="flex-col gap-0.5">
            {packs.map((p) => (
              <TabsTrigger key={p.reason} value={p.reason!} className="px-3 py-2">
                {REASON_LABEL[p.reason!]}
                <span className="block font-mono text-[11px] text-ink-faint">{p.reason}</span>
              </TabsTrigger>
            ))}
            {cleared && (
              <TabsTrigger value="cleared" className="mt-2 px-3 py-2">
                Auto-cleared
                <span className="block text-[11px] text-ink-faint">for contrast</span>
              </TabsTrigger>
            )}
          </TabsList>
          {packs.map((p) => (
            <TabsContent key={p.reason} value={p.reason!}>
              <Pack e={p} />
            </TabsContent>
          ))}
          {cleared && (
            <TabsContent value="cleared">
              <Pack e={{ ...cleared, headline: "A KOR to zero, booked correctly: cleared, with the pairs as evidence" }} />
            </TabsContent>
          )}
        </Tabs>
      )}
    </Section>
  );
}
