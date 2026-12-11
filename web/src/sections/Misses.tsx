import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { num } from "@/lib/utils";
import { REASON_LABEL, report, type Miss } from "@/types";
import { Section } from "./Section";

export function Misses() {
  const all = report.misses;
  const serious = all.filter((m) => m.kind !== "false escalation" || m.predicted !== "LOW_CONFIDENCE");
  const holds = all.filter((m) => m.kind === "false escalation" && m.predicted === "LOW_CONFIDENCE").length;
  const c = report.miss_counts;
  const holdsTotal = (c["false escalation"] ?? 0) - serious.filter((m) => m.kind === "false escalation").length;
  return (
    <Section
      step="5. The misses"
      title="Where it still gets it wrong"
      intro={
        <>
          {report.misses_total} of {num(report.engine.cleared + report.engine.escalated)} items in {report.dataset.month}{" "}
          disagree with the label: {c["false auto-clear"] ?? 0} false auto-clear, {c["wrong reason"] ?? 0} escalated
          under the wrong code, and {c["false escalation"] ?? 0} clean items sent to a person. Of those,{" "}
          {Math.max(holds, holdsTotal)} are low-confidence matches the gate held back on purpose (a supplier typed as an
          acronym with no VAT ID, or a goods receipt picked without a PO number). The rest are below.
        </>
      }
    >
      {serious.length === 0 ? (
        <p className="text-ink-soft">No misses beyond low-confidence holds.</p>
      ) : (
        <div className="rounded-lg border border-line bg-white px-5 py-2">
          <Table>
            <THead>
              <TR>
                <TH className="w-[16%]">Kind</TH>
                <TH className="w-[18%]">Label</TH>
                <TH className="w-[18%]">Engine said</TH>
                <TH>What happened</TH>
              </TR>
            </THead>
            <TBody>
              {serious.map((m) => (
                <TR key={m.unit}>
                  <TD className="font-medium">{m.kind}</TD>
                  <TD>{REASON_LABEL[m.truth] ?? m.truth}</TD>
                  <TD>{REASON_LABEL[m.predicted] ?? m.predicted}</TD>
                  <TD className="text-[14px] text-ink-soft">
                    {explain(m)}
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
        </div>
      )}
    </Section>
  );
}

function explain(m: Miss) {
  return m.why || m.note || m.engine_said;
}
