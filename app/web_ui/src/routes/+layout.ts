import posthog from "posthog-js"
import { browser } from "$app/environment"
import { dev } from "$app/environment"
import { setup_ph_user } from "$lib/utils/connect_ph"
import { strip_url_queries } from "$lib/utils/posthog_sanitize"

export const prerender = true
export const ssr = false

export const load = async () => {
  if (browser && !dev) {
    posthog.init("phc_pdNulYUFOFmRcgeQkYCOAiCQiZOC4VP8npDtRkNSirw", {
      api_host: "https://ustat.getkiln.ai",
      person_profiles: "always",
      capture_pageview: false,
      capture_pageleave: false,
      autocapture: false,
      // The flags request carries initial URL properties outside before_send,
      // and Kiln uses no feature flags.
      advanced_disable_feature_flags: true,
      before_send: strip_url_queries,
    })
    setup_ph_user()
  }
  return
}
