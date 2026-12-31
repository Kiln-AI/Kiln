import { describe, expect, it } from "vitest"
import type { ComparisonRow } from "$lib/types"
import {
  comparison_row,
  NOT_RUN,
  run_cell,
  usage_summary,
} from "./__tests__/comparison_fixtures"
import { demo_metric } from "./__tests__/metric_fixtures"
import {
  chart_metrics,
  default_y_key,
  DEFAULT_X_KEY,
  find_metric,
  has_values,
  metric_options,
  no_points_text,
  scored_run_config_count,
  unshown_notes,
} from "./chart_metrics"

const ids = ["a", "b", "c"]

/** A row with a score for each of `ids`. Null is an eval that wasn't run. */
const row = (
  eval_id: string,
  values: (number | null)[],
  overrides: Partial<ComparisonRow> = {},
) =>
  comparison_row(eval_id, {
    score_name: eval_id,
    cells: Object.fromEntries(
      ids.map((id, i) => [
        id,
        values[i] === null ? NOT_RUN : run_cell(values[i]),
      ]),
    ),
    ...overrides,
  })

const metrics_of = (rows: ComparisonRow[]) => chart_metrics(rows, ids, {})
const tag_metric = (rows: ComparisonRow[], tag = "core") =>
  find_metric(metrics_of(rows), `tag:${tag}`)!
const tagged = { tags: ["core"] }
const N_SCORED = "3 of 3 run configs scored."

describe("chart_metrics", () => {
  it("lists usage, then all evals, then tags in the Evals filter's order, then scores by priority", () => {
    const { usage, by_tag, scores } = metrics_of([
      row("late", [1, 1, 1], { priority: 2, tags: ["tone"] }),
      row("first", [1, 1, 1], { priority: 0, tags: ["orders", "tone"] }),
    ])
    expect(usage.map(({ label }) => label)).toEqual([
      "Cost",
      "Latency",
      "Input Tokens",
      "Output Tokens",
      "Total Tokens",
    ])
    expect(by_tag.map(({ label }) => label)).toEqual([
      "All Evals",
      "Evals Tagged tone",
      "Evals Tagged orders",
    ])
    expect(scores.map(({ label }) => label)).toEqual(["first", "late"])
  })

  it("has the usage of each run config that has any", () => {
    const { usage } = chart_metrics([], ids, {
      a: usage_summary(0.02, 1200),
      b: usage_summary(null, 900),
    })
    expect(usage[0].values).toEqual(new Map([["a", 0.02]]))
    expect(usage[1].values).toEqual(
      new Map([
        ["a", 1200],
        ["b", 900],
      ]),
    )
    expect(usage[0]).toMatchObject({ title: "Avg Cost", better: "lower" })
  })

  it("has no score for an eval that stopped part of the way through", () => {
    const partial = row("e", [0.5, 0.6, 0.7])
    partial.cells.b = run_cell(0.6, { percent_complete: 0.5 })
    expect([...metrics_of([partial]).scores[0].values.keys()]).toEqual([
      "a",
      "c",
    ])
  })

  it.each([
    { direction: "higher_is_better", better: "higher", best: "highest scores" },
    { direction: "lower_is_better", better: "lower", best: "lowest scores" },
    { direction: "informational", better: null, best: "highest scores" },
  ] as const)(
    "takes a score's own direction: $direction",
    ({ direction, better, best }) => {
      const { scores } = metrics_of([row("e", [1, 1, 1], { direction })])
      expect(scores[0]).toMatchObject({ better, best_values: best })
    },
  )

  it.each([
    {
      name: "its eval's name",
      score_name: "Refunds",
      eval_name: "Refunds",
      in_list: { label: "Refunds", description: N_SCORED },
    },
    {
      name: "its eval's name, cut at 32 characters",
      score_name: "Never shows another customer's d",
      eval_name: "Never shows another customer's data",
      in_list: {
        label: "Never shows another customer's data",
        description: N_SCORED,
      },
    },
    {
      name: "its eval's name, cut at a space",
      score_name: "Quotes the full refund deadline",
      eval_name: "Quotes the full refund deadline to customers",
      in_list: {
        label: "Quotes the full refund deadline to customers",
        description: N_SCORED,
      },
    },
    {
      name: "the start of its eval's name",
      score_name: "Right",
      eval_name: "Right answer to the question",
      in_list: {
        label: "Right",
        description: `Right answer to the question\n${N_SCORED}`,
      },
    },
    {
      name: "a name of its own",
      score_name: "Right answer",
      eval_name: "Resolves the issue",
      in_list: {
        label: "Right answer",
        description: `Resolves the issue\n${N_SCORED}`,
      },
    },
  ])(
    "lists a score with $name, and titles it with its eval's name",
    ({ score_name, eval_name, in_list }) => {
      const [score] = metrics_of([
        row("e", [1, 1, 1], { score_name, eval_name }),
      ]).scores
      expect(score).toMatchObject({ ...in_list, title: eval_name })
    },
  )

  it.each([
    { cells: [1, 0, null], text: "2 of 3 run configs scored." },
    { cells: [1, null, null], text: "1 of 3 run configs scored." },
    { cells: [null, null, null], text: "0 of 3 run configs scored." },
  ])("counts the run configs that have a score: $text", ({ cells, text }) => {
    const [score] = metrics_of([row("e", cells)]).scores
    expect(score.description?.split("\n").pop()).toBe(text)
  })

  it("tells apart the scores of one eval", () => {
    const score = (score_name: string) =>
      row("e", [1, 1, 1], {
        eval_name: "Refund policy",
        score_key: score_name,
        score_name,
      })
    const { scores } = metrics_of([score("Refund policy"), score("Refund")])
    expect(scores.map(({ title }) => title)).toEqual([
      "Refund policy: Refund policy",
      "Refund policy: Refund",
    ])
  })
})

