<script lang="ts">
  import LineageEdges from "$lib/components/lineage/lineage_edges.svelte"
  import LineageGlyph from "$lib/components/lineage/lineage_glyph.svelte"
  import { DIMMED_OPACITY, GLYPH } from "$lib/utils/lineage/lineage_glyph"
  import type {
    ChangeKind,
    LineageStatus,
  } from "$lib/utils/lineage/lineage_graph"
  import {
    edge_path_groups,
    LAYOUT,
    layout_edge_between,
    type LayoutConfig,
  } from "$lib/utils/lineage/lineage_layout"

  type Place = { row: number; column: number }
  type Experiment = Place & {
    changed: ChangeKind[]
    /** What it changes, then what's merged into it. */
    parents: string[]
  }

  // The places follow Experiment Evolution's layout: each experiment is a row
  // after its parents, and a parent is centered over its children. That page
  // runs from top to bottom and this graphic from left to right, so x and y are
  // swapped when it's drawn.
  const TODAY: Place = { row: 0, column: 2.375 }
  const EXPERIMENTS: Record<string, Experiment> = {
    a1: { row: 1, column: 0.75, changed: ["prompt"], parents: ["today"] },
    a2: { row: 2, column: 1.5, changed: ["prompt", "skills"], parents: ["a1"] },
    a3: { row: 3, column: 1.5, changed: ["skills"], parents: ["a2"] },
    merged: {
      row: 4,
      column: 1.5,
      changed: ["prompt", "tools"],
      parents: ["a3", "b2"],
    },
    best: { row: 5, column: 2, changed: ["tools"], parents: ["merged"] },
    b1: { row: 1, column: 4, changed: ["tools"], parents: ["today"] },
    b2: { row: 2, column: 4, changed: ["prompt", "tools"], parents: ["b1"] },
    b3: { row: 3, column: 4, changed: ["model"], parents: ["b2"] },
    b4: { row: 4, column: 4, changed: ["tools", "settings"], parents: ["b3"] },
    cheapest: { row: 5, column: 4, changed: ["settings"], parents: ["b4"] },
    dead_end_1: { row: 1, column: 3, changed: ["model"], parents: ["today"] },
    dead_end_2: { row: 2, column: 0, changed: ["settings"], parents: ["a1"] },
    dead_end_3: { row: 5, column: 1, changed: ["model"], parents: ["merged"] },
  }
  const DEAD_ENDS = new Set(["dead_end_1", "dead_end_2", "dead_end_3"])
  const LAST_ROW = 5
  const LAST_COLUMN = 4

  const SCALE = 1.5
  // Rows are further apart than on the page, so that 14 squares fill the column.
  const GRID: LayoutConfig = { ...LAYOUT, row_height: 36 }
  const COLUMN_WIDTH = GRID.node + GRID.col_gap
  // Room for "Today", which is wider than its square, and for the endings' labels.
  const LEFT = 8
  const RIGHT = 80
  const WIDTH = LEFT + SCALE * (LAST_ROW * GRID.row_height + GRID.node) + RIGHT
  const HEIGHT = SCALE * (LAST_COLUMN * COLUMN_WIDTH + GRID.node)

  const places: Record<string, Place> = { today: TODAY, ...EXPERIMENTS }
  const experiments = Object.entries(EXPERIMENTS).map(([id, experiment]) => ({
    id,
    ...experiment,
    dead_end: DEAD_ENDS.has(id),
  }))

  /** The top left of a square on the page, which is what its edges take. */
  function on_page({ row, column }: Place): { x: number; y: number } {
    return { x: column * COLUMN_WIDTH, y: row * GRID.row_height }
  }

  /** The top left of a square in this graphic, before it's scaled. */
  function in_graphic(place: Place): { x: number; y: number } {
    const { x, y } = on_page(place)
    return { x: y, y: x }
  }

  const edges = experiments.flatMap(({ id, parents, dead_end, ...place }) =>
    parents.map((parent, index) => ({
      ...layout_edge_between(
        `${parent}->${id}`,
        index === 0,
        on_page(places[parent]),
        on_page(place),
        GRID,
      ),
      dead_end,
    })),
  )
  const edge_paths = edge_path_groups(
    edges,
    new Set(edges.filter(({ dead_end }) => !dead_end).map(({ id }) => id)),
  )

  const squares: {
    x: number
    y: number
    status: LineageStatus
    opacity: number
  }[] = [
    { ...in_graphic(TODAY), status: { type: "starting_point" }, opacity: 1 },
    ...experiments.map(({ changed, dead_end, ...place }) => ({
      ...in_graphic(place),
      status: { type: "changed" as const, kinds: changed },
      opacity: dead_end ? DIMMED_OPACITY : 1,
    })),
  ]

  /** The baseline of a label, `dx` and `dy` px from the top left of a square. */
  function label(
    text: string,
    place: Place,
    dx: number,
    dy: number,
    anchor = "start",
  ) {
    const { x, y } = in_graphic(place)
    return { text, x: LEFT + SCALE * x + dx, y: SCALE * y + dy, anchor }
  }
  const labels = [
    label("Today", TODAY, 10.5, 37, "middle"),
    label("Best quality", EXPERIMENTS.best, 31, 15),
    label("Cheapest", EXPERIMENTS.cheapest, 31, 15),
  ]
</script>

<svg
  viewBox="0 0 {WIDTH} {HEIGHT}"
  class="h-auto w-full"
  style="max-width: {WIDTH}px;"
  role="img"
  aria-label="Experiments branch from your agent and merge into better versions."
>
  <defs>
    <clipPath id="experiment-graphic-clip" clipPathUnits="userSpaceOnUse">
      <rect
        width={GLYPH.graph.size}
        height={GLYPH.graph.size}
        rx={GLYPH.graph.radius}
      />
    </clipPath>
  </defs>
  <g transform="translate({LEFT} 0) scale({SCALE})">
    <!-- Swaps x and y. -->
    <g transform="matrix(0 1 1 0 0 0)">
      <LineageEdges paths={edge_paths} />
    </g>
    {#each squares as { x, y, status, opacity }}
      <g
        transform="translate({x} {y})"
        clip-path="url(#experiment-graphic-clip)"
        {opacity}
      >
        <LineageGlyph {status} glyph={GLYPH.graph} />
      </g>
    {/each}
  </g>
  {#each labels as { text, x, y, anchor }}
    <text {x} {y} text-anchor={anchor} class="text-xs fill-gray-500"
      >{text}</text
    >
  {/each}
</svg>
