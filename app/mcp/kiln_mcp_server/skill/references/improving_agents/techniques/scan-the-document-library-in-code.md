---
title: Scan the document library in code
description: A code tool reads every document of the project's library and returns the exact matches of a term or a pattern, for questions that need all the matches or a count, which a RAG search cannot give.
reviewed: 2026-12-17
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
  exact term, a name, an id or a code. A pattern that a regular expression
  can state also fits.
- **The source is in the project's document library**, as plain text,
  Markdown or HTML files, or as other files with an extraction.
- **The library is small enough to read in one call.** A dry run on the
  whole library ends well inside the tool's `timeout_seconds`. Each call
  reads the text of each document again.

## When not to use

- **One or two passages answer the question.** A RAG search finds them
  for less work and less context:
  [RAG or a skill for a knowledge source](references/improving_agents/techniques/rag-or-a-skill-for-a-knowledge-source.md).
- **The question uses other words than the documents.** A scan finds only
  the words it is given. A vector or hybrid search finds text with the
  same meaning.
- **The part to find needs judgment**, not a term or a pattern.
- **Many files of the library have no extraction.** Only plain text,
  Markdown and HTML files in UTF-8 are read as uploaded. A PDF, a CSV, a JSON file,
  an image, an audio or a video file has text only after an extraction.
- **The library holds copies of eval items**, for example an export of
  past runs with their outputs. A scan can return that text to the agent,
  against the leak rules of `references/knowledge/train_val_test.md`. Leave
  those documents out with a tag filter in the code, or do not scan that
  library.
- **Kiln Harness Tuner: the task's input is the term to find.** Your runs
  hide each document that contains every part of a val or test input
  (`references/knowledge/code_tools.md` gives the rule). For an input such
  as `{"supplier": "Acme Corp"}`, each document that names the supplier is
  hidden on the items that you score. The tool then finds no match there.
  An input that is a full question is rarely affected. Read a few train
  inputs before you plan the candidate.

## Alternatives

- [RAG or a skill for a knowledge source](references/improving_agents/techniques/rag-or-a-skill-for-a-knowledge-source.md),
  when a few passages answer each question, or when the questions use
  other words than the documents.
- [Tune the search type and the chunker](references/improving_agents/techniques/tune-the-search-type-and-the-chunker.md),
  when a RAG tool is attached, the questions name an exact term, and a
  few hits are enough. A full-text or hybrid search finds exact terms.
- [Cheap reader for a large source](references/improving_agents/techniques/cheap-reader-for-a-large-source.md),
  when the part to find needs reading and judgment.

## How

The change is one new code tool: the lever
[new_tool](references/levers/new_tool.md). The calls that read the library
are in `references/knowledge/code_tools.md`. Read the library only with
`kiln.documents`. The project folder skips the checks that hide held-out
data, and its files are not the text that a read gives. Keep an attached
RAG tool when other questions still need it.

1. **Check that the library has the text.** List the documents and their
   `mime_type`. A file that is not plain text, Markdown or HTML needs an
   extraction. Dry-run a tool that reads every listed id with `read_many`.
   Its error names the documents that have no text.
2. **Write the code.** List the documents, with a tag filter when the
   questions are about one part of the library. Read their text in one
   request with `read_many`. One document with no text makes `read_many`
   raise `documents.DocumentError` for the full list. On that error, read
   the documents one at a time with `read`, and skip each one that raises.
   Return the names of the skipped documents, so that the agent knows that
   the result is partial. Text from a PDF often splits a term across
   lines. So before a search for a literal term, prepare the text in this
   order. A hyphen at a line end can split a word (`suppli-` then `er`) or
   be part of the word (`well-` then `known`). First, make two forms of
   the text: one that removes the line break after each such hyphen
   (`well-known`), and one that removes the hyphen and the line break
   (`supplier`). Then change each run of whitespace to one space, in the
   two forms and in the term. Count a match at one place one time only.
   Search for a pattern (`is_regex`) in the text as it is, so that `^`
   and `$` still find the start and the end of a line.
3. **Return each match, with little text.** Give the total count, the
   number of documents that match, and the name of each document that
   matches. For a pattern, give each different value that it matched,
   with its count, for example each invoice id that `invoice-[0-9]+`
   finds. Give one short line of context for the first matches only,
   and say when the tool cut the context. A count or a list then stays
   complete:
   [cap and preview wrapper](references/improving_agents/techniques/cap-and-preview-wrapper.md)
   gives the pattern. The tool returns lines, not documents. When an
   answer needs more of a document, the agent needs a RAG tool or a read
   tool too.
4. **Make the parameters plain.** For example: `term`, `is_regex`,
   `ignore_case` and an optional `tag`. Match `term` as literal text
   (`re.escape`) unless `is_regex` is true. A term such as `$5.00` or
   `U.S.` is also a valid regular expression that matches other text, with
   no error. Give the library's tags as an `enum` in `parameters_schema`.
   Return an error that the agent can act on when a pattern does not
   compile, when a search runs out of time (the bundled `regex` module
   takes a `timeout`), and for each other `DocumentError`:
   [errors the agent can act on](references/improving_agents/techniques/errors-the-agent-can-act-on.md).
5. **Write the description for the model.** Say that the tool searches
   every document for the exact words or the pattern, that it does not
   find other words with the same meaning, and that it returns counts.
   When a RAG tool is attached too, say when to use each.
6. **Dry-run it** on a term that you know is in a text file, on a term in
   an extracted file when the library has one, and on a term that is in no
   document. Note the time of each call. Keep it well below
   `timeout_seconds`, because the library can grow.

## Check that it took effect

Smoke on two or three train items that ask for a list or a count. In each
trace, find a call of the new tool with a term from the question. Compare
the list or the count that the tool returned with the expected answer of
the train item. A difference shows a missed match (steps 2 and 3).
Kiln Harness Tuner: a difference can also show a hidden document. Check
that the answer uses the returned matches.

## Budget

Medium cost: a new tool and its description, and a run config to measure.
It is cheap to build when each document is text or has an extraction. The
time of each call grows with the size of the library. Kiln Harness Tuner:
each call is slower in your runs, because `list` also reads each text to
check it. On a small budget, take it when the traces show missed matches
or wrong counts after a RAG search.

## If it does not move the evals

It must move an eval. The tool exists to fix answers that miss matches or
give wrong counts. When the agent calls the tool and the answers stay
wrong, read the returned matches.

- If the matches hold the right documents, the agent does not use them.
  Change the tool's description or the prompt.
- If the matches are wrong, the term or the pattern did not fit the
  question. Change the parameter descriptions.
- Kiln Harness Tuner: if the tool finds no match for a term that the
  documents hold, your runs can hide those documents (`When not to use`).
  A change of the tool does not fix this.

## Priors

None yet.

## Confidence

Low. The reason is in the tools: a RAG search returns a fixed number of
chunks, so it cannot list all the matches or count them, and a scan in
code can. No measurement of ours exists for agents built in Kiln.
