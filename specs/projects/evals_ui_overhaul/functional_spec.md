---
status: draft
---

# Functional Spec: Evals UI Overhaul

Every eval opens the same page. It shows what the eval checks, which judge scores it, how much data it has, and how each run configuration scores. Setup steps and judge comparison are one click below it. Layout and components are in [ui_design.md](ui_design.md).

## 1. What decides the screen today

The split isn't "eval builder or not". It's whether the eval has a spec.

| How the eval was made | Has a spec? | Page it opens today |
|---|---|---|
| Eval Builder | Yes. The builder still creates one | Spec page: description, properties, compare table |
| Manual, from a template with an LLM judge | Yes | Spec page, with a "Configure Eval" button to the steps page |
| Manual, with a rule-based judge (Exact Match, Code, Tool Call Check…) | No | Steps page, at `/legacy/{eval_id}`. No compare table |
| Made before specs existed, or through the API without one | No | Steps page, at `/legacy/{eval_id}`. No compare table |

So newly made rule-based evals get the "legacy" page too.

**Rule for this project:** the eval is the thing the user opens. A spec, if there is one, only supplies the description, its example fields and the tags. No URL, title, breadcrumb or label mentions specs.

## 2. The eval page

### 2.1 What it answers, in order

1. What does this eval check?
2. Can I trust it? (judge, human ratings, amount of data)
3. Which run configuration does best?
4. If it can't score yet, what do I do next?

### 2.2 Header

- Title: the eval's name. Breadcrumb: `Evals >`.
- Subtitle: the start of the description, cut to about 160 characters at a word boundary. Markdown is stripped and headings are skipped. The text comes from the spec's main description field, or from the eval's own description if there's no spec.
- **Full Description** opens a dialog with every description field and its examples. The link only shows when there's more to read than the subtitle.
- No description: no subtitle and no link.
- **Archive / Unarchive** and **Edit** are on every eval. Today evals without a spec have no Archive button.
- Edit changes the name, and has Delete. For an eval with no spec it also edits the description, as today. For an eval with a spec the description stays read-only: the judge's prompt was written from it, so editing it alone would make the two disagree.

### 2.3 Setup card

An eval **can score** when it has a default judge and at least one test case.

The card shows only when the eval can't score. It names the next step, shows progress, and has the page's primary button.

| Eval | Card | Button |
|---|---|---|
| Uses the setup steps (section 3) | "Finish Setting Up This Eval", with the first unfinished step | Continue Setup, to the setup page |
| Data made by the Eval Builder or an agent, no default judge | "Choose a Default Judge" | Compare Judges |
| Data made by the Eval Builder or an agent, no test cases | "This Eval Has No Test Cases". Says to add them the way they were made | None |

Once an eval can score, the card is gone for good. Smaller gaps (few test cases, unrated cases) show as a warning icon next to the number they're about. They never bring the card back.

### 2.4 Core facts

Three groups. Values are short: never a sentence, never a raw dataset tag.

**Judge** (the default judge)

| Row | Value |
|---|---|
| Name | The judge's name, or "None yet" |
| Type | LLM as Judge, Code, Exact Match… |
| Model | Model and provider. Only for judges that use one |
| Human Ratings | "6 cases", or "9 of 15" while some are unrated. Links to those cases in the dataset. Hidden for rule-based judges with no ratings |

- **Judge Details**: a dialog with the judge's prompt or settings. Hidden with no judge.
- **Compare Judges**: the judges page (section 4). With no judge at all, the button is **Add Judge**.

**Data**

| Row | Value |
|---|---|
| Test, Training, Validation | "20 cases", or "None" when the eval doesn't have that split. Links to the cases when they're in the dataset |
| Environment | The OpenEnv server's name and link. Only when the eval has one |

- Each row's tooltip says what the split is for, and names its dataset tag.
- **Add Data**: today's add-data flow. Hidden when the data was made by the Eval Builder or an agent, because that flow can't add to it.

"Golden dataset" leaves this list. It isn't a split the eval runs on. It's how the judge is checked, so it's now the Human Ratings row under Judge.

**Details**: Priority, Status, Tags, Evaluates ("Full conversation" or "Final answer", replacing "Conversation History: Included"), Setup, Created, ID.

