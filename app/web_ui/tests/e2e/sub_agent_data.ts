import { expect, type APIRequestContext } from "@playwright/test"

/** Adds a sub-agent that runs this task, with a run config of its own. */
export async function seedSubAgent(
  apiRequest: APIRequestContext,
  projectId: string,
  taskId: string,
  { name = "refund_expert", description = "Use it for refunds." } = {},
): Promise<string> {
  async function post(path: string, data: object): Promise<string> {
    const resp = await apiRequest.post(`/api/projects/${projectId}${path}`, {
      data,
    })
    expect(resp.ok(), `POST ${path}: ${await resp.text()}`).toBeTruthy()
    return (await resp.json()).id
  }
  const runConfigId = await post(`/tasks/${taskId}/run_configs`, {
    name: "Fast",
    run_config_properties: {
      type: "kiln_agent",
      model_name: "gpt_4o",
      model_provider_name: "openai",
      prompt_id: "simple_prompt_builder",
      structured_output_mode: "default",
    },
  })
  return await post("/kiln_task_tool", {
    name,
    description,
    task_id: taskId,
    run_config_id: runConfigId,
    is_archived: false,
  })
}
