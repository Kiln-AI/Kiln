/** A label's place along one axis, such as its height down a chart. */
export type Box = { center: number; size: number }

/**
 * New centers for boxes, so that none overlap. They keep their order and move
 * as little as possible. Boxes that don't all fit run past `max`.
 */
export function spread_boxes(
  boxes: Box[],
  { gap, min, max }: { gap: number; min: number; max: number },
): number[] {
  const order = boxes
    .map((_, i) => i)
    .sort((a, b) => boxes[a].center - boxes[b].center)

  // With the space the boxes before it take subtracted, a box only has to start
  // no earlier than the one before it. Averaging each run that breaks that is
  // least-squares isotonic regression (pool adjacent violators).
  let taken = 0
  const pools: { sum: number; count: number }[] = []
  const mean = (pool: { sum: number; count: number }) => pool.sum / pool.count
  for (const i of order) {
    const { center, size } = boxes[i]
    pools.push({ sum: center - size / 2 - taken, count: 1 })
    taken += size + gap
    while (
      pools.length > 1 &&
      mean(pools[pools.length - 2]) > mean(pools[pools.length - 1])
    ) {
      const last = pools.pop()!
      pools[pools.length - 1].sum += last.sum
      pools[pools.length - 1].count += last.count
    }
  }

  const last_start = max - (taken - gap)
  const starts = pools.flatMap((pool) =>
    Array<number>(pool.count).fill(
      Math.max(min, Math.min(mean(pool), last_start)),
    ),
  )
  const centers = Array<number>(boxes.length)
  let before = 0
  order.forEach((i, position) => {
    const { size } = boxes[i]
    centers[i] = starts[position] + before + size / 2
    before += size + gap
  })
  return centers
}
