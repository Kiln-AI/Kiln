import { expect, type APIRequestContext } from "@playwright/test"
import { randomInt } from "crypto"
import { mkdir, writeFile } from "fs/promises"
import { dirname, join } from "path"

/** Each run config's results on some cases, one letter per case: P or F. */
type Results = Partial<Record<RunConfigKey, string>>

type RunConfigKey = "original" | "fast" | "careful" | "draft"

type EvalKey = "refund" | "tone" | "complete"

export type SeededEvalResults = {
  runConfigIds: Record<RunConfigKey, string>
  evals: Record<EvalKey, { id: string; specId: string }>
}

const RUN_CONFIGS: Record<
  RunConfigKey,
  { name: string; cost: number; latencyMs: number }
> = {
  original: { name: "Original agent", cost: 0.002, latencyMs: 2000 },
  fast: { name: "Fast agent", cost: 0.001, latencyMs: 1000 },
  careful: { name: "Careful agent", cost: 0.004, latencyMs: 4000 },
  draft: { name: "Draft agent", cost: 0.003, latencyMs: 3000 },
}

export const TRAIN_CASES = [
  "Can I return a lamp after ten days?",
  "My mug arrived with a crack in it.",
  "I lost the receipt for my chair.",
  "The rug is the wrong color.",
]

export const TEST_CASES = [
  "Can I return an opened puzzle?",
  "The clock stopped after a week.",
  "I was charged twice for one vase.",
  "My parcel never arrived.",
  "I want store credit for a gift.",
  "The bookshelf is missing a screw.",
]

// Four cases that all change the same way are the fewest that count as a
// measurable change.
const EVALS: Record<
  EvalKey,
  { name: string; tags: string[]; train?: Results; test: Results }
> = {
  refund: {
    name: "Follows refund policy",
    tags: ["core", "billing"],
    train: { original: "FPPP", fast: "PPPF" },
    test: { original: "PFFFFF", fast: "PPPPPP", careful: "PPPPPP" },
  },
  tone: {
    name: "Keeps a friendly tone",
    tags: ["core"],
    test: {
      original: "PPPPPP",
      fast: "PPFFFF",
      careful: "PPPPPP",
      draft: "PPPPPP",
    },
  },
  complete: {
    name: "Answers every question",
    tags: [],
    test: { original: "PPPPFF", fast: "PPPPPF", careful: "PPPPFF" },
  },
}

/** An eval's name as the server writes it in its score's key and its sets' tags. */
function slug(name: string): string {
  return name.toLowerCase().replaceAll(" ", "_")
}

export function outputText(runConfigName: string, input: string): string {
  return `${runConfigName} answered: ${input}`
}

/**
 * A task with four run configs and their results on three evals. Compared with
 * Original agent, Fast agent is better on one eval and worse on another, and
 * Careful agent is better on one. Draft agent has only run one eval.
 */
export async function seedEvalResults(
  apiRequest: APIRequestContext,
  projectId: string,
  taskId: string,
): Promise<SeededEvalResults> {
  const taskUrl = `/api/projects/${projectId}/tasks/${taskId}`

  async function post<T>(path: string, data?: object): Promise<T> {
    const resp = await apiRequest.post(`${taskUrl}${path}`, { data })
    expect(resp.ok(), `POST ${path}: ${await resp.text()}`).toBeTruthy()
    return (await resp.json()) as T
  }

  async function createRunConfig(key: RunConfigKey): Promise<string> {
    const { id } = await post<{ id: string }>("/run_configs", {
      name: RUN_CONFIGS[key].name,
      run_config_properties: {
        type: "kiln_agent",
        model_name: "gpt_4o",
        model_provider_name: "openai",
        prompt_id: "simple_prompt_builder",
        structured_output_mode: "default",
      },
    })
    return id
  }

  const runConfigIds = {
    original: await createRunConfig("original"),
    fast: await createRunConfig("fast"),
    careful: await createRunConfig("careful"),
    draft: await createRunConfig("draft"),
  }

  /** Creates cases that are in this set of every eval that has results for it. */
  async function createCases(
    set: "train" | "test",
    inputs: string[],
  ): Promise<string[]> {
    const tags = Object.values(EVALS)
      .filter((evaluator) => evaluator[set])
      .map(({ name }) => `${set}_${slug(name)}`)
    const ids: string[] = []
    for (const input of inputs) {
      const { id } = await post<{ id: string }>("/runs", {
        input,
        output: "A sample answer.",
        tags,
        model_name: "gpt_4o",
        model_provider: "openai",
        adapter_name: "manual",
      })
      ids.push(id)
    }
    return ids
  }

  const trainCaseIds = await createCases("train", TRAIN_CASES)
  const testCaseIds = await createCases("test", TEST_CASES)

  async function createEval(key: EvalKey) {
    const { name, tags, train = {}, test } = EVALS[key]
    const spec = await post<{ id: string; eval_id: string }>("/specs", {
      name,
      definition: `The agent ${name.toLowerCase()}.`,
      properties: {
        spec_type: "desired_behaviour",
        desired_behaviour_description: `The agent ${name.toLowerCase()}.`,
      },
      tags,
    })
    const evalPath = `/evals/${spec.eval_id}`
    const judge = await post<{ id: string; path: string }>(
      `${evalPath}/create_llm_judge_config`,
      {
        name: "House judge",
        model_name: "gpt_4o",
        provider: "openai",
        g_eval: false,
      },
    )
    await post(`${evalPath}/set_current_eval_config/${judge.id}`)

    const save = (results: Results, caseIds: string[], inputs: string[]) =>
      saveEvalRuns(judge.path, slug(name), results, caseIds, inputs)
    await save(train, trainCaseIds, TRAIN_CASES)
    await save(test, testCaseIds, TEST_CASES)
    return { id: spec.eval_id, specId: spec.id }
  }

  // No endpoint saves an eval run without running the models, so these are
  // written where the server reads them from.
  async function saveEvalRuns(
    judgePath: string,
    scoreKey: string,
    results: Results,
    caseIds: string[],
    inputs: string[],
  ) {
    for (const [key, letters] of Object.entries(results)) {
      const { name, cost, latencyMs } = RUN_CONFIGS[key as RunConfigKey]
      for (const [i, letter] of [...letters].entries()) {
        const passed = letter === "P"
        const id = String(randomInt(1e11, 1e12))
        const folder = join(dirname(judgePath), "runs", id)
        await mkdir(folder, { recursive: true })
        await writeFile(
          join(folder, "eval_run.kiln"),
          JSON.stringify({
            v: 1,
            model_type: "eval_run",
            id,
            created_at: new Date().toISOString(),
            created_by: "e2e",
            dataset_id: caseIds[i],
            task_run_config_id: runConfigIds[key as RunConfigKey],
            input: inputs[i],
            output: outputText(name, inputs[i]),
            intermediate_outputs: {
              reasoning: `The answer ${passed ? "follows" : "breaks"} the rule.`,
            },
            scores: { [scoreKey]: passed ? 1 : 0 },
            task_run_usage: {
              input_tokens: 100,
              output_tokens: 50,
              total_tokens: 150,
              cost,
              total_llm_latency_ms: latencyMs,
            },
          }),
        )
      }
    }
  }

  return {
    runConfigIds,
    evals: {
      refund: await createEval("refund"),
      tone: await createEval("tone"),
      complete: await createEval("complete"),
    },
  }
}
