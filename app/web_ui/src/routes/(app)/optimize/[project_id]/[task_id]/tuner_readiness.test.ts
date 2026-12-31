import { describe, expect, expectTypeOf, it } from "vitest"
import type { Eval, Spec, Task } from "$lib/types"
import { demo_eval } from "$lib/utils/compare/__tests__/comparison_fixtures"
import { make_agent_config } from "$lib/utils/lineage/__tests__/lineage_fixtures"
import type { EvalJudgesTarget } from "$lib/utils/link_builder"
import { tuner_readiness, type TunerReadiness } from "./tuner_readiness"

const task = (default_run_config_id: string | null = null) =>
  ({ id: "task1", default_run_config_id }) as Task

describe("the run config the tuner starts from", () => {
  const older = make_agent_config({
    id: "rc_1",
    name: "Older",
    created_at: "2026-01-01T10:00:00Z",
  })
  const newer = make_agent_config({
    id: "rc_2",
    name: "Newer",
    created_at: "2026-01-02T10:00:00Z",
  })
  const start_from = (...args: Parameters<typeof tuner_readiness>) =>
    tuner_readiness(...args).start_from

  it("is the task's default", () => {
    expect(start_from(task("rc_1"), [older, newer], [], [])).toEqual({
      name: "Older",
      is_default: true,
    })
  })

  it.each([null, "rc_deleted"])(
    "is the newest when the default is %s",
    (default_id) => {
      const expected = { name: "Newer", is_default: false }
      expect(start_from(task(default_id), [older, newer], [], [])).toEqual(
        expected,
      )
      expect(start_from(task(default_id), [newer, older], [], [])).toEqual(
        expected,
      )
    },
  )

  it("compares times, whatever UTC offset each was written with", () => {
    const later_in_utc = make_agent_config({
      id: "rc_3",
      name: "Later in UTC",
      created_at: "2026-01-02T08:00:00-08:00",
    })
    expect(start_from(task(), [later_in_utc, newer], [], [])?.name).toBe(
      "Later in UTC",
    )
  })

  it("is the one with the highest ID when two are as new", () => {
    const twin = { ...newer, id: "rc_9", name: "Twin" }
    expect(start_from(task(), [twin, newer], [], [])?.name).toBe("Twin")
    expect(start_from(task(), [newer, twin], [], [])?.name).toBe("Twin")
  })

  it("is null without run configs", () => {
    expect(start_from(task("rc_1"), [], [], [])).toBeNull()
  })
})

describe("the evals", () => {
  const eval_with = (id: string, current_config_id: string | null): Eval =>
    demo_eval(id, [], { current_config_id })
  const spec_of = (eval_id: string, status: Spec["status"]) =>
    ({ id: `spec_${eval_id}`, eval_id, status }) as Spec
  const eval_step = (evals: Eval[] | null, specs: Spec[] | null) =>
    tuner_readiness(task(), [], evals, specs).evals

  const judged = eval_with("judged", "config_1")
  const unjudged = eval_with("unjudged", null)

  it("are ready when an active one has a default judge", () => {
    const specs = [spec_of("judged", "active"), spec_of("unjudged", "active")]
    expect(eval_step([judged, unjudged], specs)).toBe("ready")
  })

  it("count as active without a spec", () => {
    expect(eval_step([judged], [])).toBe("ready")
    expect(eval_step([judged], [spec_of("other", "archived")])).toBe("ready")
  })

  it.each(["future", "deprecated", "archived"] as const)(
    "don't count when their spec is %s",
    (status) => {
      expect(eval_step([judged], [spec_of("judged", status)])).toBe(
        "no_active_eval",
      )
      expect(eval_step([judged, unjudged], [spec_of("judged", status)])).toBe(
        "no_judge",
      )
    },
  )

  it("have no judge when no active one has a default judge", () => {
    expect(eval_step([unjudged], [spec_of("unjudged", "active")])).toBe(
      "no_judge",
    )
  })

  it("name the first active one that needs a judge", () => {
    const needs_judge = (evals: Eval[] | null, specs: Spec[]) =>
      tuner_readiness(task(), [], evals, specs).needs_judge
    const rag = { ...eval_with("rag_eval", null), template: "rag" } as Eval
    const specs = [spec_of("unjudged", "active"), spec_of("rag_eval", "active")]

    expect(needs_judge([unjudged, rag], specs)).toEqual({
      eval_id: "unjudged",
      spec_id: "spec_unjudged",
    })
    expect(
      needs_judge([unjudged, rag], [spec_of("unjudged", "archived")]),
    ).toEqual({ eval_id: "rag_eval", spec_id: null, template: "rag" })

    expect(needs_judge([unjudged, judged], [])).toBeNull()
    expect(needs_judge([judged], [spec_of("judged", "archived")])).toBeNull()
    expect(needs_judge(null, specs)).toBeNull()
  })

  it("always name one when they have no judge", () => {
    type NoJudge = Extract<TunerReadiness, { evals: "no_judge" }>
    expectTypeOf<NoJudge["needs_judge"]>().toEqualTypeOf<EvalJudgesTarget>()
  })

  it("are missing when the task has none", () => {
    expect(eval_step([], [])).toBe("no_active_eval")
  })

  it("are unknown until both they and their specs have loaded", () => {
    expect(eval_step(null, [])).toBe("unknown")
    expect(eval_step([judged], null)).toBe("unknown")
  })
})
