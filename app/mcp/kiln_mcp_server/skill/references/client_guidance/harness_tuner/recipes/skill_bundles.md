---
name: skill_bundles
description: Build and fork a project skill in job scratch.
---

# Build and fork a project skill in job scratch

The evidence boundary is in `references/knowledge/train_val_test.md`.

How to build the skill artifact when the item's lever is `skill`.

Create a new project skill by sending its complete text bundle to Kiln. Keep edits in the scratch directory assigned to this build or probe.

## 1. Author the bundle in scratch

Layout, under any directory inside your `scratch_dir` (e.g.
`<scratch_dir>/skill_bundle/`):

```
skill_bundle/
  SKILL.md                    # required, at the root
  references/…                # optional; nested subdirs fine; UTF-8 text only
  assets/…                    # optional; UTF-8 text only
```

Do NOT write a `skill.kiln` — the installer mints the id and writes the
sidecar itself. See the bundle endpoint for size limits. No symlinks.

Create the bundle under the assigned scratch directory with your client’s file-writing tool. Create parent directories in scratch as needed.

## 2. Progressive disclosure — the shape of a good skill

A skill is a tiered document; each tier costs context only when the model
actually reaches it:

1. **The description** (frontmatter, duplicated into `skill.kiln` by the
   installer) sits in the tool listing of EVERY conversation, loaded or
   not. It decides whether the skill gets invoked at all, and it carries
   the resource-path index (section 3).
2. **The SKILL.md body** loads when the subject agent calls its skill tool by name: general guidance
   plus a MAP of the reference files — for each one its full
   `references/...` path and one line on what it covers and when to read
   it. That line names what the file CONTAINS — its key terms, the words a
   question about it would use — not only its title: a model matches a
   question to a file by those words. The body orients; it never
   duplicates reference content.
3. **`references/` files** load individually via
   the subject agent’s skill tool with both the skill name and the full resource path, only when the
   task at hand needs that topic.

Partition `references/` by topic, one file per coherent subject
(per-resource endpoints, global conventions, policies, …), so a
conversation pays for exactly the topics it touches — a task about
returns loads the returns reference, not the whole corpus. A
monolithic SKILL.md defeats the tiering: everything loads on every
invocation. The shape that works is a short body mapping 6–8 topic files.

This section is for a skill with `references/` files. When the item asks
for a flat skill, write only the description and the `SKILL.md` body. Do
not split it into reference files: that is a different mechanism from the
one the item tests.

### When the model is lost in a long prompt or one big skill

The knowledge skill's playbook for this failure (lost in long
instructions) makes the FIRST arm structural, not a rewrite of the text.

1. Cut the long text into topics — one `references/<topic>.md` per
   coherent subject, each self-contained (a reader who opens only that file
   can act).
2. Write a SKILL.md body that is only the map: one line per file, its full
   `references/...` path, its key terms, when to read it. No content that
   also lives in a reference file.
3. Put the full path index in the description with a one-clause
   disambiguator per path and close with "No other resource paths exist —
   never guess one".
4. Do NOT let the router narrate an order of operations ("load conventions
   first, then look up the case"): it changes the model's call order and can
   break a criterion the bundle was not aimed at. State what each file covers;
   let the task decide the order.
5. The bundle is measured on its target evals, like every arm (the
   planner's lean-target default). When it fixes its target, the val gate
   measures every eval before a promotion. Step 4 lowers the risk to the
   other evals.

Inspect validation messages returned by Kiln. A failed validation creates no skill. Fix the named fields or paths in your scratch copy.

## 3. The SKILL.md contract

Frontmatter with exactly two keys — it is the single source for both:

```
---
name: <kebab-case-name>
description: <the decision-point text — see below>
---

<body — non-empty>
```

**Name rules** (rejected otherwise): ≤64 chars, only `a-z0-9-`, starts with
a lowercase letter, no leading/trailing `-`, no `--`, not the reserved word
`skill`, and not a name any existing skill already carries — names are
install-once, so a new version of a skill is a NEW name (`…-v2`).

**The description is the highest-leverage text in the whole skill.** It is
the only per-skill text at the model's tool-selection decision point.
Within its 1–1024 chars: say what the skill covers, give the invocation
(the subject first calls its skill tool by name), then **inline the full resource-path index**
— every `references/...` path with a one-clause disambiguator that names its
key terms — and close with "No other resource paths exist — never guess
one." A resource-less
flat skill instead says it has NO resource files and to never pass a
resource path.

**The body stays short** — the tier-2 map of section 2, nothing more. Index
resources by their full `references/...` path in the body too, never bare
filenames.

## 4. Cloning or rewriting an existing skill

List the files using `references/knowledge/api_docs/get_api_projects_project_id_skills_skill_id_files.md` and read each file using `references/knowledge/api_docs/get_api_projects_project_id_skills_skill_id_files_path.md`. Copy the text files into scratch, give the new version a new name and cite its parent in provenance.

### Rewriting an inherited skill

The skills the parent attaches are config, the same as its prompt. "A skill
is immutable" means the OBJECT cannot change after install, not that the
skill is off-limits: a change is a new version. When the item's failure
comes from an inherited skill — it is wrong, stale, monolithic, contradicts
the task, or carries data shaped like test cases — rewrite it instead of
adding prompt rules around it:

1. Read and copy its text files as above.
2. Change it the way the item says. **Split** a monolithic body into topic
   files with a map; **merge** skills that cover one subject; **restructure**
   it into progressive disclosure; **scrub** it — remove names, ids, numbers
   and examples that copy records or cases, and keep the rule each one was
   standing in for.
3. Install it under a new name, with the old skill's id first in
   `derived_from_ids`: the generality check then diffs it against the
   version it replaces, not as a new skill in full.
4. On the new run config, attach the new version and detach the old one.
   Keeping both attached gives the model two versions of one subject.

A long reference document that the parent serves through a lookup tool
(paged, searched or by section) can move into a skill the same way: a
contents file that names what each section contains, one `references/`
file per section, and the lookup tool dropped on the same run config.

## 5. Install

Send `POST /api/projects/{project_id}/skills/from_bundle` with `files` mapping relative names to UTF-8 contents. Include `SKILL.md` and the resources the skill references. Supply `provenance` with `origin: "agent"`, notes and parent skill IDs. Read `references/knowledge/api_docs/post_api_projects_project_id_skills_from_bundle.md` before sending the body. Attach the returned `tool_id` on the new candidate. A binary inherited asset cannot be copied via this text route. Report such a gap before forking. Confirm in a train trace that the subject actually opened the intended resources.

## 6. Prohibitions

- Write the bundle only inside the job’s assigned scratch directory.
- Never modify another experiment's skill, and never re-use a skill name.
- The installer writes `skill.kiln`'s description from your frontmatter —
  they cannot diverge, so don't try to manage the sidecar yourself.
