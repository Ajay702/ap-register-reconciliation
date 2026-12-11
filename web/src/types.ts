import raw from "./data/report.json";

export interface Row {
  label: string;
  values: string[];
  tripped: boolean;
}

export interface DocRef {
  number: string;
  kind: string;
  date: string;
  gross: string;
  register_id: string;
  file: string;
  ledger: string | null;
}

export interface Evidence {
  reason?: string;
  unit: string;
  country: string;
  supplier: string;
  register: string;
  currency: string;
  documents: DocRef[];
  headline: string;
  columns?: string[];
  rows?: Row[];
  rule?: string;
  tolerance?: string;
  decision?: string;
  owner?: string;
  amount_eur?: number;
  checks?: string[];
}

export interface Side {
  auto_clear_rate: number;
  auto_clear_ci: number[];
  false_clear_rate: number;
  false_clear_ci: number[];
  false_clears: number;
  cleared: number;
  escalated: number;
  macro_f1: number;
  macro_f1_ci: number[];
  dup_recall: number;
  dup_recall_ci: number[];
  defects_escalated: number;
  defects_escalated_ci: number[];
  overpay_caught_eur: number;
  overpay_caught_ci: number[];
  overpay_at_risk_eur: number;
}

export interface ClassRow {
  reason: string;
  support: number;
  engine: { precision: number; recall: number; f1: number; f1_ci: number[]; recall_ci: number[] };
  baseline: { precision: number; recall: number; f1: number };
}

export interface DrillDoc {
  role: "original" | "correction" | "reissue";
  number: string;
  ksef: string;
  kind: string;
  date: string;
  gross: string;
  reason: string | null;
  xml: string;
  ledger: { entry: string; number: string; gross: string; date: string } | null;
  baseline: string;
}

export interface Miss {
  unit: string;
  truth: string;
  predicted: string;
  defect: string;
  note: string;
  country: string;
  score: number | null;
  engine_said: string;
  kind: "false auto-clear" | "wrong reason" | "false escalation";
  standing_order: boolean;
  why: string;
}

export interface Report {
  dataset: {
    month: string;
    calibration_month: string;
    register: Record<string, { documents: number; corrections: number }>;
    register_total: number;
    ledger_rows: number;
    po_lines: number;
    receipts: number;
    units: number;
    defects: number;
    injected: { defect: string; count: number; label: string }[];
    fx: Record<string, string>;
  };
  tau: number;
  budget: number;
  floor: number;
  calibration: { tau: number; cleared: number; false_clears: number; false_clear_upper: number; auto_clear_rate: number }[];
  engine: Side;
  baseline: Side;
  per_class: ClassRow[];
  checks: { name: string; target: string; value: number; ok: boolean }[];
  drilldown: {
    unit: string;
    supplier: string;
    documents: DrillDoc[];
    engine: Evidence;
    baseline_payable: string;
    engine_payable: string;
    currency: string;
  };
  evidence: Evidence[];
  cleared_example: Evidence | null;
  misses: Miss[];
  misses_total: number;
  miss_counts: Record<string, number>;
  robustness: { seed: number; macro_f1: number; baseline_macro_f1: number; dup_recall: number; auto_clear_rate: number; false_clear_rate: number; false_clears: number }[];
}

export const report = raw as unknown as Report;

export const REASON_LABEL: Record<string, string> = {
  DUPLICATE_RESUBMISSION: "Resubmitted duplicate",
  DUPLICATE_REISSUE: "Zeroed and reissued",
  CREDIT_NOT_BOOKED: "Credit not booked",
  PRICE_VARIANCE: "Price variance",
  QTY_SHORT: "Quantity short",
  BUYER_VATID_WRONG: "Wrong buyer VAT ID",
  ROUNDING: "VAT rounding",
  MISSING_IN_LEDGER: "Missing in ledger",
  NOT_IN_REGISTER: "Not in register",
  LOW_CONFIDENCE: "Low-confidence match",
  CLEAR: "Auto-cleared",
  CLEAN: "Clean",
};
