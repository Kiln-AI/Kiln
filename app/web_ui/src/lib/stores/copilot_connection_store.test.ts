// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { get } from "svelte/store"

const { mock_check } = vi.hoisted(() => ({ mock_check: vi.fn() }))

vi.mock("$app/environment", () => ({ browser: true }))
vi.mock("$lib/utils/copilot_utils", () => ({
  checkKilnCopilotAvailable: mock_check,
}))

const STORAGE_KEY = "kiln_copilot_connected"
const stored = () => [
  sessionStorage.getItem(STORAGE_KEY),
  localStorage.getItem(STORAGE_KEY),
]

type CheckResult = "yes" | "no" | "fails"
function checks_say(result: CheckResult) {
  if (result === "fails") {
    mock_check.mockRejectedValue(new Error("signal timed out"))
  } else {
    mock_check.mockResolvedValue(result === "yes")
  }
}

/** The store as the app starts with it, after its first check. */
async function start_app(last_answer: string | null, check: CheckResult) {
  if (last_answer !== null) {
    localStorage.setItem(STORAGE_KEY, last_answer)
  }
  checks_say(check)
  vi.resetModules()
  const store = await import("./copilot_connection_store")
  store.initCopilotConnectionStore()
  const before_check = get(store.kilnCopilotConnected)
  await settle()
  return { ...store, before_check }
}
const settle = () => new Promise((resolve) => setTimeout(resolve))

beforeEach(() => {
  sessionStorage.clear()
  localStorage.clear()
  mock_check.mockReset()
})

describe("the Kiln Pro connection", () => {
  it.each<{
    name: string
    last: string | null
    check: CheckResult
    connected: boolean
    saved: (string | null)[]
  }>([
    {
      name: "logs in on a yes",
      last: null,
      check: "yes",
      connected: true,
      saved: ["true", "true"],
    },
    {
      name: "logs in on a yes after a no",
      last: "false",
      check: "yes",
      connected: true,
      saved: ["true", "true"],
    },
    {
      name: "logs out on a no, and remembers it",
      last: "true",
      check: "no",
      connected: false,
      saved: ["false", "false"],
    },
    {
      name: "stays logged in when the check fails",
      last: "true",
      check: "fails",
      connected: true,
      saved: [null, "true"],
    },
    {
      name: "stays logged out when the check fails",
      last: "false",
      check: "fails",
      connected: false,
      saved: [null, "false"],
    },
    {
      name: "shows the login when the first check ever fails, and doesn't remember it",
      last: null,
      check: "fails",
      connected: false,
      saved: [null, null],
    },
  ])("$name", async ({ last, check, connected, saved }) => {
    const { kilnCopilotConnected, before_check } = await start_app(last, check)
    expect(before_check).toBe(last === null ? null : last === "true")
    expect(get(kilnCopilotConnected)).toBe(connected)
    expect(stored()).toEqual(saved)
  })

  it.each<{ last: string | null; check: CheckResult; connected: boolean }>([
    { last: "true", check: "yes", connected: true },
    { last: "true", check: "no", connected: false },
    { last: null, check: "yes", connected: true },
    { last: null, check: "no", connected: false },
  ])(
    "takes the next answer ($check) after a failed check, last answer $last",
    async ({ last, check, connected }) => {
      const { kilnCopilotConnected } = await start_app(last, "fails")
      checks_say(check)
      document.dispatchEvent(new Event("visibilitychange"))
      await settle()
      expect(get(kilnCopilotConnected)).toBe(connected)
      expect(stored()).toEqual([String(connected), String(connected)])
    },
  )

  it.each([
    ["true", "false"],
    ["false", "true"],
  ])(
    "takes the answer of another tab over its own when the check fails (own %s, other %s)",
    async (own, other) => {
      sessionStorage.setItem(STORAGE_KEY, own)
      const { kilnCopilotConnected } = await start_app(other, "fails")
      expect(get(kilnCopilotConnected)).toBe(other === "true")
    },
  )

  it("keeps a login or a logout that the person just made when a check fails", async () => {
    const { kilnCopilotConnected, setCopilotConnected, ...store } =
      await start_app(null, "no")
    for (const connected of [true, false]) {
      setCopilotConnected(connected)
      checks_say("fails")
      await store.refreshCopilotConnectionStatus()
      expect(get(kilnCopilotConnected)).toBe(connected)
      expect(stored()).toEqual([String(connected), String(connected)])
    }
  })
})
