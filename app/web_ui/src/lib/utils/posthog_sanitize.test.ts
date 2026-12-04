import { describe, expect, it } from "vitest"
import type { CaptureResult } from "posthog-js"
import { strip_url_queries, strip_url_query } from "./posthog_sanitize"

const BUILDER =
  "http://localhost:8757/specs/p1/t1/builder?description=secret%20eval#step"

function capture(overrides: Partial<CaptureResult> = {}): CaptureResult {
  return {
    uuid: "u1",
    event: "eval_v2_step_entered",
    properties: {},
    ...overrides,
  }
}

describe("strip_url_query", () => {
  it.each([
    [BUILDER, "http://localhost:8757/specs/p1/t1/builder"],
    ["http://localhost:8757/a#frag", "http://localhost:8757/a"],
    ["http://localhost:8757/a", "http://localhost:8757/a"],
    ["$direct", "$direct"],
  ])("%s → %s", (url, expected) => {
    expect(strip_url_query(url)).toBe(expected)
  })
})

describe("strip_url_queries", () => {
  it("passes a dropped event through", () => {
    expect(strip_url_queries(null)).toBeNull()
  })

  it("strips every URL property, nested person properties included", () => {
    const result = strip_url_queries(
      capture({
        properties: {
          $current_url: BUILDER,
          $referrer: BUILDER,
          $initial_current_url: BUILDER,
          $session_entry_url: BUILDER,
          $pathname: "/specs/p1/t1/builder",
          step: "describe",
          num_cases: 3,
          $set: { $initial_referrer: BUILDER, email_domain: "x" },
        },
        $set: { $current_url: BUILDER },
        $set_once: { $initial_current_url: BUILDER },
      }),
    )
    const clean = "http://localhost:8757/specs/p1/t1/builder"
    expect(result?.properties).toEqual({
      $current_url: clean,
      $referrer: clean,
      $initial_current_url: clean,
      $session_entry_url: clean,
      $pathname: "/specs/p1/t1/builder",
      step: "describe",
      num_cases: 3,
      $set: { $initial_referrer: clean, email_domain: "x" },
    })
    expect(result?.$set).toEqual({ $current_url: clean })
    expect(result?.$set_once).toEqual({ $initial_current_url: clean })
    expect(JSON.stringify(result)).not.toContain("secret")
  })

  it("strips the URL inside a web vitals event, one level down", () => {
    const result = strip_url_queries(
      capture({
        event: "$web_vitals",
        properties: {
          $web_vitals_LCP_event: { $current_url: BUILDER, value: 1200 },
        },
      }),
    )
    expect(result?.properties.$web_vitals_LCP_event).toEqual({
      $current_url: "http://localhost:8757/specs/p1/t1/builder",
      value: 1200,
    })
  })

  it("leaves non-string URL-named values alone", () => {
    const result = strip_url_queries(
      capture({ properties: { $current_url: null, count_url: 2 } }),
    )
    expect(result?.properties).toEqual({ $current_url: null, count_url: 2 })
  })
})
