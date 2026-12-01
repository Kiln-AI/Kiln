---
name: preflight
description: Verify the assigned connection and procedures before a tuning job starts.
---

# Preflight

Read the role file named by dispatch with the advertised skill tool. Verify the procedure and required paths exist in the installed version. Read `references/knowledge/api_docs/get_ping.md`, then call GET /ping on the assigned connection with no body. A missing tool, role file, unavailable server or incompatible release fails preflight before model spend. Trusted startup verifies the effective tool list, job binding, scratch permissions and advertised capabilities.

Read `references/client_guidance/harness_tuner/api_calls.md` before making a job call.

## Example call

Read the ping endpoint reference above. The response body is the string pong.

```json
{"method": "GET", "url_path": "/ping"}
```
