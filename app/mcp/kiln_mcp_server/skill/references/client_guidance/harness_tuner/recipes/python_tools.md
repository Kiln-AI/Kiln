---
name: python_tools
description: Build, test and measure a Python tool for the subject task.
---

# Build a Python task tool

Use an existing tool when it fits. The build and probe roles can request `build_python_tool` using the exchange in `references/client_guidance/harness_tuner/recipes/build_workflows.md`. The workflow is available only when the owner started the run with `--allow-authored-python-tools`. If the job's list of available workflows does not include it, use another lever. Write a reusable function for the subject task. Keep judge code, eval labels, and item IDs out of the source. Work from synthetic examples and task arguments. Use the existing judges for measurement.

Return one intermediate request in this shape:

```json
{"status":"ok","data":{"workflow":"build_python_tool","arguments":{"name":"Sum amounts","tool_function_name":"sum_amounts","tool_description":"Add the integer amounts in an invoice.","parameters_schema":{"type":"object","properties":{"amounts":{"type":"array","items":{"type":"integer"}}},"required":["amounts"]},"code":"def run(amounts):\n    return str(sum(amounts))","params":{"amounts":[3,-1,7]},"expected_output":"9","reason":"Calculate a total consistently across item orders."}}}
```

The loop runs the source with the supplied sample on Kiln’s normal Python worker. `expected_output` is the expected output string. If the test fails, use the returned error to correct the source or sample. Successful tests save the tool and return its full `tool_id`. A wrapper can declare existing subject tools in `tool_allowlist` and call them with Kiln’s Python tool interface. Include only the tools it needs and respect the owner's locks. A dry run can trigger the real side effects of its allowlisted tools.

Attach the returned ID in `tools_config.tools` of a new candidate, retaining the required parent tools. Smoke-test the subject using `references/client_guidance/harness_tuner/recipes/train_evidence.md` and check that it calls the tool and uses the result. The loop scores the candidate normally.
