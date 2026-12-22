import { describe, expect, it } from "vitest"
import { MAX_COLUMNS } from "./compare_url"
import {
  add_slot,
  pick_slot,
  remove_slot,
  reset_slot,
  slots_from_ids,
  type ConfigSlot,
} from "./config_slots"

const ids = (slots: ConfigSlot[]) => slots.map((slot) => slot.run_config_id)

describe("config slots", () => {
  it("adds an empty candidate that opens its list, up to the maximum", () => {
    const added = add_slot(slots_from_ids(["a", "b"]))
    expect(ids(added)).toEqual(["a", "b", null])
    expect(added.map((slot) => slot.open_on_mount)).toEqual([
      false,
      false,
      true,
    ])

    const full = slots_from_ids(Array(MAX_COLUMNS).fill(null))
    expect(add_slot(full)).toBe(full)
  })

  it("never reuses the key of a slot that's still there", () => {
    let slots = slots_from_ids(["a", "b", "c"])
    slots = add_slot(remove_slot(slots, 1))
    expect(new Set(slots.map((slot) => slot.key)).size).toBe(3)
  })

  it("removes a candidate, and empties the last one", () => {
    const removed = remove_slot(slots_from_ids(["a", "b", "c"]), 1)
    expect(ids(removed)).toEqual(["a", "c"])

    const emptied = remove_slot(removed, 2)
    expect(ids(emptied)).toEqual(["a", null])
    expect(emptied[1].key).not.toBe(2)
  })

  it("keeps the dropdown on a pick, and gives a new one on a reset", () => {
    const slots = slots_from_ids(["a", null])
    expect(pick_slot(slots, 1, "b")[1]).toMatchObject({
      key: 1,
      run_config_id: "b",
    })

    const reset = reset_slot(slots, 1, "b")
    expect(ids(reset)).toEqual(["a", "b"])
    expect(reset[1].key).not.toBe(1)
  })
})
