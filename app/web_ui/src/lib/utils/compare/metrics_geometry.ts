import type { Metric } from "./chart_metrics"
import { fit_label, type TextWidth } from "./label_text"
import type { MetricPoint, MetricsChart } from "./pareto_front"
import type { Area, Point, Size } from "./radar_geometry"

/** A number on an axis. */
export type AxisTick = { value: number; text: string }

export type AxisScale = {
  min: number
  max: number
  is_log: boolean
  /** From low to high. */
  ticks: AxisTick[]
}

export type MetricsLayout = {
  size: Size
  /** The part of the chart between the axes. */
  plot: Area
  x_scale: AxisScale
  y_scale: AxisScale
}

/** Where a name goes. */
export type NamePlace = {
  lines: string[]
  box: Area
  /** The side of the box that its text is on. */
  align: "left" | "right"
}

export type NamedDot = Point & {
  names: string[]
  is_front: boolean
  /** A second text, under the names. */
  note: string | null
}

const FRONT_DOT_RADIUS = 6.5
const DOT_RADIUS = 5
export const NAME_LINE_HEIGHT = 17

export const radius_of = ({ is_front }: Pick<NamedDot, "is_front">) =>
  is_front ? FRONT_DOT_RADIUS : DOT_RADIUS

const X_AXIS_HEIGHT = 28
const MIN_ROOM_ABOVE_PLOT = 8
/** From the edge of a point to its name. */
const NAME_GAP = 5
const MAX_NAME_LINES = 2
const TICK_GAP = 12
const MIN_X_TICK_DISTANCE = 72
const MIN_Y_TICK_DISTANCE = 60

/** How far an axis that fits the data goes from its middle, for a span of 1. */
const REACH = 0.54
/** The least that a log axis covers, in powers of 10. */
const MIN_LOG_SPAN = Math.log10(1.2)
/** Digits that are about equally far apart on a log axis. */
const LOG_TICK_DIGITS = [[1], [3], [1, 3], [1, 2, 5], [1, 1.5, 2, 3, 5, 7]]
const LOG_TICK_STEPS = [0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5]

/** The height for a chart of this width. */
export function metrics_height(width: number): number {
  return Math.min(560, Math.max(340, width * 0.44))
}

const round_noise = (value: number) => Number(value.toPrecision(12))

const log_span = (low: number, high: number) => Math.log10(high / low)

/** The smallest step of 1, 2 or 5 that needs `max_steps` at most. */
function round_step(span: number, max_steps: number): number {
  const smallest = round_noise(span / Math.floor(max_steps))
  const magnitude = 10 ** Math.floor(Math.log10(smallest))
  const steps = [1, 2, 5, 10].map((factor) => round_noise(factor * magnitude))
  return steps.find((step) => step >= smallest) ?? smallest
}

/** `values` are all above 0 for a log axis. */
export function axis_scale(
  { limits, format_tick }: Pick<Metric, "limits" | "format_tick">,
  values: number[],
  max_steps: number,
  is_log: boolean,
): AxisScale {
  if (is_log) {
    const { min, max } = log_ends(values, limits)
    const ticks = log_ticks(min, max, max_steps).map((value) => ({
      value,
      text: format_tick(value, last_place(value)),
    }))
    return { min, max, is_log, ticks }
  }

  const { min, max, step } = linear_ends(values, limits, max_steps)
  const n_steps = Math.round((max - min) / step)
  const ticks = Array.from({ length: n_steps + 1 }, (_, i) => {
    const value = round_noise(min + i * step)
    return { value, text: format_tick(value, step) }
  })
  return { min, max, is_log, ticks }
}

/**
 * An axis that starts and ends on a number. A score's axis fits the data, with
 * some room around it. The others start at 0.
 */
