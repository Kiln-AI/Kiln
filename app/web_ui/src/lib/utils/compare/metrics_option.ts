import type { CustomSeriesOption, EChartsOption } from "echarts"
import { escape_html } from "$lib/utils/formatters"
import type { Metric } from "./chart_metrics"
import { custom_series, NEVER_FADES, run_config_html } from "./chart_parts"
import type { ChartSeries } from "./chart_series"
import { text_width_in, type TextWidth } from "./label_text"
import {
  area_under,
  front_line,
  NAME_LINE_HEIGHT,
  place_names,
  point_position,
  radius_of,
  type AxisScale,
  type MetricsLayout,
  type NamedDot,
  type NamePlace,
} from "./metrics_geometry"
import type { MetricPoint, MetricsChart } from "./pareto_front"
import type { Point } from "./radar_geometry"

const FRONT_COLOR = "#161616"
const BEATEN_COLOR = "#9ca3af"
const TEXT_COLOR = "#6b7280"
const FILL_COLOR = "#f8fafc"
const GRID_COLOR = "#f3f4f6"
const AXIS_COLOR = "#d1d5db"

export const TICK_FONT_SIZE = 12
const NAME_FONT_SIZE = 13

// These keep a tooltip short, because the values come last. Long names can still
// make it taller than a small window.
const MAX_DETAILED_RUN_CONFIGS = 3
const MAX_NAMED_RUN_CONFIGS = 10

export const tick_width_in = (font_family: string): TextWidth =>
  text_width_in(`${TICK_FONT_SIZE}px ${font_family}`)

/** The Compare Overview chart. `series` has every run config of its points. */
export function metrics_option(
  chart: MetricsChart,
  series: ChartSeries[],
  layout: MetricsLayout,
  font_family: string,
): EChartsOption {
  const { x, y, points, x_reversed, y_reversed } = chart
  const { size, plot, x_scale, y_scale } = layout
  const series_by_id = new Map(series.map((one) => [one.run_config_id, one]))
  const series_at = (point: MetricPoint) =>
    point.run_config_ids.flatMap((id) => series_by_id.get(id) ?? [])

  const positions = chart.front.map((p) => point_position(p, chart, layout))
  const line = positions.length > 1 ? front_line(positions) : []
  return {
    animation: false,
    tooltip: {
      trigger: "item",
      confine: true,
      borderColor: AXIS_COLOR,
      textStyle: { fontFamily: font_family, fontSize: 12 },
      extraCssText:
        "max-width: min(90vw, 340px); white-space: normal; overflow-wrap: anywhere;",
      formatter: (params) => {
        if (Array.isArray(params)) return ""
        const point = points[params.dataIndex]
        return tooltip_html(series_at(point), point, x, y)
      },
    },
    grid: {
      left: plot.left,
      top: plot.top,
      right: size.width - plot.right,
      bottom: size.height - plot.bottom,
      // Otherwise echarts moves the plot to make room for the numbers.
      outerBoundsMode: "none",
    },
    xAxis: number_axis(x_scale, x_reversed, font_family),
    yAxis: number_axis(y_scale, y_reversed, font_family),
    series: [
      ...(line.length > 0 ? front_series(line, layout) : []),
      points_series(chart, series_at, line, layout, font_family),
    ],
  }
}

function number_axis(
  { min, max, is_log, ticks }: AxisScale,
  inverse: boolean,
  font_family: string,
) {
  const values = ticks.map(({ value }) => value)
  const text_by_value = new Map(ticks.map(({ value, text }) => [value, text]))
  return {
    type: is_log ? ("log" as const) : ("value" as const),
    min,
    max,
    inverse,
    axisLabel: {
      color: TEXT_COLOR,
      fontFamily: font_family,
      fontSize: TICK_FONT_SIZE,
      customValues: values,
      formatter: (value: number) => text_by_value.get(value) ?? "",
    },
    axisLine: { show: true, onZero: false, lineStyle: { color: AXIS_COLOR } },
    // The lines of the grid are at these values too.
    axisTick: { show: false, customValues: values },
    splitLine: { lineStyle: { color: GRID_COLOR } },
  }
}

