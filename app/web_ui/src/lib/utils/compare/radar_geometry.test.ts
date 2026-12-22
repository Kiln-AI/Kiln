import { describe, expect, it } from "vitest"
import {
  axis_point,
  fit_label,
  half_lines,
  LABEL_LINE_HEIGHT,
  lines_between,
  radar_circle,
  radar_height,
  radar_labels,
  tooltip_corner,
  type RadarLabel,
} from "./radar_geometry"

const CHARACTER_WIDTH = 7
const text_width = (text: string) => text.length * CHARACTER_WIDTH

const circle = { cx: 100, cy: 100, radius: 50 }

describe("axis_point", () => {
  it.each([
    { axis: 0, share: 1, x: 100, y: 50 },
    { axis: 1, share: 1, x: 50, y: 100 },
    { axis: 2, share: 0.5, x: 100, y: 125 },
    { axis: 3, share: 0, x: 100, y: 100 },
  ])("puts axis $axis of 4 at $x, $y", ({ axis, share, x, y }) => {
    const point = axis_point(circle, axis, 4, share)
    expect(point.x).toBeCloseTo(x)
    expect(point.y).toBeCloseTo(y)
  })
})

describe("lines_between", () => {
  const [a, b, c, d] = [1, 2, 3, 4].map((x) => ({ x, y: 0 }))

  it("joins each point to the next, and the last to the first", () => {
    expect(lines_between([a, b, c])).toEqual([
      [a, b],
      [b, c],
      [c, a],
    ])
  })

  it("draws nothing to or across a missing point", () => {
    expect(lines_between([a, null, c, d])).toEqual([
      [c, d],
      [d, a],
    ])
  })
})

describe("half_lines", () => {
  const [a, b, c] = [0, 10, 20].map((x) => ({ x, y: 0 }))

  it("goes halfway to the points on both sides, around the circle", () => {
    expect(half_lines([a, b, c], 0)).toEqual([
      [a, { x: 10, y: 0 }],
      [a, { x: 5, y: 0 }],
    ])
    expect(half_lines([a, b, c], 2)).toEqual([
      [c, { x: 15, y: 0 }],
      [c, { x: 10, y: 0 }],
    ])
  })

  it("has none to or from a missing point", () => {
    expect(half_lines([a, null, c], 0)).toEqual([[a, { x: 10, y: 0 }]])
    expect(half_lines([a, null, c], 1)).toEqual([])
  })
})

describe("radar_height", () => {
  it("fits the circle when the width limits it", () => {
    const size = { width: 540, height: radar_height(8, 540) }
    const { radius } = radar_circle(8, size)
    expect(size.height).toBeLessThan(radar_height(8, 1600))
    // The circle is as large as in a taller chart.
    expect(radius).toBe(radar_circle(8, { ...size, height: 900 }).radius)
  })

  it("grows for more labels than fit beside the circle", () => {
    expect(radar_height(60, 540)).toBeGreaterThan(radar_height(8, 1600))
  })
})

describe("tooltip_corner", () => {
  const circle = { cx: 400, cy: 250, radius: 180 }
  const tooltip = { width: 340, height: 300 }
  const area = { left: -300, right: 1200, top: -200, bottom: 800 }

  it.each([
    { side: "right", pointer: 300, x: 600 },
    { side: "right", pointer: 396, x: 600 },
    { side: "right", pointer: 404, x: 600 },
    { side: "left", pointer: 500, x: -140 },
  ])("is $side of the circle for a pointer at $pointer", ({ pointer, x }) => {
    const corner = tooltip_corner({ x: pointer, y: 250 }, tooltip, circle, area)
    expect(corner).toEqual({ x, y: 100 })
  })

  it("covers part of the circle, but not the pointer, to stay in the area", () => {
    const narrow = { ...area, left: 0, right: 800 }
    const x = (pointer: number) =>
      tooltip_corner({ x: pointer, y: 250 }, tooltip, circle, narrow).x
    expect(x(300)).toBe(460)
    expect(x(500)).toBe(0)
  })

  it.each([
    { side: "right", pointer: 566, cx: 436, x: 600 },
    { side: "left", pointer: 874, cx: 1004, x: 228 },
  ])(
    "is on the pointer's side when only the $side has room",
    ({ pointer, cx, x }) => {
      const corner = tooltip_corner(
        { x: pointer, y: 450 },
        { width: 612, height: 452 },
        { cx, cy: 450, radius: 144 },
        { left: 8, right: 1432, top: 8, bottom: 892 },
      )
      expect(corner).toEqual({ x, y: 224 })
    },
  )

  it("never covers the pointer at its widest in a 1280px window", () => {
    const wide_area = { left: 8, right: 1272, top: 8, bottom: 892 }
    const size = { width: 610, height: 452 }
    for (let x = wide_area.left; x <= wide_area.right; x += 1) {
      const pointer = { x, y: 450 }
      const corner = tooltip_corner(
        pointer,
        size,
        { ...circle, cx: 500 },
        wide_area,
      )
      const covers = corner.x <= x && x <= corner.x + size.width
      expect(covers).toBe(false)
    }
  })

  it("stays in an area with no room beside the pointer", () => {
    const phone = { left: 0, right: 360, top: 0, bottom: 320 }
    const corner = (y: number) =>
      tooltip_corner({ x: 200, y }, tooltip, { ...circle, cx: 180 }, phone)
    expect(corner(10)).toEqual({ x: 0, y: 0 })
    expect(corner(310)).toEqual({ x: 0, y: 20 })
  })
})

