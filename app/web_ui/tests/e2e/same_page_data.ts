import { expect, type APIRequestContext } from "@playwright/test"

/** What the first of two pages of the same kind is about. The second is about orders. */
export const REFUNDS = "Answer questions about refunds."
export const ORDERS = "Answer questions about orders."

type StoredTask = {
  name: string
  instruction: string
  thinking_instruction: string | null
}

/** Reads and writes this project through the backend, not through the page. */
export function projectApi(apiRequest: APIRequestContext, projectId: string) {
  const url = `/api/projects/${projectId}`
  async function send<T>(
    method: "get" | "post" | "patch",
    path: string,
    data?: object,
  ): Promise<T> {
    const resp = await apiRequest[method](url + path, data && { data })
    expect(resp.ok(), `${method} ${path}: ${await resp.text()}`).toBeTruthy()
    return (await resp.json()) as T
  }
  return {
    get: <T>(path: string) => send<T>("get", path),
    post: <T = { id: string }>(path: string, data: object) =>
      send<T>("post", path, data),

    /** Adds a task, and returns its ID. */
    async addTask(name: string, instruction: string): Promise<string> {
      const thinking_instruction = `Think first. ${instruction}`
      const data = { name, instruction, thinking_instruction }
      return (await send<{ id: string }>("post", "/tasks", data)).id
    },

    async task(id: string) {
      const { name, instruction, thinking_instruction } =
        await send<StoredTask>("get", `/tasks/${id}`)
      return { name, instruction, thinking_instruction }
    },
  }
}