describe("the average of a tag", () => {
  const average = (...rows: ComparisonRow[]) => tag_metric(rows).values.get("a")

  it.each([
    { type: "pass_fail", direction: "higher_is_better", score: 0.8, is: 0.8 },
    {
      type: "pass_fail_critical",
      direction: "higher_is_better",
      score: 0.8,
      is: 0.8,
    },
    { type: "five_star", direction: "higher_is_better", score: 4, is: 0.75 },
    { type: "pass_fail", direction: "lower_is_better", score: 0.2, is: 0.8 },
    { type: "five_star", direction: "lower_is_better", score: 2, is: 0.75 },
  ] as const)(
    "puts $score of $type, $direction, at $is",
    ({ type, direction, score, is }) => {
      const only = row("e", [score, null, null], {
        ...tagged,
        score_type: type,
        direction,
      })
      expect(average(only)).toBeCloseTo(is)
    },
  )

  it("weighs every eval the same, whatever its priority, cases and scores", () => {
    const with_scores = (score_key: string, value: number) =>
      row("two", [value, null, null], { ...tagged, score_key })
    expect(
      average(
        row("one", [1, null, null], {
          ...tagged,
          priority: 0,
          dataset_size: 500,
        }),
        with_scores("x", 0.2),
        with_scores("y", 0.4),
      ),
    ).toBeCloseTo((1 + 0.3) / 2)
  })

  it("leaves out informational scores", () => {
    const informational = row("info", [0, null, null], {
      ...tagged,
      direction: "informational",
    })
    expect(average(row("e", [0.8, null, null], tagged), informational)).toBe(
      0.8,
    )
  })

  it("is only for run configs that have run every eval with the tag", () => {
    const { values, limits, title } = tag_metric([
      row("one", [0.6, 0.6, 0.6], tagged),
      row("two", [0.8, null, 0.8], tagged),
      row("untagged", [null, 1, null]),
    ])
    expect([...values.keys()]).toEqual(["a", "c"])
    expect(limits).toMatchObject({ lowest: 0, highest: 1 })
    expect(title).toBe("Avg Score, Evals Tagged core")
  })
})

describe("the average of all evals", () => {
  const all_evals = (rows: ComparisonRow[]) =>
    find_metric(metrics_of(rows), "all_evals")

  it("is only for run configs that have run every eval, tagged or not", () => {
    const metric = all_evals([
      row("tagged", [1, 0.6, 0.6], tagged),
      row("untagged", [4, null, 5], { score_type: "five_star" }),
    ])
    expect(metric).toMatchObject({
      label: "All Evals",
      title: "Avg Score, All Evals",
      description:
        "2 evals in this task.\n2 of 3 run configs have run them all.",
      disabled: false,
      needs_run: "both evals",
      no_values_text: "No run config has run both evals.",
    })
    expect(metric?.values).toEqual(
      new Map([
        ["a", (1 + 0.75) / 2],
        ["c", (0.6 + 1) / 2],
      ]),
    )
  })

  it("can't be picked when no run config has run them all", () => {
    const rows = [row("one", [1, null, null]), row("two", [null, 1, 1])]
    expect(all_evals(rows)).toMatchObject({
      description: "2 evals in this task.\nNo run config has run them all.",
      disabled: true,
    })
  })

  it("says it for a task with one eval", () => {
    expect(all_evals([row("only", [1, 1, null])])).toMatchObject({
      description: "1 eval in this task.\n2 of 3 run configs have run it.",
      needs_run: "the task's only eval",
    })
  })

  it("isn't mixed up with a tag of the same name", () => {
    const rows = [row("e", [1, 1, 1], { tags: ["all_evals"] })]
    const titles = metrics_of(rows).by_tag.map(
      ({ key }) => find_metric(metrics_of(rows), key)?.title,
    )
    expect(titles).toEqual([
      "Avg Score, All Evals",
      "Avg Score, Evals Tagged all_evals",
    ])
  })
})

