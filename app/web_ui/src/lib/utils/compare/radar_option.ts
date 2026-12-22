import * as echarts from "echarts"
import type { CustomSeriesOption, EChartsOption } from "echarts"
import { escape_html } from "$lib/utils/formatters"
import type { ChartSeries } from "./chart_series"
import type { RadarAxis } from "./radar_axes"
import {
  axis_point,
  half_lines,
  LABEL_LINE_HEIGHT,
  lines_between,
  radar_circle,
  radar_labels,
  tooltip_corner,
  type Area,
  type Point,
  type Size,
  type TextWidth,
} from "./radar_geometry"

const GRID_COLOR = "#e5e7eb"
const GRID_FILL = ["#f8f9fa", "#ffffff"]
const LABEL_COLOR = "#666"
const LABEL_FONT_SIZE = 13
const LEADER_COLOR = "#d1d5db"

/** For what isn't part of a run config, when another one is brought out. */
const NEVER_FADES = { blur: { style: { opacity: 1 } } }

// More lines than this don't fit on a screen in one column.
const MAX_TOOLTIP_LINES_PER_COLUMN = 20
const TOOLTIP_COLUMN_WIDTH = 340
const MIN_TOOLTIP_COLUMN_WIDTH = 240

/**
 * The radar chart. A series' name is its run config id. `tooltip_area` is where
 * the tooltip can be, which is more than the chart.
 */
export function radar_option(
  axes: RadarAxis[],
  series: ChartSeries[],
  hidden_ids: string[],
  size: Size,
  font_family: string,
  tooltip_area: () => Area,
): EChartsOption {
  const circle = radar_circle(axes.length, size)
  const { cx, cy, radius } = circle
  return {
    animation: false,
    tooltip: {
      trigger: "item",
      textStyle: { fontFamily: font_family, fontSize: 12 },
      extraCssText: `max-width: ${tooltip_max_width(axes)}; white-space: normal;`,
      position: ([x, y], _params, _element, _rect, { contentSize }) => {
        const [width, height] = contentSize
        const corner = tooltip_corner(
          { x, y },
          { width, height },
          circle,
          tooltip_area(),
        )
        return [corner.x, corner.y]
      },
      formatter: (params) => {
        if (Array.isArray(params)) return ""
        const hovered = series.find(
          ({ run_config_id }) => run_config_id === params.seriesName,
        )
        return hovered ? tooltip_html(hovered, axes, params.dataIndex) : ""
      },
    },
    radar: {
      indicator: axes.map(() => ({ max: 1 })),
      center: [cx, cy],
      radius,
      axisName: { show: false },
      splitArea: { areaStyle: { color: GRID_FILL } },
      splitLine: { lineStyle: { color: GRID_COLOR } },
      axisLine: { lineStyle: { color: GRID_COLOR } },
    },
    series: [
      label_series(axes, size, font_family),
      ...series
        .filter(({ run_config_id }) => !hidden_ids.includes(run_config_id))
        .map((one) => run_config_series(one, axes, size)),
    ],
  }
}

/**
 * echarts draws the names of a radar's axes over each other when there are many,
 * as there are when any difference counts as a change.
 */
function label_series(
  axes: RadarAxis[],
  size: Size,
  font_family: string,
): CustomSeriesOption {
  const labels = radar_labels(
    axes,
    size,
    text_width_in(`${LABEL_FONT_SIZE}px ${font_family}`),
  )
  return custom_series({
    silent: true,
    // renderItem draws every label at once, so there's one item.
    data: [0],
    renderItem: () => ({
      type: "group",
      children: labels.flatMap(({ lines, x, y, align, leader }) => [
        ...(leader
          ? [{ ...line(leader, { stroke: LEADER_COLOR }), ...NEVER_FADES }]
          : []),
        {
          type: "text" as const,
          style: {
            text: lines.join("\n"),
            x,
            y,
            align,
            verticalAlign: "middle" as const,
            fontFamily: font_family,
            fontSize: LABEL_FONT_SIZE,
            lineHeight: LABEL_LINE_HEIGHT,
            fill: LABEL_COLOR,
          },
          ...NEVER_FADES,
        },
      ]),
    }),
  })
}

