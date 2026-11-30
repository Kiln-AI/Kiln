---
status: draft
---

# Backlog: Harness Tuner in Kiln

Things that are wanted, and are not in this spec.

| Item | Priority | Notes |
|---|---|---|
| Reconsider replacing the typed gateway | Deferred | Separate design and owner decision after the gateway-based integration ships. The shared skills and launcher have no dependency on this. |
| Harness-tuner on native Windows | P2 | HT refuses native Windows today; it runs in WSL. The choice of how Kiln's release starts HT (architecture, section 7) should not close this door |
| A run in the middle of a multi-turn chain is refused when the last run of its chain is withheld | P2 | Today's design tests a middle run by its own fields, so it is readable by id (`components/roles.md`, 5.2). No list returns such a run |
| Binary assets in a skill bundle | P2 | The create route accepts text files only (functional spec 4.6) |
| A guide that tells a chat client how to start harness-tuner | — | It is an entry of Kiln's knowledge backlog (`app/mcp/backlog.md`) |
| A UI for harness-tuner | — | The move makes it possible |
| The compare view of the UI shows val and test results | — | The routes of functional spec 4.4 and 4.5 are its source |
| A noise feature in Kiln | — | HT's noise check stays as it is, behind its option. A Kiln feature would more likely save extra runs for an existing run config in a structured way |