describe("the evals an average needs", () => {
  it.each([
    [1, "the eval tagged core", "the task's only eval"],
    [2, "both evals tagged core", "both evals"],
    [3, "all 3 evals tagged core", "all 3 evals"],
  ])("has words for %i", (n_evals, of_tag, of_task) => {
    const rows = Array.from({ length: n_evals }, (_, i) =>
      row(`e${i}`, [1, null, null], tagged),
    )
    const [all_evals, tag] = metrics_of(rows).by_tag
    expect(tag.needs_run).toBe(of_tag)
    expect(all_evals.needs_run).toBe(of_task)
  })
})

describe("the subtitle of a tag", () => {
  const subtitle = (...values: (number | null)[][]) => {
    const metric = tag_metric(values.map((v, i) => row(`e${i}`, v, tagged)))
    return { text: metric.description, disabled: metric.disabled }
  }

  it.each([
    {
      values: [
        [1, 1, null],
        [1, 1, 1],
      ],
      text: "2 evals with this tag.\n2 of 3 run configs have run them all.",
      disabled: false,
    },
    {
      values: [
        [1, null, null],
        [1, 1, 1],
      ],
      text: "2 evals with this tag.\n1 of 3 run configs has run them all.",
      disabled: false,
    },
    {
      values: [
        [1, 1, 1],
        [1, 1, 1],
      ],
      text: "2 evals with this tag.\nAll 3 run configs have run them.",
      disabled: false,
    },
    {
      values: [
        [1, null, null],
        [null, 1, 1],
      ],
      text: "2 evals with this tag.\nNo run config has run them all.",
      disabled: true,
    },
    {
      values: [[1, null, null]],
      text: "1 eval with this tag.\n1 of 3 run configs has run it.",
      disabled: false,
    },
    {
      values: [[1, 1, 1]],
      text: "1 eval with this tag.\nAll 3 run configs have run it.",
      disabled: false,
    },
    {
      values: [[null, null, null]],
      text: "1 eval with this tag.\nNo run config has run it.",
      disabled: true,
    },
  ])("is $text", ({ values, text, disabled }) => {
    expect(subtitle(...values)).toEqual({ text, disabled })
  })

  it("says it for a task with a single run config", () => {
    const metrics = chart_metrics(
      [row("e", [1, null, null], tagged)],
      ["a"],
      {},
    )
    expect(find_metric(metrics, "tag:core")?.description).toBe(
      "1 eval with this tag.\nThe only run config has run it.",
    )
  })

  it.each([
    {
      eval_ids: ["e1"],
      text: "1 eval with this tag.\nAll its scores are informational.",
    },
    {
      eval_ids: ["e1", "e2"],
      text: "2 evals with this tag.\nAll their scores are informational.",
    },
  ])("says why $eval_ids can't be picked: $text", ({ eval_ids, text }) => {
    const metric = tag_metric(
      eval_ids.map((id) =>
        row(id, [1, 1, 1], { ...tagged, direction: "informational" }),
      ),
    )
    expect(metric.description).toBe(text)
    expect(metric.disabled).toBe(true)
  })
})

