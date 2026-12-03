import { describe, it, expect } from "vitest"
import { rewrite_posthog_event_path } from "./posthog_proxy"

const HOST = "https://ustat.getkiln.ai"

function rewrite(url: string): string {
  return rewrite_posthog_event_path(new URL(url)).toString()
}

describe("rewrite_posthog_event_path", () => {
  it.each(["/e/", "/i/v0/e/"])(
    "rewrites the event path %s and keeps origin and query",
    (path) => {
      expect(rewrite(`${HOST}${path}?ip=0&_=123&ver=1.457.5`)).toBe(
        `${HOST}/app/kiln/kvents?ip=0&_=123&ver=1.457.5`,
      )
    },
  )

  it("rewrites an event path with no query string", () => {
    expect(rewrite(`${HOST}/e/`)).toBe(`${HOST}/app/kiln/kvents`)
  })

  it.each([
    "/app/kiln/kvents",
    "/e",
    "/e/foo",
    "/e/foo/",
    "/i/v0/e",
    "/i/v0/e/extra/",
    "/i/v0/",
    "/x/e/",
    "/flags/",
    "/flags/?v=2",
    "/array/phc_abc/config",
    "/array/phc_abc/config.js",
    "/s/",
    "/batch/",
    "/static/array.js",
    "/",
  ])("leaves %s unchanged", (path) => {
    const url = `${HOST}${path}`
    expect(rewrite(url)).toBe(new URL(url).toString())
  })

  it("only matches the path, not a query parameter that looks like one", () => {
    const url = `${HOST}/flags/?next=/e/`
    expect(rewrite(url)).toBe(url)
  })

  it("keeps the hash", () => {
    expect(rewrite(`${HOST}/e/?a=1#frag`)).toBe(
      `${HOST}/app/kiln/kvents?a=1#frag`,
    )
  })
})