/** Adds up the widths of the characters, to measure each of them only once. */
function text_width_in(font: string): TextWidth {
  const widths = new Map<string, number>()
  return (text) => {
    let total = 0
    for (const character of text) {
      let width = widths.get(character)
      if (width === undefined) {
        width = echarts.format.getTextRect(character, font).width
        widths.set(character, width)
      }
      total += width
    }
    return total
  }
}

/**
 * A run config's line. echarts' own radar series puts a missing value at the
 * center, where it reads as 0. This one leaves a gap.
 */
function run_config_series(
  { run_config_id, color, dashed }: ChartSeries,
  axes: RadarAxis[],
  size: Size,
): CustomSeriesOption {
  const circle = radar_circle(axes.length, size)
  const points = axes.map(({ values }, i) => {
    const { share } = values[run_config_id]
    return share === null ? null : axis_point(circle, i, axes.length, share)
  })
  return custom_series({
    id: run_config_id,
    name: run_config_id,
    // The tooltip's border. renderItem sets the colors of the line.
    itemStyle: { color },
    // An item for each axis, so the tooltip knows which one the pointer is at.
    data: axes.map((_, i) => i),
    renderItem: ({ dataIndex }) => {
      const point = points[dataIndex]
      return {
        type: "group",
        focus: "series",
        blurScope: "global",
        children: [
          // The first item draws all the lines, so they're under every point.
          ...(dataIndex === 0 ? lines_between(points) : []).map((ends) => ({
            ...line(ends, {
              stroke: color,
              lineWidth: 2,
              lineDash: dashed ? [6, 4] : undefined,
            }),
            silent: true,
          })),
          // Not seen, only pointed at.
          ...half_lines(points, dataIndex).map((ends) =>
            line(ends, { stroke: "transparent", lineWidth: 2 }),
          ),
          ...(point
            ? [
                {
                  type: "circle" as const,
                  shape: { cx: point.x, cy: point.y, r: 4 },
                  style: { fill: "#fff", stroke: color, lineWidth: 2 },
                },
              ]
            : []),
        ],
      }
    },
  })
}

function custom_series(
  option: Partial<CustomSeriesOption>,
): CustomSeriesOption {
  return { ...option, type: "custom", coordinateSystem: "none" }
}

function line(
  [from, to]: [Point, Point],
  style: { stroke: string; lineWidth?: number; lineDash?: number[] },
) {
  return {
    type: "line" as const,
    shape: { x1: from.x, y1: from.y, x2: to.x, y2: to.y },
    style,
  }
}

function tooltip_columns(axes: RadarAxis[]): number {
  return Math.ceil(axes.length / MAX_TOOLTIP_LINES_PER_COLUMN)
}

/**
 * Several columns get narrower to fit in half the window, which leaves room for
 * them on one side of the pointer wherever it is. In a small window they can't.
 * The 30px is for the gap to the pointer and the window's margin.
 */
function tooltip_max_width(axes: RadarAxis[]): string {
  const n_columns = tooltip_columns(axes)
  const widest = n_columns * TOOLTIP_COLUMN_WIDTH
  const narrowest = Math.max(
    TOOLTIP_COLUMN_WIDTH,
    n_columns * MIN_TOOLTIP_COLUMN_WIDTH,
  )
  return `min(90vw, clamp(${narrowest}px, 50vw - 30px, ${widest}px))`
}

/** The run config's values, with the one the pointer is at first. */
function tooltip_html(
  { run_config_id, name, details }: ChartSeries,
  axes: RadarAxis[],
  hovered_axis: number,
): string {
  const value_line = (axis: RadarAxis) => {
    const label = escape_html(axis.name + axis.suffix)
    const value = escape_html(axis.values[run_config_id].text)
    return `<div style="break-inside: avoid;">${label}: <strong>${value}</strong></div>`
  }
  const others = axes.filter((_, i) => i !== hovered_axis)
  return [
    `<div style="font-weight: bold;">${escape_html(name)}</div>`,
    ...details.map((detail) => `<div>${escape_html(detail)}</div>`),
    `<div style="margin: 8px 0; font-size: 14px;">${value_line(axes[hovered_axis])}</div>`,
    `<div style="columns: ${tooltip_columns(axes)}; column-gap: 16px;">${others.map(value_line).join("")}</div>`,
  ].join("")
}
