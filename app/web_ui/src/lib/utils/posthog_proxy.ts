// Our PostHog reverse proxy (ustat.getkiln.ai) forwards this path to PostHog's
// /i/v0/e/ capture endpoint.
export const KILN_EVENTS_PROXY_PATH = "/app/kiln/kvents"

const POSTHOG_EVENT_PATHS = new Set(["/e/", "/i/v0/e/"])

/** posthog-js `rewriteRequestPath` hook. */
export function rewrite_posthog_event_path(url: URL): URL {
  // The SDK sends events to /e/ until remote config switches it to /i/v0/e/;
  // both go to the one events path on our proxy.
  if (POSTHOG_EVENT_PATHS.has(url.pathname)) {
    url.pathname = KILN_EVENTS_PROXY_PATH
  }
  return url
}
