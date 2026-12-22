import type { RowLabel } from "./compare_rows"
import { spread_boxes, type Box } from "./spread_boxes"

export type Point = { x: number; y: number }
export type Size = { width: number; height: number }
export type Circle = { cx: number; cy: number; radius: number }
/** A rectangle, in the chart's coordinates. */
export type Area = { left: number; right: number; top: number; bottom: number }
/** The width of a label's text. */
export type TextWidth = (text: string) => number

export type RadarLabel = Point & {
  lines: string[]
  /** The side of the label that `x` is on. */
  align: "left" | "center" | "right"
  /** From the axis to a label that had to move away from it. */
  leader: [Point, Point] | null
}

export const LABEL_LINE_HEIGHT = 16
const MAX_LABEL_LINES = 3
const LABEL_GAP = 15
const CHART_MARGIN = 4
const ROOM_ABOVE_CIRCLE =
  LABEL_GAP + MAX_LABEL_LINES * LABEL_LINE_HEIGHT + CHART_MARGIN

// Up to this many axes there's room for labels of several lines. Beyond it they
// take one line each, down both sides of the chart.
const MAX_AXES_WITH_WRAPPED_LABELS = 16
const CROWDED_LABEL_GAP = 2

/** Taller only when the labels need it. */
const MAX_CIRCLE_HEIGHT = 500
const MAX_WRAPPED_LABEL_WIDTH = 155
const MAX_ONE_LINE_LABEL_WIDTH = 190

function is_crowded(n_axes: number): boolean {
  return n_axes > MAX_AXES_WITH_WRAPPED_LABELS
}

/** What the circle and the labels beside it share, on each side of the center. */
function room_beside_center(width: number): number {
  return Math.max(0, width / 2 - LABEL_GAP - CHART_MARGIN)
}

function max_label_width(n_axes: number, width: number): number {
  return Math.min(
    is_crowded(n_axes) ? MAX_ONE_LINE_LABEL_WIDTH : MAX_WRAPPED_LABEL_WIDTH,
    room_beside_center(width) / 2,
  )
}

/** The largest radius that leaves room for labels on both sides. */
function max_radius(n_axes: number, width: number): number {
  return room_beside_center(width) - max_label_width(n_axes, width)
}

/** The height for a chart of this width, with room for all its labels. */
export function radar_height(n_axes: number, width: number): number {
  const circle_height = 2 * (max_radius(n_axes, width) + ROOM_ABOVE_CIRCLE)
  const labels_per_side = Math.floor(n_axes / 2) + 1
  const label_lines = is_crowded(n_axes) ? 1 : MAX_LABEL_LINES
  const labels_height =
    labels_per_side * (label_lines * LABEL_LINE_HEIGHT + CROWDED_LABEL_GAP)
  return Math.max(
    labels_height + 2 * LABEL_GAP,
    Math.min(MAX_CIRCLE_HEIGHT, circle_height),
  )
}

/** The largest circle that leaves room for labels all around it. */
export function radar_circle(n_axes: number, { width, height }: Size): Circle {
  return {
    cx: width / 2,
    cy: height / 2,
    radius: Math.max(
      0,
      Math.min(height / 2 - ROOM_ABOVE_CIRCLE, max_radius(n_axes, width)),
    ),
  }
}

/** A point on an axis. The first axis points up, and the rest go left from it. */
export function axis_point(
  { cx, cy, radius }: Circle,
  axis: number,
  n_axes: number,
  share: number,
): Point {
  const angle = Math.PI / 2 + (2 * Math.PI * axis) / n_axes
  return {
    x: cx + radius * share * Math.cos(angle),
    y: cy - radius * share * Math.sin(angle),
  }
}

/** The lines around the circle. An axis with no point has none to it. */
export function lines_between(points: (Point | null)[]): [Point, Point][] {
  return points.flatMap((point, i): [Point, Point][] => {
    const next = points[(i + 1) % points.length]
    return point && next ? [[point, next]] : []
  })
}

/** The halves of those lines that are nearest to one axis. */
export function half_lines(
  points: (Point | null)[],
  axis: number,
): [Point, Point][] {
  const from = points[axis]
  const n = points.length
  return [axis - 1, axis + 1].flatMap((i): [Point, Point][] => {
    const to = points[(i + n) % n]
    return from && to
      ? [[from, { x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 }]]
      : []
  })
}

const TOOLTIP_GAP = 20

/**
 * The top left corner of a tooltip. It's beside the circle, on the side the
 * pointer isn't on, or as far that way as `area` has room for. When it would
 * cover the pointer there, it goes on the other side if that has room.
 */
export function tooltip_corner(
  pointer: Point,
  tooltip: Size,
  { cx, radius }: Circle,
  area: Area,
): Point {
  const last_x = area.right - tooltip.width
  const last_y = area.bottom - tooltip.height
  // Points right above or below the center count as left ones, so the tooltip
  // doesn't switch sides while the pointer is on one.
  const prefers_right = pointer.x < cx + TOOLTIP_GAP
  const right = Math.max(
    pointer.x + TOOLTIP_GAP,
    Math.min(cx + radius + TOOLTIP_GAP, last_x),
  )
  const left = Math.min(
    pointer.x - TOOLTIP_GAP - tooltip.width,
    Math.max(cx - radius - TOOLTIP_GAP - tooltip.width, area.left),
  )
  const fits_right = right <= last_x
  const fits_left = left >= area.left
  const is_right = fits_right === fits_left ? prefers_right : fits_right
  return {
    x: Math.max(area.left, Math.min(is_right ? right : left, last_x)),
    y: Math.max(area.top, Math.min(pointer.y - tooltip.height / 2, last_y)),
  }
}

