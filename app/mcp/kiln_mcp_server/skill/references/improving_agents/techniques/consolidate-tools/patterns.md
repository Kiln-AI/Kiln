# Patterns for consolidating tools

A sub-file of [consolidate tools](references/improving_agents/techniques/consolidate-tools.md).
Read it when you group the tools by job (step 1 of that technique). Each
pattern gives a shape of tool set that is common, the tools that replace
it, the guide that goes with them, and the traps. Choose a pattern from the
tool list and the traces. A tool set can need two patterns: for example,
pattern 5 or 6 with pattern 1.

When a pattern replaces fixed schemas with a more general input, the
wrapper checks each call against the full schema of the operation, and its error tells the agent the fix: step 5 of
[thin tool definitions](references/improving_agents/techniques/thin-tool-definitions.md).
The guide skill is written with
[guide skill for a tool set](references/improving_agents/techniques/guide-skill-for-a-tool-set.md).

## 1. One tool for each endpoint of a REST API

**The shape.** The tools mirror one REST API: `list_orders`, `get_order`,
`create_order`, `cancel_order` and so on, often tens of them. Each has its
own schema, and most of them are rarely called.

**The new tool.** One tool, `call_api(method, path, query, body)`. It
returns the status code and the body of the answer. A status of 400 or
more is data that the agent reads, not a failure of the tool.

**The guide.** A catalogue of the endpoints by area: the method, the path
and one line on what each endpoint does. Then one leaf file for each
endpoint: its parameters, its body and the shape of its answer. The agent
reads the leaf file before its first call of an endpoint.

**In the wrapper.** Refuse a method and path that the catalogue does not
list, and give the nearest listed paths. Check the body against the
endpoint's schema. Give the agent a way to make the answer smaller: a
filter of the fields, a limit, or a cap
([cap and preview wrapper](references/improving_agents/techniques/cap-and-preview-wrapper.md)).

**An example.** The Kiln MCP server gives the whole Kiln API to an agent
with two tools: `call_kiln_api` and one skill tool. The skill holds a
catalogue for each area and one document for each endpoint. Its rules for
each call are in `references/knowledge/api_docs/calling_the_kiln_api.md`.
This is a design in use, not a measured result.

## 2. The same operations on many types of record

**The shape.** `create_x`, `get_x`, `update_x`, `delete_x`, for each of
many types of record. The schemas differ only in the fields of the record.

**The new tools.** Tools by verb, with a `record_type` parameter:
`find(record_type, filter)`, `get(record_type, id)`,
`change(record_type, id, fields)`. Or tools by record type, with an
`action` parameter. Choose from the traces: when the agent confuses
records, group by record type; when it confuses actions, group by verb.

**The guide.** One leaf file for each record type: its fields, which are
required, and the valid values.

**The trap.** A `delete` or a `change` that is general must still apply
the product's permission check for each record type. Put that check in
the wrapper.

## 3. Many fixed reports over one data store

**The shape.** `sales_by_region`, `sales_by_month`, `top_customers` and so
on: each one is a fixed query over the same data.

**The new tool: named reports.** One tool, `run_report(name, params)`,
with a catalogue of the reports and their parameters in the guide. The
queries stay in the code, so the product's checks on the data stay too.
This is the default.

**The new tool: a query tool.** A SQL or GraphQL tool, when the work needs
questions that no named report answers, and the product allows queries
that the agent writes. Raw queries are often not wanted: they can read data
that the agent must not see, they are hard to guard, and a wrong join gives
a wrong answer with no error. For the guide of a query tool, read
[sample queries](references/improving_agents/techniques/guide-skill-for-a-tool-set/sample-queries.md)
and [the schema as leaf
files](references/improving_agents/techniques/guide-skill-for-a-tool-set/schema-as-leaf-files.md).

## 4. Many tools from several servers: a workaround for tool search

**The shape.** Many tools from several servers, all attached, and their
definitions crowd the context. Tool search is the direct fix: the agent
loads a definition only when it needs that tool. Kiln does not offer tool
search today. This pattern is a workaround with the same effect. It is not
better than tool search: where the product offers tool search, use it.

**The new tool.** One tool, `call_tool(name, args)`, that calls any tool
of the set by name.

**The guide.** A catalogue that names each tool, with its key terms and
one line on its job, and one leaf file for each tool with its schema. The
agent reads the catalogue, then the leaf file of the tool that it needs.

**In the wrapper.** Refuse a name that the catalogue does not list, and
give the nearest names.

## 5. The common tools direct, the rare tools collapsed

**The shape.** The traces show a few tools in most runs, and many tools in
few runs.

**The change.** Keep the common tools attached as they are, with their full
schemas. Put the rare tools behind pattern 1 or pattern 4. The common work
then needs no read of the guide, and the rare work still has a path. Read
the call counts of the stored train runs to choose. A tool that one class
of item needs is rare, not unused.

## 6. Collapse the reads, keep each write on its own

**The shape.** The tool set holds reads and writes. The writes change real
records, send messages or spend money.

**The change.** One general tool for the reads, by pattern 1, 3 or 4. Each
write, delete or send keeps its own narrow tool, with its own guard
([guard tool calls at the
boundary](references/improving_agents/techniques/guard-tool-calls-at-the-boundary.md)).
A general tool that can also write makes each permission check harder to
state and to test.

## Not a pattern here

A chain of calls that is the same each time, such as start, then wait,
then read the result, is one job, not a choice among tools:
[roll-up tool](references/improving_agents/techniques/roll-up-tool.md).
