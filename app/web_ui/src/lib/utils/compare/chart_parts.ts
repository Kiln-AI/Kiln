import type { CustomSeriesOption } from "echarts"
import { escape_html } from "$lib/utils/formatters"
import type { ChartSeries } from "./chart_series"

/** For what isn't part of a run config, when another one is brought out. */
export const NEVER_FADES = { blur: { style: { opacity: 1 } } }

/** A series that places everything it draws by itself. */
export function custom_series(
  option: Partial<CustomSeriesOption>,
): CustomSeriesOption {
  return { ...option, type: "custom", coordinateSystem: "none" }
}

/** A run config's name and details, at the top of a tooltip. */
export function run_config_html({ name, details }: ChartSeries): string {
  return [
    `<div style="font-weight: bold;">${escape_html(name)}</div>`,
    ...details.map((detail) => `<div>${escape_html(detail)}</div>`),
  ].join("")
}