- Priority and Status can be edited on every eval.
- Tags show when the eval has a spec, because that's where tags are stored. See question 3 in section 9.
- Setup shows only for evals that use the setup steps, once the card is gone. It reads "Complete" or "3 of 4 steps", and links to the setup page.
- Only the eval's ID is shown. The spec's ID is dropped.

### 2.5 Compare Run Configurations

On every eval, and the only place for it. The separate `compare_run_configs` page goes away.

- **Rows:** the task's run configurations, default first, then by score, as today.
- **Columns:** run configuration, one per score, test cases, actions.
- **Scores:** pass/fail as a percentage, five-star as "4.4", custom as a number. Same formatting as the Compare page. Today a 90% pass rate reads "0.90".
- **Test Cases:** "20 of 20", "4 of 10" in the caution color, or "Not run". Replaces "Complete" and "40% Complete". Skipped cases are counted under it.
- **Actions:** **Results** when there are any, **Run Eval** when cases are missing. OpenEnv mismatches keep today's disabled button and explanation.
- **Add Run Configuration** and **Run All Evals** as today.
- **Compare across all evals** links to the Compare page.
- With an eval that has one score, the column is called "Pass Rate" or "Score" instead of repeating the eval's name.

**Choosing a judge.** With two or more judges, a judge select sits above the table. It starts on the default judge and has a New Judge option. The choice is in the URL (`?judge=`), so it can be shared. Choosing a judge that isn't the default shows today's warning. With one judge there's no select.

**When it can't score**

| State | What the section shows |
|---|---|
| No judge, or no test cases | One sentence on what will appear here, and how many run configurations are ready. No table |
| Judges and test cases, but no default judge | The table, using the first judge, with the setup card above |
| No run configurations | Today's empty state, with Add Run Configuration |

The page has one primary button: Continue Setup while the card shows, otherwise Run All Evals.

### 2.6 Loading and errors

- If the eval itself fails to load, the page shows the error.
- If counts, scores or run configurations fail, that section shows its own error and the rest of the page works. Today one failed request blanks the whole page.

## 3. Setup page

Today's checklist, on its own page, minus the last step and the properties list.

| Eval | Steps |
|---|---|
| LLM judge, or no judge yet | Define Goals, Create Eval Data, Human Ratings, Find the Best Judge |
| RAG | Define Goals, Create Eval Data, Add a Judge |
| Rule-based judge | Define Goals, Create Eval Data, Judge. **New:** no Human Ratings step. Exact Match doesn't need checking against human taste |
| Data made by the Eval Builder or an agent | No setup page. The URL goes to the eval page |

- "Find the Best Way to Run this Task" is dropped. That's the eval page now. When every step is done, the page says so and offers **Compare Run Configurations**, back to the eval page.
- Completion rules, suggested minimums (25 test, 12 rated), and the skipped and partial states stay as today.
- The progress widget's "return to the eval" link comes back here while setup is unfinished, otherwise to the eval page.
- Creating a manual eval lands on the eval page, where the setup card is the obvious next thing.

**How we tell:** an eval's data was "made by the Eval Builder or an agent" when its test split holds eval inputs rather than dataset runs. Today's page uses the same check to hide Add Eval Data. No new flag is needed.

### Why builder evals nag for ratings today

The builder saves the 6 cases the user reviewed as the golden set. Today's pages warn below 12, and again below 25. Every builder eval trips both. After this project, builder evals never ask for ratings and never show a "too few ratings" warning.

## 4. Judges page

Today's Compare Judges, renamed **Judges** and open to every eval.

- Breadcrumb: `Evals > {eval name} >`.
- The Evaluator Properties block is removed. The rated-case count moves into the table's subtitle.
- Set as Default, removing the default, Add Judge, Instructions, the metric select, Run All and the reference-data warnings stay as today.
- For builder evals the subtitle says "Compares each judge with the 6 cases you reviewed when you created this eval." The small-sample and "add human ratings" warnings don't show.
- Evals with no human-rated set (RAG, some API evals) list their judges with details and default, without the match-to-ratings column, metric select or run button. Today nothing links RAG evals to this page.