const coordinates = (points: Point[]) => points.map(({ x, y }) => [x, y])

/** The line through the front, and the area it beats. */
function front_series(
  line: Point[],
  { plot }: MetricsLayout,
): CustomSeriesOption[] {
  return [
    custom_series({
      silent: true,
      // Under the lines of the grid.
      z: -1,
      data: [0],
      renderItem: () => ({
        type: "polygon",
        shape: { points: coordinates(area_under(line, plot)) },
        style: { fill: FILL_COLOR },
        ...NEVER_FADES,
      }),
    }),
    custom_series({
      silent: true,
      data: [0],
      renderItem: () => ({
        type: "polyline",
        shape: { points: coordinates(line) },
        style: { stroke: FRONT_COLOR, lineWidth: 1.5, fill: "none" },
        ...NEVER_FADES,
      }),
    }),
  ]
}

function points_series(
  chart: MetricsChart,
  series_at: (point: MetricPoint) => ChartSeries[],
  line: Point[],
  layout: MetricsLayout,
  font_family: string,
): CustomSeriesOption {
  const dots = chart.points.map(
    (point): NamedDot => ({
      ...point_position(point, chart, layout),
      names: series_at(point).map(({ name }) => name),
      is_front: chart.front.includes(point),
      note:
        chart.front.length === 1 && chart.front[0] === point
          ? "Best on both"
          : null,
    }),
  )
  const places = place_names(
    dots,
    line,
    layout,
    text_width_in(`500 ${NAME_FONT_SIZE}px ${font_family}`),
  )
  return custom_series({
    data: dots.map((_, i) => i),
    renderItem: ({ dataIndex }) => {
      const dot = dots[dataIndex]
      const place = places[dataIndex]
      return {
        type: "group",
        focus: "self",
        blurScope: "global",
        // The front is drawn over the others.
        children: [
          {
            type: "circle" as const,
            shape: { cx: dot.x, cy: dot.y, r: radius_of(dot) },
            style: {
              fill: dot.is_front ? FRONT_COLOR : BEATEN_COLOR,
              stroke: "#fff",
              lineWidth: 2,
            },
            z2: dot.is_front ? 20 : 10,
          },
          ...(place ? name_shapes(dot, place, font_family) : []),
        ],
      }
    },
  })
}

function name_shapes(
  { is_front, note }: NamedDot,
  { lines, box, align }: NamePlace,
  font_family: string,
) {
  return lines.map((text, i) => {
    const is_name = is_front && !(note !== null && i === lines.length - 1)
    return {
      type: "text" as const,
      style: {
        text,
        x: box[align],
        y: box.top + (i + 0.5) * NAME_LINE_HEIGHT,
        align,
        verticalAlign: "middle" as const,
        fontFamily: font_family,
        fontSize: is_name ? NAME_FONT_SIZE : NAME_FONT_SIZE - 1,
        fontWeight: is_name ? 500 : 400,
        fill: is_name ? FRONT_COLOR : TEXT_COLOR,
        // Keeps it readable over a line.
        stroke: "#fff",
        lineWidth: 2,
      },
      z2: 30,
    }
  })
}

/** The run configs at a point, and the values they share. */
function tooltip_html(
  series: ChartSeries[],
  point: MetricPoint,
  x: Metric,
  y: Metric,
): string {
  const run_configs =
    series.length <= MAX_DETAILED_RUN_CONFIGS
      ? series
      : series
          .slice(0, MAX_NAMED_RUN_CONFIGS)
          .map((one) => ({ ...one, details: [] }))
  const n_more = series.length - run_configs.length
  const block = (html: string) =>
    `<div style="margin-bottom: 8px;">${html}</div>`
  const value_line = ({ title, format }: Metric, value: number) =>
    `<div>${escape_html(title)}: <strong>${escape_html(format(value))}</strong></div>`
  return [
    ...run_configs.map((one) => block(run_config_html(one))),
    ...(n_more > 0 ? [block(`and ${n_more} more`)] : []),
    value_line(y, point.y),
    value_line(x, point.x),
  ].join("")
}
