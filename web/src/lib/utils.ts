import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export const pct = (x: number, digits = 1) => `${(x * 100).toFixed(digits)}%`;
export const ci = (c: number[] | undefined, digits = 1) =>
  c ? `${(c[0] * 100).toFixed(digits)}–${(c[1] * 100).toFixed(digits)}%` : "";
export const eur = (x: number) =>
  `€${Math.round(x).toLocaleString("en-GB")}`;
export const num = (x: number) => x.toLocaleString("en-GB");
export const f2 = (x: number) => x.toFixed(2);
