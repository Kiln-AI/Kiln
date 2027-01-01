// @vitest-environment jsdom
// Which requirements are shown depends on the run's tags. Each has to keep its own
// rating when others come and go.
import { cleanup, fireEvent, render } from "@testing-library/svelte"
import { tick } from "svelte"
import { writable } from "svelte/store"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { RatingOption, RatingType, TaskRun } from "$lib/types"

const { PATCH } = vi.hoisted(() => ({ PATCH: vi.fn() }))
vi.mock("$lib/api_client", () => ({
  client: { GET: vi.fn(async () => ({ data: [] })), PATCH },
}))
vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))
vi.mock("$app/navigation", () => ({ beforeNavigate: vi.fn(), goto: vi.fn() }))
vi.mock("$lib/utils/leaving", () => ({ track_leaving: () => () => false }))

const options = writable<Record<string, { options: RatingOption[] }>>({})
vi.mock("$lib/stores/rating_options_store", () => ({
  rating_options_by_task_composite_id: options,
  load_rating_options: vi.fn(async () => {}),
}))

const RunSidebar = (await import("./run_sidebar.svelte")).default

/** A requirement that shows for the tag with its own name. */
const option = (name: string, type: RatingType = "pass_fail") =>
  ({
    requirement: { id: `named::${name}`, name, type, instruction: "" },
    show_for_all: false,
    show_for_tags: [name],
  }) as unknown as RatingOption

type Ratings = Record<string, { value: number; type: RatingType }>

const run = (tags: string[], ratings: Ratings = {}, id = "run1") =>
  ({
    id,
    tags,
    output: { rating: { value: null, requirement_ratings: ratings } },
  }) as unknown as TaskRun

function set_options(...list: RatingOption[]) {
  options.set({ "project1:task1": { options: list } })
}

/** The requirements that are shown, each with the rating it shows. */
function shown(container: HTMLElement) {
  const cells = [...container.querySelectorAll(".grid > div")]
  return Object.fromEntries(
    cells.flatMap((cell, i) => {
      const label = cell.textContent?.trim().split(":")[0] ?? ""
      if (!["tone", "facts"].includes(label)) return []
      const picked = cells[i + 1].querySelector(".btn-secondary")
      const stars = [
        ...cells[i + 1].querySelectorAll<HTMLInputElement>(".mask-star-2"),
      ]
      const star = stars.findIndex((input) => input.checked)
      return [[label, picked?.textContent?.trim() ?? (star + 1 || null)]]
    }),
  )
}

async function rate(container: HTMLElement, name: string, rating: string) {
  const cells = [...container.querySelectorAll(".grid > div")]
  const label = cells.findIndex((c) => c.textContent?.includes(`${name}:`))
  const controls = [
    ...cells[label + 1].querySelectorAll<HTMLElement>("button, .mask-star-2"),
  ]
  const control = controls.find(
    (c, i) => c.textContent?.trim() === rating || `${i + 1}` === rating,
  )
  await fireEvent.click(control!)
  await tick()
}

/** What the last save sent. */
const sent = () => PATCH.mock.lastCall![1].body.output.rating

function open(first_run: TaskRun) {
  const { container, component } = render(RunSidebar, {
    props: {
      project_id: "project1",
      task: { id: "task1", name: "Task" } as never,
      run: first_run,
    },
  })
  const set_run = async (next: TaskRun) => {
    component.$set({ run: next })
    await tick()
  }
  return { container, set_run }
}

beforeEach(() => {
  PATCH.mockReset()
  PATCH.mockResolvedValue({ data: run([]) })
  set_options(option("tone"), option("facts"))
})
afterEach(() => cleanup())

describe("RunSidebar's ratings", () => {
  it.each<{ type: RatingType; rating: string; label: unknown; value: number }>([
    { type: "pass_fail", rating: "Fail", label: "Fail", value: 0 },
    {
      type: "pass_fail_critical",
      rating: "Critical",
      label: "Critical",
      value: -1,
    },
    { type: "five_star", rating: "4", label: 4, value: 4 },
  ])(
    "stay with their requirement when a tag brings in another one: $type",
    async ({ type, rating, label, value }) => {
      set_options(option("tone", type), option("facts", type))
      const { container, set_run } = open(run(["facts"]))
      await rate(container, "facts", rating)
      const facts = { "named::facts": { value, type } }
      expect(sent().requirement_ratings).toEqual(facts)

      await set_run(run(["facts", "tone"], facts))
      expect(shown(container)).toEqual({ tone: null, facts: label })
      await rate(container, "tone", rating)
      expect(sent().requirement_ratings).toEqual({
        "named::tone": { value, type },
        ...facts,
      })

      await set_run(run(["facts"], facts))
      expect(shown(container)).toEqual({ facts: label })
    },
  )

  it("shows a stored rating when a tag brings its requirement in, and doesn't clear it", async () => {
    const ratings: Ratings = { "named::tone": { value: 1, type: "pass_fail" } }
    const { container, set_run } = open(run(["facts"], ratings))
    expect(shown(container)).toEqual({ facts: null })
    await set_run(run(["facts", "tone"], ratings))
    expect(shown(container)).toEqual({ tone: "Pass", facts: null })
    await rate(container, "facts", "Pass")
    expect(sent().requirement_ratings).toMatchObject(ratings)
  })

  it("shows a stored rating whose requirement is only known later", async () => {
    set_options(option("facts"))
    const ratings: Ratings = { "named::tone": { value: 0, type: "pass_fail" } }
    const { container } = open(run(["facts", "tone"], ratings))
    await rate(container, "facts", "Pass")
    set_options(option("tone"), option("facts"))
    await tick()
    expect(shown(container)).toEqual({ tone: "Fail", facts: "Pass" })
  })

  it("doesn't show a stored rating of another type", () => {
    const { container } = open(
      run(["tone"], { "named::tone": { value: 1, type: "five_star" } }),
    )
    expect(shown(container)).toEqual({ tone: null })
  })

  it("keeps what was picked while the server still has the old rating", async () => {
    const ratings: Ratings = { "named::tone": { value: 1, type: "pass_fail" } }
    const { container, set_run } = open(run(["tone"], ratings))
    await rate(container, "tone", "Fail")
    await set_run(run(["tone"], ratings))
    expect(shown(container)).toEqual({ tone: "Fail" })
  })

  it("clears a rating that is picked again", async () => {
    const ratings: Ratings = { "named::tone": { value: 1, type: "pass_fail" } }
    const { container } = open(run(["tone"], ratings))
    await rate(container, "tone", "Pass")
    expect(shown(container)).toEqual({ tone: null })
    expect(sent().requirement_ratings).toEqual({ "named::tone": null })
  })

  it("keeps the overall rating beside them when a tag changes", async () => {
    const { container, set_run } = open(run(["facts"]))
    const overall = () => {
      const stars = [...container.querySelectorAll(".mask-star-2")].slice(-5)
      return stars.findIndex((star) => (star as HTMLInputElement).checked) + 1
    }
    await fireEvent.click([...container.querySelectorAll(".mask-star-2")][2])
    expect(sent().value).toBe(3)
    await set_run(run(["facts", "tone"]))
    expect(overall()).toBe(3)
    await rate(container, "tone", "Pass")
    expect(sent().value).toBe(3)
  })

  it("starts over for another run", async () => {
    const { container, set_run } = open(run(["tone"]))
    await rate(container, "tone", "Pass")
    await set_run(run(["tone"], {}, "run2"))
    expect(shown(container)).toEqual({ tone: null })
  })
})
