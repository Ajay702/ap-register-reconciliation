import { Hero } from "./sections/Hero";
import { Problem } from "./sections/Problem";
import { ChainDemo } from "./sections/ChainDemo";
import { EvidencePacks } from "./sections/EvidencePacks";
import { Results } from "./sections/Results";
import { Misses } from "./sections/Misses";
import { HowItWorks } from "./sections/HowItWorks";
import { report } from "./types";

export default function App() {
  if (!report?.engine) {
    return (
      <main className="mx-auto max-w-[1100px] px-8 py-24">
        <h1 className="text-[24px] font-semibold">No evaluation results yet</h1>
        <p className="mt-2 text-ink-soft">
          Run <code className="font-mono text-[13px]">npm run eval</code> to generate the data and write{" "}
          <code className="font-mono text-[13px]">web/src/data/report.json</code>.
        </p>
      </main>
    );
  }
  return (
    <main className="mx-auto max-w-[1100px] px-8">
      <Hero />
      <Problem />
      <ChainDemo />
      <EvidencePacks />
      <Results />
      <Misses />
      <HowItWorks />
      <footer className="border-t border-line py-10 text-[13px] text-ink-faint">
        Unofficial demo, built from public information about Outcome1 and the public RO, PL and GR e-invoicing
        specifications. Not affiliated with or endorsed by Outcome1. All companies, IDs and amounts are fictional. MIT
        licence.
      </footer>
    </main>
  );
}
