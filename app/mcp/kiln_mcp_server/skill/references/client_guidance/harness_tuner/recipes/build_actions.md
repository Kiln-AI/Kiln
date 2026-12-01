---
name: build_actions
description: Use permitted build and retrieval actions.
---

# Use permitted build and retrieval actions

Operation names here identify entries in the job grant. Use the assigned method and path or scoped action from `references/client_guidance/harness_tuner/api_calls.md`. Use only the operations granted to your role.

### Building a candidate

| Operation | Fields | Answer |
|---|---|---|
| `create_run_config` | `name`, `description?`, `run_config_properties`, `provenance?` | the new run config, with `notes` and with `carried_properties`: the parent's properties that you left out and that the tuner does not set itself, copied from the parent. Name the parent in `provenance.derived_from_ids` (for a merge, the baseline first): a request with no run config there is refused. Also refused when its model or provider is outside the run's model policy, when it is not a `kiln_agent` config, when it breaks the owner's tool lock (it drops, replaces or wraps a locked tool), when it adds a Kiln state tool that the baseline run config does not have (below), when its `structured_output_mode` cannot run (below), or when it changes `max_output_tokens`, `seed`, `frequency_penalty`, `presence_penalty` or `openrouter_routing` from the parent's value: these are not levers yet. On another model or provider you may unset one of them (`null`). On OpenRouter you may add `openrouter_routing.zero_data_retention: true`, and you may not drop it. `run_config_properties.input_transform` is null or `{"type": "jinja", "template": "…"}`: any other shape is refused, and so is a template that Kiln does not compile. On a multi-turn task a NEW input transform is refused. A NEW template that fails to render on a train input is refused too, with the item and the error. An input transform that a run config of the task already has is accepted on any task. A request that leaves `input_transform` out keeps the parent's (it is in `carried_properties`); `null` removes it. Each `kiln_task::` tool it attaches is checked too, and each sub-agent of that sub-agent, three levels down: refused when the id names no Kiln task tool, when the tool calls the subject task itself, when the run config the tool pins is gone, or when that run config's model is outside the model policy |
| `validate_input_transform` | `template` (at most 20,000 characters), `item_id?` (a train item) | `valid` (Kiln compiles the Jinja template), `error` (the compile error), `applies` (`false` on a multi-turn task, with a `note`). When it is valid and applies, code renders it on every train input: `train_items_rendered`, `render_failure_count`, `render_failures` (at most 5: `item_id`, `error`), and `sample` — the first user message the model would read for `sample_item_id` (`item_id`, else the first item that renders), clipped at 4,000 characters. It makes no run config and calls no model. A `note` says when nothing was rendered |
| `rename_run_config` | `id`, `name` | the renamed config |
| `create_prompt` | `name`, `prompt`, `chain_of_thought_instructions?`, `description?`, `provenance?` | the new prompt |
| `create_sub_agent` | `name`, `tool_name`, `tool_description` (≤128 characters), `instruction`, `run_config_properties`, `thinking_instruction?`, `input_json_schema?`, `output_json_schema?`, `description?`, `provenance?` | a new sub-agent of the subject task, made in one call: a new single-turn task in the same project with `instruction` as its prompt, ONE run config on it, and the Kiln task tool that calls it. Answer: `tool_id` (`kiln_task::<id>`, the id a new run config of the subject task attaches), `task_id`, `run_config_id`, the model. `tool_name` is the function name the subject model calls: snake_case, a letter first, at most 64 characters. `input_json_schema` is an object schema whose properties are the tool's parameters; without it the tool has one string parameter, `input`. `output_json_schema` is an object schema, the fixed form of what comes back; without it the sub-agent returns plain text. `run_config_properties` are as for `create_run_config` (`prompt_id` defaults to `simple_prompt_builder`, which sends `instruction`). Refused before any write when the model is outside the model policy, when `prompt_id` is a generator that builds its text from stored runs (few-shot, repairs), when the run config attaches a `kiln_task::` tool, `kiln_tool::call_kiln_api`, a `kiln_tool::memory::` tool or a code tool that reaches one, when its `structured_output_mode` cannot run (as for `create_run_config`), or when it sets `input_transform`. It takes nothing from a parent run config. It can attach an OpenEnv tool. Nothing existing changes, and the tool pins its run config: a change to a sub-agent is a new sub-agent |
| `list_code_tools` / `get_code_tool` | — / `id` | code tools, with their code |
| `archive_code_tool` | `id`, `archived?` | archive an unused tool owned by this run |
| `list_skills` / `get_skill` / `get_skill_content` | — / `id` / `id` | skills and their SKILL.md |
| `archive_skill` | `id`, `archived?` | archive an unused skill owned by this run |
| `list_available_tools` / `get_tool_definition` | — / `id` | the tools a run config can attach: per set its `type`; per tool its id, name and `function_name`. An OpenEnv server's tools come as a set of `type` `openenv`, read from the running server; a server that does not answer has a `note` and no tools. `get_tool_definition` gives an OpenEnv tool's description and parameters too (from its server, not from Kiln) |
| `list_rag_configs` / `get_rag_config` | — / `id` (the RAG config id or its `kiln_tool::rag::` tool id) | a RAG search tool's config: its tool name and description, the document tags it indexes, and each stage (extractor, chunker, embedding, vector store, reranker) with its model and settings |
| `rag_search` | `id`, `query` | the chunks the RAG search tool returns for `query`: the same retrieval a model's call gets. Each search is one embedding call, which `--budget-usd` does not count: search only to answer a specific question |
| `list_documents` | — | the project's document library: name, description, kind, tags, file name, type and size. Not the text: the text reaches you as `rag_search` chunks |
| `list_rag_parts` | — | what a new RAG config can be made from: the project's extractor, chunker, embedding, vector store (search type) and reranker configs, each with its `id`, the RAG configs that use it and, for an extractor, `extracted_documents` and whether the model policy allows its model (`allowed`, `note`); the embedding and reranker models that Kiln offers, each with `allowed` and, when refused, the reason in `note`; the library's `document_tags`; and the limits `max_created_per_run`, `created_this_run` and `index_max_bytes` |
| `create_rag_config` | `name`, `tool_name` (lower case, digits and `_`), `tool_description` (128 characters at most), `extractor_config_id`, one of `chunker_config_id` / `new_chunker`, one of `embedding_config_id` / `new_embedding`, one of `vector_store_config_id` / `new_search`, at most one of `reranker_config_id` / `new_reranker`, `tags?`, `description?`, `provenance?` | a new RAG config, indexed: its `tool_id` (`kiln_tool::rag::<id>`), the config, `created_parts`, the `index` state, `paid_documents` and `paid_bytes` (what the index sent to the embedding model) and the `document_check` line. `new_chunker`: `chunker_type` `fixed_window` with `chunk_size` and `chunk_overlap`, or `semantic` with `buffer_size` and `breakpoint_percentile_threshold`. `new_embedding`: `model_provider_name`, `model_name`, `dimensions?`. `new_search`: `store_type` (`lancedb_fts`, `lancedb_hybrid` or `lancedb_vector`) and `similarity_top_k`. `new_reranker`: `model_provider_name`, `model_name`, `top_n`. The refusals are listed under this table |
| `index_rag_config` | `id` | runs the index of a RAG config that this run created again, and gives its state. Use it when a create answers `index.complete: false` |
| `archive_rag_config` | `id`, `archived?` | archives a RAG config that this run created and that no run config attaches |
| `get_kiln_task_tool` | `id` (`kiln_task::<id>` or the tool server id) | the Kiln task a task tool calls: the task's instruction and requirements, the run config the tool uses and its prompt (a saved or frozen prompt; a generator prompt such as few-shot is named in `note`, not shown, because it is built from stored runs). Never that task's runs or evals |

