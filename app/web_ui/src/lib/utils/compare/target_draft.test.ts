import { describe, expect, it } from "vitest"
import type { EvalOutputScore } from "$lib/types"
import {
  draft_error,
  draft_target,
  draft_units,
  set_draft_text,
  set_draft_units,
  start_target_drafts,
  target_changes,
  TARGET_SCALES,
  type TargetDraft,
} from "./target_draft"

function draft(
  type: EvalOutputScore["type"],
  target: EvalOutputScore["target"] = null,
): TargetDraft {
  return start_target_drafts([
    { name: "Overall Quality", type, direction: "higher_is_better", target },
  ])[0]
}

const pass_rate = (value: number) => ({ type: "min_pass_rate", value })
const mean = (value: number) => ({ type: "min_mean_score", value })

describe("start_target_drafts", () => {
  it("has a draft for each score that can have a target, in order", () => {
    const drafts = start_target_drafts([
      {
        name: "Overall Quality",
        display_name: "Quality",
        type: "five_star",
        direction: "higher_is_better",
        target: mean(4),
      },
      { name: "Length", type: "five_star", direction: "informational" },
      { name: "Correct", type: "pass_fail", direction: "higher_is_better" },
    ])
    expect(
      drafts.map(({ score_key, score_name, target_type, text }) => ({
        score_key,
        score_name,
        target_type,
        text,
      })),
    ).toEqual([
      {
        score_key: "overall_quality",
        score_name: "Quality",
        target_type: "min_mean_score",
        text: "4.0",
      },
      {
        score_key: "correct",
        score_name: "Correct",
        target_type: "min_pass_rate",
        text: "",
      },
    ])
    expect(target_changes(drafts)).toEqual({})
  })
})

describe("the steps of a target", () => {
  it.each(["pass_fail", "five_star"] as const)(
    "keeps every %s step when it's saved and opened again",
    (type) => {
      const { min, max } = TARGET_SCALES[draft(type).target_type]
      for (let units = min; units <= max; units++) {
        const saved = draft_target(set_draft_units(draft(type), units))
        const reopened = draft(type, saved)
        expect(draft_units(reopened)).toBe(units)
        expect(draft_error(reopened)).toBeNull()
      }
    },
  )

  it.each([
    ["pass_fail", "72", 0.72],
    ["pass_fail", " 100 ", 1],
    ["pass_fail_critical", "1", 0.01],
    ["five_star", "4", 4],
    ["five_star", "4.", 4],
    ["five_star", "1.1", 1.1],
    ["five_star", "5.0", 5],
  ] as const)("reads a %s value typed as '%s'", (type, text, value) => {
    const typed = set_draft_text(draft(type), text)
    expect(draft_error(typed)).toBeNull()
    expect(draft_target(typed)?.value).toBe(value)
  })

  it.each([
    ["pass_fail", "0"],
    ["pass_fail", "101"],
    ["pass_fail", "72.5"],
    ["pass_fail", "-5"],
    ["pass_fail", "most"],
    ["five_star", "1.0"],
    ["five_star", "5.1"],
    ["five_star", "4.55"],
    ["five_star", "4,5"],
  ] as const)("rejects a %s value typed as '%s'", (type, text) => {
    const typed = set_draft_text(draft(type), text)
    expect(draft_error(typed)).toBe(TARGET_SCALES[typed.target_type].error)
    expect(draft_target(typed)).toBeNull()
  })
})

describe("target_changes", () => {
  const changes = (edited: TargetDraft) => target_changes([edited])

  it("has a value that was set, changed or removed", () => {
    expect(changes(set_draft_text(draft("pass_fail"), "90"))).toEqual({
      overall_quality: pass_rate(0.9),
    })
    const stored = draft("pass_fail", pass_rate(0.8))
    expect(changes(set_draft_units(stored, 95))).toEqual({
      overall_quality: pass_rate(0.95),
    })
    expect(changes(set_draft_text(stored, ""))).toEqual({
      overall_quality: null,
    })
  })

  it("has nothing for a value that was typed back", () => {
    const stored = draft("five_star", mean(4))
    expect(changes(set_draft_text(set_draft_text(stored, ""), "4"))).toEqual({})
    expect(changes(set_draft_text(draft("pass_fail"), ""))).toEqual({})
  })

  it.each([0.955, 0.004])(
    "keeps a stored value of %s, between two steps, until it's edited",
    (value) => {
      const stored = draft("pass_fail", pass_rate(value))
      expect(draft_error(stored)).toBeNull()
      expect(draft_target(stored)).toEqual(pass_rate(value))
      expect(changes(stored)).toEqual({})
      expect(changes(set_draft_units(stored, 50))).toEqual({
        overall_quality: pass_rate(0.5),
      })
    },
  )

  it.each([
    [0.995, "100", 1],
    [0.955, "96", 0.96],
  ])(
    "sets the value that a stored %s shows as, when the user picks it",
    (value, shown, picked) => {
      const stored = draft("pass_fail", pass_rate(value))
      expect(stored.text).toBe(shown)
      const expected = { overall_quality: pass_rate(picked) }
      expect(changes(set_draft_units(stored, Number(shown)))).toEqual(expected)
      expect(
        changes(set_draft_text(set_draft_text(stored, ""), shown)),
      ).toEqual(expected)
    },
  )

  it("leaves a target it can't read alone until it's removed or replaced", () => {
    const unreadable = draft("pass_fail", {
      type: "some_future_type",
      value: 3,
    })
    expect(unreadable.unreadable).toBe("kept")
    expect(changes(unreadable)).toEqual({})

    const removed = set_draft_text(unreadable, "")
    expect(removed.unreadable).toBe("replaced")
    expect(changes(removed)).toEqual({ overall_quality: null })
    expect(changes(set_draft_units(removed, 80))).toEqual({
      overall_quality: pass_rate(0.8),
    })
  })
})