function linear_ends(
  values: number[],
  limits: Metric["limits"],
  max_steps: number,
): { min: number; max: number; step: number } {
  const highest_value = Math.max(...values)
  if (!limits) {
    // Some room on the far side, for the name of the last point.
    const highest = highest_value > 0 ? highest_value * 1.04 : 1
    const step = round_step(highest, max_steps)
    const n_steps = Math.ceil(round_noise(highest / step))
    return { min: 0, max: round_noise(n_steps * step), step }
  }

  const lowest_value = Math.min(...values)
  const span = Math.max(highest_value - lowest_value, limits.min_span)
  const middle = (highest_value + lowest_value) / 2
  const reach = span * REACH
  const low = Math.max(limits.lowest, middle - reach)
  const high = Math.min(limits.highest, middle + reach)
  // The limits of a score are whole numbers, so they're on a step of 1 or less.
  const step = Math.min(1, round_step(high - low, max_steps))
  return {
    min: Math.max(
      limits.lowest,
      round_noise(Math.floor(round_noise(low / step)) * step),
    ),
    max: Math.min(
      limits.highest,
      round_noise(Math.ceil(round_noise(high / step)) * step),
    ),
    step,
  }
}

/** A log axis fits the data, with some room around it. */
function log_ends(
  values: number[],
  limits: Metric["limits"],
): { min: number; max: number } {
  const lowest_value = Math.min(...values)
  const highest_value = Math.max(...values)
  const span = Math.max(log_span(lowest_value, highest_value), MIN_LOG_SPAN)
  const middle = Math.sqrt(lowest_value * highest_value)
  const reach = 10 ** (span * REACH)
  return {
    min: Math.max(limits?.lowest ?? 0, middle / reach),
    max: Math.min(limits?.highest ?? Infinity, middle * reach),
  }
}

/** Of the round numbers that aren't too close to each other, the most. */
function log_ticks(min: number, max: number, max_steps: number): number[] {
  const min_distance = log_span(min, max) / max_steps
  const is_apart = (tick: number, i: number, ticks: number[]) =>
    i === 0 || log_span(ticks[i - 1], tick) >= min_distance

  const first_power = Math.floor(Math.log10(min))
  const n_powers = Math.floor(Math.log10(max)) - first_power + 1
  // Not every power of 10 has room when there are many.
  const powers = Array.from(
    { length: n_powers },
    (_, i) => first_power + i,
  ).filter((power) => power % Math.ceil(min_distance) === 0)
  const by_power = LOG_TICK_DIGITS.map((digits) =>
    powers.flatMap((power) => digits.map((digit) => digit * 10 ** power)),
  )
  // On an axis that's shorter than a power of 10, equal steps can fit more.
  const magnitude = 10 ** Math.floor(Math.log10(max - min))
  const by_step = LOG_TICK_STEPS.map((factor) => {
    const step = factor * magnitude
    const first = Math.ceil(min / step)
    const n_steps = Math.floor(max / step) - first + 1
    return Array.from({ length: n_steps }, (_, i) => (first + i) * step)
  })
  return [...by_power, ...by_step]
    .map((ticks) =>
      ticks.map(round_noise).filter((tick) => tick >= min && tick <= max),
    )
    .filter((ticks) => ticks.every(is_apart))
    .reduce((most, ticks) => (ticks.length > most.length ? ticks : most), [])
}

/** The place of a round number's last digit: 0.01 for 0.25, and 10 for 120. */
function last_place(value: number): number {
  const [digits, power] = value.toExponential().split("e")
  const n_decimals = digits.split(".")[1]?.length ?? 0
  return 10 ** (Number(power) - n_decimals)
}

/** The scales, and the room their numbers leave for the plot. */
export function metrics_layout(
  { x, y, points, front, y_reversed, x_log, y_log }: MetricsChart,
  size: Size,
  text_width: TextWidth,
): MetricsLayout {
  const bottom = size.height - X_AXIS_HEIGHT
  const max_height = bottom - MIN_ROOM_ABOVE_PLOT
  const y_scale = axis_scale(
    y,
    points.map((point) => point.y),
    Math.max(2, max_height / MIN_Y_TICK_DISTANCE),
    y_log,
  )
  const x_scale = axis_scale(
    x,
    points.map((point) => point.x),
    Math.max(2, size.width / MIN_X_TICK_DISTANCE),
    x_log,
  )
  const widest = ({ ticks }: AxisScale) =>
    Math.max(0, ...ticks.map(({ text }) => text_width(text)))
  const half_x_tick = widest(x_scale) / 2
  // How high the plot can start with room above each point for its name.
  const tops = front.map((point) => {
    const share = share_of(point.y, y_scale, y_reversed)
    const n_names = Math.min(point.run_config_ids.length, MAX_NAMES_PER_DOT)
    // A single point on the front has a note too.
    const n_lines =
      Math.max(n_names, MAX_NAME_LINES) + (front.length > 1 ? 0 : 1)
    const name_room = FRONT_DOT_RADIUS + NAME_GAP + n_lines * NAME_LINE_HEIGHT
    return Math.ceil((name_room - (1 - share) * bottom) / share)
  })
  return {
    size,
    plot: {
      left: Math.ceil(Math.max(widest(y_scale) + TICK_GAP, half_x_tick)),
      right: Math.floor(size.width - half_x_tick - 2),
      top: Math.max(MIN_ROOM_ABOVE_PLOT, ...tops),
      bottom,
    },
    x_scale,
    y_scale,
  }
}