/** Breaks a word after a "_", "-" or "/" where it can. */
function break_word(
  word: string,
  max_width: number,
  text_width: TextWidth,
): string[] {
  const pieces = [""]
  for (const character of word) {
    const piece = pieces[pieces.length - 1]
    if (piece === "" || text_width(piece + character) <= max_width) {
      pieces[pieces.length - 1] = piece + character
      continue
    }
    const [start] = piece.match(/^.*[-_/]/) ?? [piece]
    const rest = piece.slice(start.length) + character
    if (text_width(rest) <= max_width) {
      pieces.splice(-1, 1, start, rest)
    } else {
      pieces.push(character)
    }
  }
  return pieces
}

function wrap(
  text: string,
  max_width: number,
  text_width: TextWidth,
): string[] {
  const lines: string[] = []
  for (const word of text.trim().split(/\s+/)) {
    const line = lines[lines.length - 1]
    if (line !== undefined && text_width(`${line} ${word}`) <= max_width) {
      lines[lines.length - 1] = `${line} ${word}`
    } else {
      lines.push(...break_word(word, max_width, text_width))
    }
  }
  return lines
}

/**
 * Wraps a name, cutting it short when it's too long. `suffix` is kept whole
 * unless it's too long by itself.
 */
export function fit_label(
  name: string,
  suffix: string,
  max_width: number,
  max_lines: number,
  text_width: TextWidth,
): string[] {
  const whole = wrap(name + suffix, max_width, text_width)
  if (whole.length <= max_lines) return whole

  const characters = [...name]
  const cut_to = (length: number) =>
    wrap(
      `${characters.slice(0, length).join("").trimEnd()}…${suffix}`,
      max_width,
      text_width,
    )
  if (suffix !== "" && cut_to(1).length > max_lines) {
    return fit_label(name + suffix, "", max_width, max_lines, text_width)
  }

  let length = characters.length - 1
  while (length > 0 && cut_to(length).length > max_lines) length -= 1
  return cut_to(length)
}

/** A label at the end of each axis, moved where it would cover another one. */
export function radar_labels(
  axes: RowLabel[],
  size: Size,
  text_width: TextWidth,
): RadarLabel[] {
  const n_axes = axes.length
  const crowded = is_crowded(n_axes)
  const max_width = max_label_width(n_axes, size.width)
  const circle = radar_circle(n_axes, size)
  const reach = circle.radius + LABEL_GAP

  const labels = axes.map(({ name, suffix }, i) => {
    const lines = fit_label(
      name,
      suffix,
      max_width,
      crowded ? 1 : MAX_LABEL_LINES,
      text_width,
    )
    const height = lines.length * LABEL_LINE_HEIGHT
    const { x, y } = axis_point(circle, i, n_axes, reach / circle.radius)
    const side = Math.abs(x - circle.cx) < 1 ? 0 : Math.sign(x - circle.cx)
    // A label above or below the circle grows away from it.
    const center = side === 0 ? y + (Math.sign(y - circle.cy) * height) / 2 : y
    return { lines, height, x, y: center, side }
  })

  const centers = labels.map(({ y }) => y)
  for (const side of [-1, 1]) {
    // The labels above and below the circle are next to both sides.
    const on_side = labels.flatMap((label, i) =>
      label.side === side || label.side === 0 ? [i] : [],
    )
    const spread = spread_boxes(
      on_side.map(
        (i): Box => ({ center: labels[i].y, size: labels[i].height }),
      ),
      {
        gap: CROWDED_LABEL_GAP,
        min: CHART_MARGIN,
        max: size.height - CHART_MARGIN,
      },
    )
    on_side.forEach((i, position) => {
      const moved = spread[position]
      const outwards = Math.sign(labels[i].y - circle.cy)
      // Moved for both sides, it takes the place further out.
      if (labels[i].side !== 0 || (moved - centers[i]) * outwards > 0) {
        centers[i] = moved
      }
    })
  }

  return labels.map(({ lines, x, y, side }, i): RadarLabel => {
    const moved_y = centers[i]
    if (side === 0) {
      return { lines, x, y: moved_y, align: "center", leader: null }
    }
    // Far enough out not to cover the circle at its new height.
    const from_center = Math.sqrt(
      Math.max(0, reach ** 2 - (moved_y - circle.cy) ** 2),
    )
    const label_x =
      circle.cx + side * Math.max(Math.abs(x - circle.cx), from_center)
    const has_moved = Math.abs(moved_y - y) > LABEL_LINE_HEIGHT / 4
    return {
      lines,
      x: label_x,
      y: moved_y,
      align: side > 0 ? "left" : "right",
      leader: has_moved
        ? [
            axis_point(circle, i, n_axes, 1),
            { x: label_x - side * 4, y: moved_y },
          ]
        : null,
    }
  })
}