Adding a judge keeps its two steps (pick a type, configure it), with the same corrected breadcrumbs. It returns to the page it was opened from.

## 5. Run results page

Contents unchanged, including the test-set warning. It gains the breadcrumb it lacks: `Evals > {eval name} >`.

## 6. URLs

| Page | New URL, under `/evals/{project}/{task}` | Old URLs that redirect, under `/specs/{project}/{task}` |
|---|---|---|
| Evals list | (root) | (root) |
| Eval page | `/{eval_id}` | `/{spec_id}`, `/{spec_id}/{eval_id}`, `/legacy/{eval_id}`, `…/{eval_id}/compare_run_configs` |
| Setup | `/{eval_id}/setup` | None |
| Judges | `/{eval_id}/judges` | `…/{eval_id}/eval_configs` |
| Add judge | `/{eval_id}/judges/new`, `/judges/new/{type}` | `…/{eval_id}/create_eval_config`, `…/create_eval_config/{type}` |
| Run results | `/{eval_id}/results/{judge_id}/{run_config_id}` | `…/{eval_id}/{judge_id}/{run_config_id}/run_result` |
| Compare, builder, templates, manual form | `/compare`, `/builder`, `/select_template`, `/spec_builder` | Same names |
| Kiln Pro sign-in | `/evals/pro_auth` | `/specs/pro_auth` |

- Redirects keep query strings and `#` links, and replace the history entry so Back works. `selected_eval_config` becomes `judge`.
- `/specs/…/{spec_id}` looks up the spec to find its eval. If there's no eval, it shows "This eval's data is missing" with the spec's name, a way to delete it, and a link to Evals.
- Only web page URLs change. The `/api/…/specs` endpoints, the data model and files on disk don't.
- Links from outside the web app keep working through the redirects: the harness tuner, the Kiln skill, docs.kiln.app and chat history. In-repo ones are updated. The Kiln MCP server may be newer than the user's app, so its links move only if we can be sure the app has the new routes.
- Page analytics are keyed on route, so dashboards that filter on `/specs/` need updating at release.

## 7. Nothing lost

| Today | After |
|---|---|
| Spec page: description fields | Subtitle and Full Description dialog |
| Spec page: Eval ID link, Eval Status, Configure Eval | Gone. The page is the eval, and the setup card covers status |
| Type: "LLM (Issue)" | Judge > Type. The template name moves to the Full Description dialog |
| Steps page: checklist | Setup page |
| Steps page: description in the sidebar | Subtitle |
| Steps page: dataset tags | Tooltips, and the dataset links |
| Steps page: goals | Table columns, and step 1 of setup |
| Steps page: add data, rate data | Setup page, plus Add Data and Human Ratings on the eval page |
| Compare Run Configs page: judge select, New Judge, default warnings | Judge select above the table |
| Compare Run Configs page: RAG "Set as default", Judge Instructions, Create a Judge screen | Judges page, Judge Details, and the setup card |
| Priority, status, archive: only on the page of an eval with a spec | On every eval's page |

## 8. Out of scope

- The evals list page's content. Only its URL moves.
- What the Compare page, Eval Builder and manual creation forms do. Only their URLs move.
- Removing specs from the data model or API.
- A screen to browse an Eval Builder eval's cases before it runs. None exists today. Results shows them after a run.
- A judge-to-human agreement number on the eval page, and a one-line summary written by the builder for the subtitle. Both are good follow-ups.

## 9. Questions to confirm

1. **Layout:** three fact groups above a full-width table, with no sidebar? *Recommended.* The alternative and its cost are in `ui_design.md`.
2. **Score ranges:** show the Compare page's range bar next to each score? *Recommended.* 80% and 95% look decisive on 20 cases, and often aren't. It needs a small server change.
3. **Tags** are stored on the spec, so evals without one can't have them. *Recommended:* leave that, and hide the row. Moving tags onto the eval also touches the list and Compare pages.
4. **Order with the list page work:** new pages are built at `/evals/` first, and the list, compare and builder files move last. *Recommended,* so the other agent doesn't have files renamed underneath it.
5. **Rule-based judges:** drop their Human Ratings step? *Recommended.*