describe("default axes", () => {
  it("starts on cost", () => {
    expect(find_metric(metrics_of([]), DEFAULT_X_KEY)?.label).toBe("Cost")
  })

  it.each([
    {
      name: "the core tag from two run configs up",
      rows: [
        row("e1", [1, 1, null], tagged),
        row("e2", [1, 1, 1], { tags: ["tone"] }),
      ],
      expected: "tag:core",
    },
    {
      name: "the score that the most run configs have",
      rows: [row("e1", [1, null, null], tagged), row("e2", [1, 1, 1])],
      expected: "score:e2:overall",
    },
    {
      name: "a score, though every run config has run all evals",
      rows: [row("e1", [1, 1, 1]), row("e2", [1, 1, 1])],
      expected: "score:e1:overall",
    },
    {
      name: "the first in the list for a tie",
      rows: [
        row("later", [1, 1, null], { priority: 2 }),
        row("first", [null, 1, 1], { priority: 1 }),
      ],
      expected: "score:first:overall",
    },
    {
      name: "latency without results",
      rows: [row("e1", [null, null, null], tagged)],
      expected: "usage:mean_total_llm_latency_ms",
    },
  ])("is $name", ({ rows, expected }) => {
    expect(default_y_key(metrics_of(rows))).toBe(expected)
  })

  it("isn't another spelling of core", () => {
    const rows = [row("e1", [1, 1, 1], { tags: ["Core"] })]
    expect(default_y_key(metrics_of(rows))).toBe("score:e1:overall")
  })
})

describe("metric_options", () => {
  it("has the three sections, with a disabled tag in its place", () => {
    const groups = metric_options(
      metrics_of([row("e1", [null, null, null], tagged)]),
    )
    expect(groups.map(({ label }) => label)).toEqual([
      "Average Cost, Latency & Tokens",
      "Average Eval Score, by Tag",
      "Individual Eval Scores",
    ])
    expect(groups[1].options[1]).toMatchObject({
      label: "Evals Tagged core",
      value: "tag:core",
      disabled: true,
    })
  })

  it("has All Evals in the tag section when no eval has a tag", () => {
    const groups = metric_options(metrics_of([row("e1", [1, 1, 1])]))
    expect(groups[1]).toMatchObject({
      label: "Average Eval Score, by Tag",
      options: [{ label: "All Evals", value: "all_evals", disabled: false }],
    })
  })

  it("leaves out the sections about evals when there are none", () => {
    expect(metric_options(metrics_of([])).map(({ label }) => label)).toEqual([
      "Average Cost, Latency & Tokens",
    ])
  })
})

describe("numbers on an axis", () => {
  const metrics = metrics_of([
    row("rate", [1, 1, 1], tagged),
    row("stars", [4, 4, 4], { score_type: "five_star" }),
  ])
  it.each([
    { key: "usage:mean_cost", value: 0, step: 0.005, text: "$0" },
    { key: "usage:mean_cost", value: 0.01, step: 0.005, text: "$0.010" },
    { key: "usage:mean_cost", value: 0.3, step: 0.1, text: "$0.3" },
    { key: "usage:mean_cost", value: 20, step: 10, text: "$20" },
    {
      key: "usage:mean_total_llm_latency_ms",
      value: 0,
      step: 500,
      text: "0s",
    },
    {
      key: "usage:mean_total_llm_latency_ms",
      value: 950,
      step: 50,
      text: "950ms",
    },
    {
      key: "usage:mean_total_llm_latency_ms",
      value: 212.5,
      step: 0.1,
      text: "212.5ms",
    },
    {
      key: "usage:mean_total_llm_latency_ms",
      value: 1050,
      step: 50,
      text: "1.05s",
    },
    {
      key: "usage:mean_total_llm_latency_ms",
      value: 2000,
      step: 500,
      text: "2.0s",
    },
    {
      key: "usage:mean_total_llm_latency_ms",
      value: 4000,
      step: 2000,
      text: "4.0s",
    },
    {
      key: "usage:mean_total_tokens",
      value: 12000,
      step: 2000,
      text: "12,000",
    },
    { key: "tag:core", value: 0.85, step: 0.05, text: "85%" },
    { key: "score:rate:overall", value: 0.9, step: 0.1, text: "90%" },
    { key: "score:rate:overall", value: 0.125, step: 0.005, text: "12.5%" },
    { key: "score:stars:overall", value: 3, step: 1, text: "3" },
    { key: "score:stars:overall", value: 3.5, step: 0.5, text: "3.5" },
  ])("$key shows $value as $text", ({ key, value, step, text }) => {
    expect(find_metric(metrics, key)?.format_tick(value, step)).toBe(text)
  })
})