describe("fit_label", () => {
  const fit = (name: string, suffix: string, characters: number, n: number) =>
    fit_label(name, suffix, characters * CHARACTER_WIDTH, n, text_width)

  it.each([
    {
      name: "wraps between words",
      args: ["Follows refund policy", "", 14, 3],
      expected: ["Follows refund", "policy"],
    },
    {
      name: "cuts a name that's too long",
      args: ["Explains every step of the process", "", 14, 2],
      expected: ["Explains every", "step of the p…"],
    },
    {
      name: "keeps the score's name when it cuts",
      args: ["Tone and style guide", ": Warmth", 16, 1],
      expected: ["Tone an…: Warmth"],
    },
    {
      name: "cuts both when the score's name is too long by itself",
      args: ["Tone", ": A long score name", 10, 1],
      expected: ["Tone: A l…"],
    },
    {
      name: "breaks a word that's longer than a line",
      args: ["responseformat", "", 8, 3],
      expected: ["response", "format"],
    },
    {
      name: "breaks a long word after its punctuation",
      args: ["refund_policy-check/v2", "", 9, 3],
      expected: ["refund_", "policy-", "check/v2"],
    },
  ] as {
    name: string
    args: [string, string, number, number]
    expected: string[]
  }[])("$name", ({ args, expected }) => {
    expect(fit(...args)).toEqual(expected)
  })
})

describe("radar_labels", () => {
  function box(label: RadarLabel) {
    const width = Math.max(...label.lines.map(text_width))
    const height = label.lines.length * LABEL_LINE_HEIGHT
    const left = {
      left: label.x,
      center: label.x - width / 2,
      right: label.x - width,
    }[label.align]
    return {
      left,
      right: left + width,
      top: label.y - height / 2,
      bottom: label.y + height / 2,
    }
  }

  // Labels wrap up to 16 axes, and take one line each from 17.
  const n_axes = [5, 6, 9, 12, 15, 16, 17, 18, 25, 38, 60, 100]
  const cases = [360, 652, 780, 1600].flatMap((width) =>
    n_axes.map((n) => ({ n, width })),
  )

  it.each(cases)(
    "keeps $n long labels apart and inside a chart $width wide",
    ({ n, width }) => {
      const axes = Array.from({ length: n }, (_, i) => ({
        name: `Explains step ${i} of the return process to the customer`,
        suffix: i % 3 === 0 ? ": Warmth" : "",
      }))
      const size = { width, height: radar_height(n, width) }
      const boxes = radar_labels(axes, size, text_width).map(box)
      const { cx, cy, radius } = radar_circle(n, size)

      const rounding = 0.01
      boxes.forEach((a, i) => {
        expect(a.left).toBeGreaterThanOrEqual(0)
        expect(a.right).toBeLessThanOrEqual(size.width)
        expect(a.top).toBeGreaterThanOrEqual(0)
        expect(a.bottom).toBeLessThanOrEqual(size.height)
        for (const b of boxes.slice(i + 1)) {
          const overlaps =
            a.left < b.right - rounding &&
            b.left < a.right - rounding &&
            a.top < b.bottom - rounding &&
            b.top < a.bottom - rounding
          expect(overlaps).toBe(false)
        }
        // The nearest point of the label isn't in the middle of the chart.
        const dx = Math.max(a.left - cx, cx - a.right, 0)
        const dy = Math.max(a.top - cy, cy - a.bottom, 0)
        expect(Math.hypot(dx, dy)).toBeGreaterThan(radius * 0.8)
      })
    },
  )

  it("draws a line to a label that moved, and to no other", () => {
    const axes = (n: number) =>
      Array.from({ length: n }, () => ({ name: "Refunds", suffix: "" }))
    const leaders = (n: number) =>
      radar_labels(
        axes(n),
        { width: 780, height: radar_height(n, 780) },
        text_width,
      ).filter(({ leader }) => leader !== null)
    expect(leaders(6)).toHaveLength(0)
    expect(leaders(40).length).toBeGreaterThan(0)
  })
})