/** How far along an axis a value is, from the left or from the bottom. */
function share_of(
  value: number,
  { min, max, is_log }: AxisScale,
  is_reversed: boolean,
): number {
  const from_min = is_log
    ? log_span(min, value) / log_span(min, max)
    : (value - min) / (max - min)
  return is_reversed ? 1 - from_min : from_min
}

/** Where a point is drawn. The best values are at the top left. */
export function point_position(
  { x, y }: Pick<MetricPoint, "x" | "y">,
  { x_reversed, y_reversed }: MetricsChart,
  { plot, x_scale, y_scale }: MetricsLayout,
): Point {
  const width = plot.right - plot.left
  const height = plot.bottom - plot.top
  return {
    x: plot.left + share_of(x, x_scale, x_reversed) * width,
    y: plot.bottom - share_of(y, y_scale, y_reversed) * height,
  }
}

/**
 * The line through the points of the front, from left to right. It goes across
 * before it goes up, so every point that's beaten is under it or on it.
 */
export function front_line(front: Point[]): Point[] {
  return front.flatMap((point, i) =>
    i === 0 ? [point] : [{ x: point.x, y: front[i - 1].y }, point],
  )
}

/** The area under the line, which reaches the right side of the plot. */
export function area_under(line: Point[], plot: Area): Point[] {
  const first = line[0]
  const last = line[line.length - 1]
  return [
    { x: first.x, y: plot.bottom },
    ...line,
    { x: plot.right, y: last.y },
    { x: plot.right, y: plot.bottom },
  ]
}

/** Between a name and what's next to it. */
const NAME_SPACING = 3
/** Between two names on a line, so that they don't read as one. */
const NAME_DISTANCE = 12
const MAX_NAMES_PER_DOT = 3

/**
 * Where a name can be. At -1 and 1 it's just past its point, to the left and
 * right or above and below. At 0 it's level with it.
 */
type NameSide = { x: number; y: number }
type NameShape = { max_width: number; max_lines: number }

/** The best first. No point is up and to the left of one on the front. */
const FRONT_NAME_SIDES: NameSide[] = [
  { x: -1, y: -1 },
  { x: -1, y: 0 },
  { x: -1, y: -1.5 },
  { x: -0.5, y: -1 },
  { x: 0, y: -1 },
  { x: 1, y: -1 },
  { x: 1, y: 0 },
  { x: -1, y: 1 },
  { x: 1, y: 1 },
  { x: 1, y: 1.5 },
]
const OTHER_NAME_SIDES: NameSide[] = [{ x: 1, y: 0 }]

/** A name on the front is cut shorter before it's left out. */
const FRONT_NAME_SHAPES: NameShape[] = [
  { max_width: 170, max_lines: MAX_NAME_LINES },
  { max_width: 100, max_lines: MAX_NAME_LINES },
  { max_width: 50, max_lines: 1 },
]
const OTHER_NAME_SHAPES: NameShape[] = [{ max_width: 170, max_lines: 1 }]

const overlap = (a: Area, b: Area) =>
  a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom

const widened = (box: Area, by: number): Area => ({
  ...box,
  left: box.left - by,
  right: box.right + by,
})

function square_around({ x, y }: Point, reach: number): Area {
  return {
    left: x - reach,
    right: x + reach,
    top: y - reach,
    bottom: y + reach,
  }
}

/** The line's parts, which all go straight across or straight up. */
function line_areas(line: Point[]): Area[] {
  return line.slice(1).map((to, i) => ({
    left: Math.min(line[i].x, to.x) - 1,
    right: Math.max(line[i].x, to.x) + 1,
    top: Math.min(line[i].y, to.y) - 1,
    bottom: Math.max(line[i].y, to.y) + 1,
  }))
}

