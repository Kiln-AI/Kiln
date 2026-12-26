import { describe, expect, it } from "vitest"
import { spread_boxes, type Box } from "./spread_boxes"

const sized = (size: number, centers: number[]): Box[] =>
  centers.map((center) => ({ center, size }))
const wide = { gap: 0, min: -1000, max: 1000 }

describe("spread_boxes", () => {
  it.each<{
    name: string
    centers: number[]
    options: Parameters<typeof spread_boxes>[1]
    expected: number[]
  }>([
    {
      name: "leaves boxes that are apart where they are",
      centers: [10, 40],
      options: wide,
      expected: [10, 40],
    },
    {
      name: "moves two that overlap by the same amount",
      centers: [10, 20],
      options: wide,
      expected: [5, 25],
    },
    {
      name: "keeps the gap between them",
      centers: [10, 20],
      options: { ...wide, gap: 6 },
      expected: [2, 28],
    },
    {
      name: "keeps the order of boxes in the same place",
      centers: [50, 50, 50],
      options: wide,
      expected: [30, 50, 70],
    },
    {
      name: "pushes a neighbor only as far as it has to",
      centers: [0, 10, 100],
      options: wide,
      expected: [-5, 15, 100],
    },
    {
      name: "returns the centers in the order of the input",
      centers: [40, 10],
      options: wide,
      expected: [40, 10],
    },
    {
      name: "stays above max",
      centers: [80, 98],
      options: { ...wide, max: 100 },
      expected: [70, 90],
    },
    {
      name: "stays below min",
      centers: [2, 4],
      options: { ...wide, min: 0 },
      expected: [10, 30],
    },
    {
      name: "runs past max when the boxes don't fit",
      centers: [5, 5, 5],
      options: { gap: 0, min: 0, max: 30 },
      expected: [10, 30, 50],
    },
  ])("$name", ({ centers, options, expected }) => {
    expect(spread_boxes(sized(20, centers), options)).toEqual(expected)
  })

  it("spreads boxes of different sizes", () => {
    const boxes = [
      { center: 50, size: 40 },
      { center: 50, size: 20 },
    ]
    const [first, second] = spread_boxes(boxes, wide)
    expect(second - first).toBe(30)
  })

  it("returns nothing for no boxes", () => {
    expect(spread_boxes([], wide)).toEqual([])
  })
})
