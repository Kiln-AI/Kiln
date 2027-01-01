import { describe, expect, it, vi } from "vitest"

vi.mock("$lib/api_client", () => ({ client: {} }))
vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))

const { archive_failure_message } = await import("./spec_utils")

const failed = (name: string, reason: string | null = "Disk full") => ({
  name,
  reason,
})

describe("archive_failure_message", () => {
  it.each([
    {
      failures: [failed("Tone")],
      message: `Couldn't archive "Tone": Disk full.`,
    },
    {
      failures: [failed("Tone"), failed("Refunds"), failed("Orders")],
      message: `Couldn't archive "Tone", "Refunds", and "Orders": Disk full.`,
    },
    {
      failures: [failed("Tone", "Eval not found."), failed("Refunds")],
      message: `Couldn't archive "Tone": Eval not found. Couldn't archive "Refunds": Disk full.`,
    },
    {
      failures: [
        failed("Tone"),
        failed("Refunds"),
        failed("Orders"),
        failed("Returns"),
      ],
      message: `Couldn't archive 4 evals: Disk full.`,
    },
    {
      failures: [failed("Tone", null)],
      message: `Couldn't archive "Tone".`,
    },
  ])("says which evals and why: $message", ({ failures, message }) => {
    expect(archive_failure_message("archive", failures)).toBe(message)
  })

  it("says that evals couldn't be unarchived", () => {
    expect(
      archive_failure_message("unarchive", [failed("Tone"), failed("Refunds")]),
    ).toBe(`Couldn't unarchive "Tone" and "Refunds": Disk full.`)
  })
})