/** The text of a point. With many run configs at one place, it counts them. */
function name_lines(
  { names, note }: NamedDot,
  { max_width, max_lines }: NameShape,
  text_width: TextWidth,
): string[] {
  const shown =
    names.length > MAX_NAMES_PER_DOT
      ? names.slice(0, MAX_NAMES_PER_DOT - 1)
      : names
  return [
    ...shown.flatMap((name) =>
      fit_label(
        name,
        "",
        max_width,
        names.length === 1 ? max_lines : 1,
        text_width,
      ),
    ),
    ...(shown.length < names.length
      ? [`and ${names.length - shown.length} more`]
      : []),
    ...(note ? [note] : []),
  ]
}

/** Stays inside the room's left and right sides. */
function name_box(
  dot: NamedDot,
  side: NameSide,
  { width, height }: Size,
  room: Area,
): Area {
  const gap = radius_of(dot) + NAME_GAP
  const left = dot.x + side.x * (gap + width / 2) - width / 2
  const top = dot.y + side.y * (gap + height / 2) - height / 2
  const inside = Math.max(room.left, Math.min(left, room.right - width))
  return { left: inside, right: inside + width, top, bottom: top + height }
}

/** From a point to the nearest part of an area. */
const distance_to = ({ left, right, top, bottom }: Area, { x, y }: Point) =>
  Math.hypot(Math.max(left - x, 0, x - right), Math.max(top - y, 0, y - bottom))

/**
 * Where each point's names go. They don't cover a point, the line or another
 * name, and they're nearest to their own point. A front name can be nearer to a
 * point that isn't on the front, because the names of those look different.
 * Null for a point whose names have no such place: hovering shows them.
 */
export function place_names(
  dots: NamedDot[],
  line: Point[],
  { size, plot }: MetricsLayout,
  text_width: TextWidth,
): (NamePlace | null)[] {
  const taken: Area[] = [
    ...dots.map((dot) => square_around(dot, radius_of(dot) + 1)),
    ...line_areas(line),
  ]
  const room: Area = {
    left: plot.left + 4,
    right: size.width,
    top: 0,
    bottom: plot.bottom - 2,
  }
  const is_clear = (box: Area) =>
    box.top >= room.top &&
    box.bottom <= room.bottom &&
    !taken.some((area) => overlap(area, widened(box, NAME_SPACING)))

  const half_plot = (plot.right - plot.left) / 2
  function place_name(dot: NamedDot): NamePlace | null {
    const rivals = dots.filter(
      (other) => other !== dot && (other.is_front || !dot.is_front),
    )
    const is_nearest = (box: Area) =>
      rivals.every((rival) => distance_to(box, dot) < distance_to(box, rival))

    const sides = dot.is_front ? FRONT_NAME_SIDES : OTHER_NAME_SIDES
    const shapes = dot.is_front ? FRONT_NAME_SHAPES : OTHER_NAME_SHAPES
    for (const { max_width, max_lines } of shapes) {
      const shape = { max_width: Math.min(max_width, half_plot), max_lines }
      const lines = name_lines(dot, shape, text_width)
      const text_size = {
        width: Math.max(...lines.map(text_width)),
        height: lines.length * NAME_LINE_HEIGHT,
      }
      const box = sides
        .map((side) => name_box(dot, side, text_size, room))
        .find((box) => is_clear(box) && is_nearest(box))
      if (!box) continue
      taken.push(widened(box, NAME_DISTANCE - NAME_SPACING))
      const is_left = (box.left + box.right) / 2 < dot.x
      return { lines, box, align: is_left ? "right" : "left" }
    }
    return null
  }

  const from_the_top = [...dots].sort((a, b) => a.y - b.y)
  const places = new Map(
    [
      // The front first, so that no other name takes its room. From the bottom
      // up, so that a name can go above the ones before it.
      ...from_the_top.filter(({ is_front }) => is_front).reverse(),
      ...from_the_top.filter(({ is_front }) => !is_front),
    ].map((dot) => [dot, place_name(dot)]),
  )
  return dots.map((dot) => places.get(dot) ?? null)
}
