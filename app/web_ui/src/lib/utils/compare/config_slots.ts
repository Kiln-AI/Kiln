import { MAX_COLUMNS, MIN_COLUMNS } from "./compare_url"

/** One run config selector in the header. The first is the baseline. */
export type ConfigSlot = {
  /** A new key gives the slot a new dropdown, with nothing left from the old one. */
  key: number
  run_config_id: string | null
  open_on_mount: boolean
}

function next_key(slots: ConfigSlot[]): number {
  return Math.max(-1, ...slots.map((slot) => slot.key)) + 1
}

export function slots_from_ids(ids: (string | null)[]): ConfigSlot[] {
  return ids.map((run_config_id, key) => ({
    key,
    run_config_id,
    open_on_mount: false,
  }))
}

/** Adds an empty candidate with its list open. */
export function add_slot(slots: ConfigSlot[]): ConfigSlot[] {
  if (slots.length >= MAX_COLUMNS) return slots
  return [
    ...slots,
    { key: next_key(slots), run_config_id: null, open_on_mount: true },
  ]
}

/** Removes a candidate. The last one is emptied instead. */
export function remove_slot(slots: ConfigSlot[], key: number): ConfigSlot[] {
  if (slots.length > MIN_COLUMNS) {
    return slots.filter((slot) => slot.key !== key)
  }
  return reset_slot(slots, key, null)
}

/** Records what was picked in a slot's own dropdown. */
export function pick_slot(
  slots: ConfigSlot[],
  key: number,
  run_config_id: string,
): ConfigSlot[] {
  return slots.map((slot) =>
    slot.key === key ? { ...slot, run_config_id } : slot,
  )
}

/** Sets a slot from outside its dropdown, which starts again from this value. */
export function reset_slot(
  slots: ConfigSlot[],
  key: number,
  run_config_id: string | null,
): ConfigSlot[] {
  return slots.map((slot) =>
    slot.key === key
      ? { key: next_key(slots), run_config_id, open_on_mount: false }
      : slot,
  )
}
