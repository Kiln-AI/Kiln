---
title: Scan the document library in code
description: A code tool reads every document of the project's library and returns the exact matches of a term or a pattern, for questions that need all the matches or a count, which a RAG search cannot give.
reviewed: 2026-12-16
status: active
levers:
  - new_tool
applies_to: all
cost: medium
---

# Scan the document library in code

## When to use

All of these hold:

- **The answer needs every match, or a count.** For example: "which calls
  mention the refund policy", "how many contracts name this supplier",
  "list each report that cites this code". A RAG search returns a fixed
  number of chunks. It cannot say that it found all the matches, and it
  cannot count them.
- **The question names what to find in the words of the documents**: an
  exact term, a name, an id, a code, or a pattern that a regular
  expression can state.
- **The source is in the project's document library**, as text files or
  as files with an extraction.
- **The library is small enough to read in one call** within the tool's
  `timeout_seconds`. Each call reads the text of each document again.

## When not to use

- **Kiln Harness Tuner will improve the agent.** A run that must not see
  held-out eval data refuses every `kiln.documents` call, with a
  `DocumentError`. Kiln Harness Tuner's runs are such runs, and so are the
  eval jobs and the agent runs that it starts. So Kiln Harness Tuner
  cannot measure an agent whose tool uses `kiln.documents`: each call of
  the tool fails there, and the scores differ from the scores in the app.
  For such an agent, use a RAG tool. Kiln Harness Tuner: this technique
  is not available to you; use a RAG tool.
- **One or two passages answer the question.** A RAG search finds them
  for less work and less context:
  [RAG or a skill for a knowledge source](references/improving_agents/techniques/rag-or-a-skill-for-a-knowledge-source.md).
- **The question uses other words than the documents.** A scan finds only
  the words it is given. A vector or hybrid search finds text with the
  same meaning.
- **To find the part takes judgment**, not a term or a pattern.
- **Files of the library have no extraction.** A PDF, an image or an audio
  file has text only after an extraction. The scan cannot read it
  before then.
- **The library holds eval items or their expected answers.** A tool that
  reads the whole library can return that text to the agent. The leak
  rules of `references/knowledge/train_val_test.md` apply.

## Alternatives

- [RAG or a skill for a knowledge source](references/improving_agents/techniques/rag-or-a-skill-for-a-knowledge-source.md),
  when a few passages answer each question, or when the questions use
  other words than the documents.
- [Tune the search type and the chunker](references/improving_agents/techniques/tune-the-search-type-and-the-chunker.md),
  when a RAG tool is attached, the questions name an exact term, and a
  few hits are enough. A full-text or hybrid search finds exact terms.
- [Cheap reader for a large source](references/improving_agents/techniques/cheap-reader-for-a-large-source.md),
  when the part to find takes reading and judgment.

## How

The change is one new code tool: the lever
[new_tool](references/levers/new_tool.md). The calls that read the library
are in `references/knowledge/code_tools.md`. A RAG tool that is attached
stays attached. The two tools answer different questions.

1. **Check that the library has the text.** List the documents and their
   kinds. A file that is not text needs an extraction.
2. **Write the code.** List the documents, with a tag filter when the
   questions are about one part of the library. Read their text in one
   request with `read_many`. Search each text with the stdlib `re` module.
3. **Return little.** For each match, return the document name and one
   short line of context. Cap the number of matches. Give the total count
   and the number of documents that match, so that a count does not need
   the whole list:
   [cap and preview wrapper](references/improving_agents/techniques/cap-and-preview-wrapper.md)
   gives the pattern.
4. **Make the parameters plain.** For example: `pattern`, `ignore_case`
   and an optional `tag`. On a pattern that does not compile, return an
   error that the agent can act on:
   [errors the agent can act on](references/improving_agents/techniques/errors-the-agent-can-act-on.md).
5. **Write the description for the model.** Say that the tool searches
   every document for the exact words or the pattern, that it does not
   find other words with the same meaning, and that it returns counts.
   When a RAG tool is attached too, say when to use each.
6. **Dry-run it** on a term that you know is in a document, and on a term
   that is in no document.

## Check that it took effect

Smoke on two or three train items that need all the matches or a count.
In each trace, find a call of the new tool with a term from the question.
Compare the count that the tool returned with the documents that you know
hold the term. The answer must use the returned matches.

## Budget

Medium cost: a new tool and its description, and a run config to measure.
It is cheap to build when the library is extracted. The time of each call
grows with the size of the library. On a small budget, take it when the
traces show missed matches or wrong counts after a RAG search.

## If it does not move the evals

It must move an eval. The tool exists to fix answers that miss matches or
give wrong counts. When the agent calls the tool and the answers stay
wrong, read the returned matches. When they hold the right documents, the
agent does not use them. When they do not, the term or the pattern was
wrong for the question.

## Priors

None yet.

## Confidence

Low. The reason is in the tools: a RAG search returns a fixed number of
chunks, so it cannot list all the matches or count them, and a scan in
code can. Public coding agents search files with exact patterns and then
read them, often in place of a vector index. No measurement of ours
exists for agents built in Kiln.