Use the scoped `install_skill_bundle` action to install a skill. Where granted, `trust_code_tools` checks existing project trust. Only the owner can grant it.

**Kiln state tools.** A Kiln state tool reads or writes Kiln's own state,
not the subject task's world. There are two kinds:

- Kiln's memory tools, `kiln_tool::memory::<operation>`. They reach the
  memory store that holds the loop's `baseline` and `val` records.
- A Kiln API tool: `kiln_tool::call_kiln_api`, or an MCP tool named
  `call_kiln_api`. It reaches every Kiln endpoint.

A candidate job cannot create or test executable Python tools. Report an arm that needs either operation as unavailable; do not run Python or submit an alternative route. The interactive code-tool workflow and templates are documented in `references/knowledge/code_tool_authoring.md`.

`create_run_config` refuses a Kiln state tool, or a code tool or a Kiln
task tool that reaches one, when the baseline run config does not have
that tool. A tool that the baseline run config has may stay in the
candidate. The refusal names each refused tool and its path. Remove the
tool, and use the subject task's own tools.

`create_run_config` checks `structured_output_mode` (the knowledge levers
`references/levers/output_mode.md` and `references/levers/model.md` give the rules):

- **Left out**: the job connection sets it. With the parent's model and provider
  (the parent is the run config that `provenance.derived_from_ids` names),
  it is the parent's mode. With a new model or provider, it is Kiln's
  default for the new pair, or `json_instruction_and_object` when that
  default sends the schema as a tool and the run config attaches a tool or
  a skill. With no parent's mode and no default, the create is refused:
  name a mode.
- **Refused**: a value that is not a mode. On a task with an output
  schema, also a mode that sends the schema as a tool
  (`function_calling`, `function_calling_weak`, and `default` outside
  Ollama and Docker Model Runner) on a run config that attaches a tool or
  a skill: Kiln fails every run of such a config.
- **`notes`** in the answer: the mode that the job connection set, and a
  warning when a run config with a new model or provider names the
  parent's mode and the new pair has another one. A named mode is kept:
  the note is information.

`create_rag_config` makes every check before it writes. It is refused when:

- the run already created `max_created_per_run` RAG configs;
- the extractor config is not in the project. The job connection creates no
  extractor config and starts no extraction;
- a document to index has no extraction for the extractor config;
- the extractor, embedding or reranker model is outside the model policy,
  and no RAG config that existed before this run uses it in that role.
  The documents and every search query are sent to these models;
- the index would send more than `index_max_bytes` of extracted text to
  the embedding model. A document that already has embeddings for the same
  extractor, chunker and embedding config is not counted: Kiln uses them
  again;
- a document to index holds the whole input of an eval item of the task,
  or the check cannot read every document. The refusal names the
  documents, never the item.

The index is paid work that `--budget-usd` does not count: Kiln reports no
cost for an embedding call. `create_run_config` and `run_task` refuse a
`kiln_tool::rag::` tool that is not a RAG config of the project, that
searches a document that holds an eval item's input, or that this run
created and whose index is not complete. `rag_search` refuses a RAG config
whose documents hold an eval item's input.
