import type { CaptureResult, Properties } from "posthog-js"

// URL properties PostHog attaches to events and person profiles ($current_url,
// $referrer, $initial_current_url, $session_entry_url, ...). Their query
// strings can carry what the user typed (the eval builder puts its
// description there), so only the origin and path are sent.
const URL_PROPERTY = /(url|referrer)$/i

export function strip_url_query(url: string): string {
  const end = url.search(/[?#]/)
  return end === -1 ? url : url.slice(0, end)
}

function sanitize_properties(
  properties: Properties | undefined,
  depth = 0,
): Properties | undefined {
  if (!properties) return properties
  const sanitized: Properties = {}
  for (const [key, value] of Object.entries(properties)) {
    if (typeof value === "string" && URL_PROPERTY.test(key)) {
      sanitized[key] = strip_url_query(value)
    } else if (
      depth === 0 &&
      value !== null &&
      typeof value === "object" &&
      !Array.isArray(value)
    ) {
      // Person properties ride inside the event as $set and $set_once.
      sanitized[key] = sanitize_properties(value as Properties, depth + 1)
    } else {
      sanitized[key] = value
    }
  }
  return sanitized
}

// posthog-js `before_send` hook: removes the query string and hash from every
// URL property before an event leaves the browser.
export function strip_url_queries(
  capture: CaptureResult | null,
): CaptureResult | null {
  if (!capture) return capture
  return {
    ...capture,
    properties: sanitize_properties(capture.properties) ?? {},
    $set: sanitize_properties(capture.$set),
    $set_once: sanitize_properties(capture.$set_once),
  }
}
