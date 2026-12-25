import type { ChartSeries } from "../chart_series"
import type { Metric } from "../chart_metrics"

/** A cost-like metric, where lower is better. */
export function demo_metric(overrides: Partial<Metric> = {}): Metric {
  return {
    key: "demo",
    label: "Demo",
    title: "Avg Demo",
    better: "lower",
    best_values: "lowest demo",
    values: new Map(),
    needs_run: null,
    no_values_text: "No run config has demo data.",
    limits: null,
    format: (value) => `${value} demo`,
    format_tick: (value) => `${value}`,
    ...overrides,
  }
}

export function demo_series(
  run_config_id: string,
  overrides: Partial<ChartSeries> = {},
): ChartSeries {
  return {
    run_config_id,
    name: `Config ${run_config_id}`,
    details: [`Model: Model ${run_config_id}`],
    color: "#123456",
    dashed: false,
    ...overrides,
  }
}
