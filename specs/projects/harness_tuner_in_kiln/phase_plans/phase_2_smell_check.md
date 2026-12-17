---
status: complete
---

# Phase 2 configuration smell checks

Expose the seven checks in section 6 of the Kiln API design to a client inspecting a saved run configuration.

1. Port the thresholds, attribution, boundary arithmetic and ordered findings to a pure server module. Compare the thresholds and findings with the pinned tuner fixtures.
2. Collect prompt text, attached tools, skill text and catalogue release metadata. Preserve partial results when one resource cannot be read.
3. Add the read-only route to the desktop app. Generate its policy annotation, API reference and TypeScript schema, then update the chat client's guidance.
4. Exercise the HTTP route against an on-disk project. Check missing resources, absence of traces, catalogue fallbacks and file stability.
