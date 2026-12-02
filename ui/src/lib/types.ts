export type DesignRow = {
  design: string;
  cost_per_store_week: number;
  lost_per_store_week: number;
  waste_per_store_week: number;
  holding_per_store_week: number;
  fill_rate: number;
  availability: number;
  stock_value_per_store: number;
  vs_status_quo?: number;
  wape?: number;
  bias?: number;
};

export type Onboarding = {
  rows_in: number;
  duplicate_rows: number;
  refund_rows: number;
  case_rows_converted: number;
  outage_cells: number;
  quarantined_cells: number;
  config_lines: number;
};

export type Client = {
  client: string;
  name: string;
  vertical: string;
  stores: number;
  products: number;
  lead_time_days: number;
  designs: Record<string, DesignRow>;
  what_if: Record<string, DesignRow>;
  service_levels: Record<string, number>;
  onboarding: Onboarding;
};

export type Gate = {
  id: string;
  title: string;
  verdict: "ship" | "block";
  reasons: string[];
  live_cost_before: number;
  live_cost_after: number;
  right: boolean;
  seed: number;
  client: string;
};

export type Shock = { client: string; seed: number; what: string; factor: number; day: number; detected_after_days: number | null; other_alerts: number };
export type Incident = { client: string; seed: number; first_day: number; quarantined_cells: number; cost_with_contract: number; cost_without_contract: number };
export type Week = { week: number; status_quo: number; naive_ml: number; accelerator: number };

export type ShelfRun = { sales: number[]; lost: number[]; closing: number[]; received: number[]; waste: number[]; forecast: (number | null)[] | null };
export type Story = {
  store: string;
  product: string;
  category: string;
  shelf_life: number;
  pack: number;
  price: number;
  dates: string[];
  demand: number[];
  promo: number[];
  status_quo: ShelfRun;
  accelerator: ShelfRun;
};

export type Snapshot = {
  split: string;
  seeds: number[];
  config_hash: string;
  generated: string;
  retailers: number;
  series: number;
  store_weeks: number;
  designs: DesignRow[];
  saving: { mean: number; ci95: [number, number] };
  clients: Client[];
  gates: Gate[];
  gate_accuracy: { right: number; total: number };
  shocks: Shock[];
  incidents: Incident[];
  weekly: Week[];
  stories: Record<string, Story>;
};
