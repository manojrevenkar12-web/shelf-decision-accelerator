export const gbp = (x: number) => `£${Math.round(x).toLocaleString("en-GB")}`;
export const pct = (x: number, digits = 0) => `${(x * 100).toFixed(digits)}%`;
export const signedPct = (x: number) => `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(Math.round(x * 100))}%`;
export const units = (x: number) => Math.round(x).toLocaleString("en-GB");

export const DESIGN: Record<string, string> = {
  status_quo: "Buyer's rule today",
  naive_ml: "ML forecast + 20% safety stock",
  accelerator: "This accelerator",
  no_contract: "without the data contract",
  no_censoring_fix: "without unconstraining sold-out days",
  no_promo_features: "without promotion features",
  no_monitoring: "without the store monitor",
};

export const WHAT_IF: Record<string, string> = {
  accelerator: "Service levels chosen by replay (as run)",
  service_formula: "Service levels from the cost formula alone",
  service_95: "Flat 95% service level",
  service_99: "Flat 99% service level",
  lead_plus_1: "Supplier lead time one day longer",
};

export const COLOR: Record<string, string> = {
  status_quo: "var(--buyer)",
  naive_ml: "var(--poc)",
  accelerator: "var(--fresh)",
};

export function weekOf(day: number): number {
  return Math.floor(day / 7) + 1;
}
