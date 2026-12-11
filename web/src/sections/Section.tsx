import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export function Section({
  id,
  step,
  title,
  intro,
  children,
  className,
}: {
  id?: string;
  step?: string;
  title: string;
  intro?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section id={id} className={cn("scroll-mt-6 border-t border-line py-16", className)}>
      {step && <p className="mb-2 text-[13px] text-ink-faint">{step}</p>}
      <h2 className="text-[24px] font-semibold leading-tight tracking-[-0.01em]">{title}</h2>
      {intro && <div className="mt-3 max-w-[760px] text-ink-soft">{intro}</div>}
      <div className="mt-8">{children}</div>
    </section>
  );
}

export function Mono({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn("whitespace-nowrap font-mono text-[13px]", className)}>{children}</span>;
}