describe("unshown_notes", () => {
  const run_config_ids = ["a", "b", "c", "d"]
  const with_values = (ids: string[], needs_run: string | null = null) =>
    demo_metric({ needs_run, values: new Map(ids.map((id) => [id, 1])) })
  const all = with_values(run_config_ids)
  const notes = (
    x: ReturnType<typeof with_values>,
    y: ReturnType<typeof with_values>,
    failed: string[] = [],
  ) => unshown_notes(x, y, run_config_ids, failed)

  it("is empty when every run config has a point", () => {
    expect(notes(all, all)).toEqual([])
  })

  it.each([
    {
      name: "a tag they haven't fully run",
      x: all,
      y: with_values(["a", "b"], "all 13 evals tagged core"),
      text: "2 of 4 run configs aren't shown because they haven't run all 13 evals tagged core.",
    },
    {
      name: "all evals, which they haven't fully run",
      x: all,
      y: with_values(["a"], "all 17 evals"),
      text: "3 of 4 run configs aren't shown because they haven't run all 17 evals.",
    },
    {
      name: "an eval on the x axis",
      x: with_values(["a", "b", "c"], '"Follows refund policy"'),
      y: all,
      text: "1 of 4 run configs isn't shown because it hasn't run \"Follows refund policy\".",
    },
    {
      name: "no cost data",
      x: with_values(["a", "b"]),
      y: all,
      text: "2 of 4 run configs aren't shown because they don't have both metrics.",
    },
    {
      name: "no cost data for one",
      x: with_values(["a", "b", "c"]),
      y: all,
      text: "1 of 4 run configs isn't shown because it doesn't have both metrics.",
    },
    {
      name: "a different metric for each",
      x: with_values(["b", "c", "d"], '"One"'),
      y: with_values(["a", "c", "d"], '"Two"'),
      text: "2 of 4 run configs aren't shown because they don't have both metrics.",
    },
  ])("says why for $name", ({ x, y, text }) => {
    expect(notes(x, y)).toEqual([{ text, didnt_load: false }])
  })

  it("tells apart the run configs whose scores didn't load", () => {
    const y = with_values(["a"], '"One"')
    expect(notes(y, y, ["b"])).toEqual([
      {
        text: "2 of 4 run configs aren't shown because they haven't run \"One\".",
        didnt_load: false,
      },
      {
        text: "1 of 4 run configs isn't shown because its scores didn't load.",
        didnt_load: true,
      },
    ])
  })
})

describe("no_points_text", () => {
  const some = demo_metric({ values: new Map([["a", 1]]) })
  const others = demo_metric({ values: new Map([["b", 1]]) })

  it("names the metric that nobody has, or says that none has both", () => {
    expect(no_points_text(demo_metric(), some)).toBe(
      "No run config has demo data.",
    )
    expect(no_points_text(some, others)).toBe("No run config has both metrics.")
  })

  it("names what nobody has run", () => {
    const rows = [
      row("e1", [null, null, null], { ...tagged, eval_name: "Eval 1" }),
    ]
    expect(tag_metric(rows).no_values_text).toBe(
      "No run config has run the eval tagged core.",
    )
    expect(metrics_of(rows).scores[0].no_values_text).toBe(
      'No run config has run "Eval 1".',
    )
  })
})

describe("has_values", () => {
  it("is false until any run config has a score or usage", () => {
    expect(has_values(metrics_of([row("e1", [null, null, null])]))).toBe(false)
    expect(has_values(metrics_of([row("e1", [null, 1, null])]))).toBe(true)
    expect(
      has_values(chart_metrics([], ids, { a: usage_summary(1, null) })),
    ).toBe(true)
  })
})

describe("scored_run_config_count", () => {
  const half_run = row("e1", [1, 1, null])
  half_run.cells.b = run_cell(1, { percent_complete: 0.5 })

  it.each([
    { name: "no evals", rows: [], count: 0 },
    {
      name: "an eval that nobody ran",
      rows: [row("e1", [null, null, null])],
      count: 0,
    },
    {
      name: "one run config with two evals",
      rows: [row("e1", [1, null, null]), row("e2", [0, null, null])],
      count: 1,
    },
    {
      name: "two run configs with an eval each",
      rows: [row("e1", [1, null, null]), row("e2", [null, 0, null])],
      count: 2,
    },
    {
      name: "an eval that stopped part of the way through for one of two",
      rows: [half_run],
      count: 1,
    },
  ])("is $count for $name", ({ rows, count }) => {
    expect(scored_run_config_count(metrics_of(rows))).toBe(count)
  })

  it("doesn't count cost and latency", () => {
    const usage = Object.fromEntries(
      ids.map((id) => [id, usage_summary(0.02, 900)]),
    )
    const rows = [row("e1", [null, null, null])]
    expect(scored_run_config_count(chart_metrics(rows, ids, usage))).toBe(0)
  })
})
