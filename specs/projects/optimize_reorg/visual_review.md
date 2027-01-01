# Visual Review and Manual Tests

What a person checks in the final version: the visible changes that are easy to forget, then the bug fixes to try again by hand. Nothing ships while a box is unticked.

- Only a person ticks a box.
- A phase adds a line when it makes a real visible change that someone could miss. Small things such as a breadcrumb or a label don't go here.
- A bug fix gets two boxes: one for when it works, and one for when it fails. It names the Playwright test that covers the same thing.

## Sidebar

- [ ] **Narrow sidebar**, with the Assistant panel open: the new items and order, and how the items under Run Configs show
- [ ] The slide-in menu in a small window
- [ ] Run Configs unfolding and folding, also in a short window

## Pages

- [ ] Run Configs, with scores: the chart above the list
- [ ] Run Configs, for a new task: the empty state that explains run configs, with one button
- [ ] Run Configs, with one run config: only the list, without a Compare button
- [ ] Run Configs, with two or more run configs but fewer than two scored: "Create Eval" for a task with no evals, "Open Evals" for a task with some
- [ ] Run Configs, while you select: only one blue button, and Compare from two selected
- [ ] Compare, without the chart
- [ ] Experiment Evolution, for a task where no run config has a parent: "Open Run Configs". Nothing in the app links to it then, so open it by its address
- [ ] Optimize, for a task that's ready to tune
- [ ] Optimize, for a new task: **no run config and no eval**, so both setup steps show
- [ ] Optimize, with a run config but **no eval with a judge**, so only that step is left
- [ ] Optimize, with an eval but **no run config**, so only that step is left
- [ ] Optimize, when no run config has a parent: the Harness Tuner card has no "Experiment Evolution" part
- [ ] Optimize in a narrow page, such as with the Assistant panel open in a 1280px window: two cards show per row
- [ ] The Manual Tuning cards: the same outline as the Harness Tuner card, and a hover that shows they're buttons
- [ ] Sub-Agents: the list, the empty state that explains sub-agents, the add page, and the page of one sub-agent
- [ ] Add Tools, on a laptop screen and in a narrow window
- [ ] Dataset, with the Generate Synthetic Data button, and an empty one without it in the header

## Easy to miss

- [ ] The Assistant page, logged out: two equal choices, "Connect Your Agent" on the left, and three logos of the same visual size
- [ ] The Assistant page, logged in: "Also in Claude, Codex" with logos, and no Beta badge
- [ ] The same in the **Assistant side panel**: logged in, and logged out with the two choices stacked
- [ ] The same in a small window, where the Assistant is a dialog: "Connect MCP" and "Also in" close it and open Connect Your Agent
- [ ] Sub-agents in the Tools list and in the tool picker
- [ ] Links from an older Harness Tuner: Compare opens with its run configs, and the graph opens
- [ ] The new name of the graph inside Harness Tuner

## Fixes to Try Again

### Before you start

- **Use a test project.** Some steps delete or change data. From a checkout, `.agents/scripts/playwright_server.sh start` opens Kiln at `http://localhost:6544` with a project you can break. It has 3 documents, 1 eval, and no sub-agents: where a part needs more, add it first. `reset` brings the project back.
- **Block a request**, to make Kiln fail. In Chrome, open the DevTools (F12), press Ctrl+Shift+P (Cmd+Shift+P on a Mac), and run "Show Request conditions". Before Chrome 144 it's "Show Network request blocking". Add the pattern from the step, and turn it on only when the page has loaded. The error then says "Failed to fetch". Turn it off to try again.
- **Slow down the network:** in the DevTools' Network tab, pick "3G". The next page can take 20 seconds to open. Pick "No throttling" before you check the result.
- **Follow a link.** A typed address loads the whole app again, which hides these bugs. A link in the Assistant's chat doesn't. Without one, paste this in the DevTools console, with the address of the second page. Chrome may ask you to type "allow pasting" first.

  `a = document.createElement("a"); a.href = "/settings/edit_task/PROJECT/TASK"; document.body.append(a); a.click()`

- PROJECT, TASK, and the other IDs are in the address of the thing's own page.

**Short on time?** These show the changes that a person judges better than a test. The tests cover the rest.

- Part 3: Fails, and Leaving before it fails. Its steps are in "Leaving while it saves, works"
- Part 4: Fails, and An eval's own page fails
- Part 5: Ratings work
- Part 6: with two and three run configs
- Part 8: Dataset Run with a rating, and left while it's deleted
- Part 9: the draft, and the change to a Data Guide. Of the forms, only Create Run Config: Works, and Fails

### 1. The Assistant and Kiln Pro when Kiln's server can't be reached

Data: log in to Kiln Pro, and have a task without a Data Guide. Tests: `assistant_login_check.spec.ts` and `kiln_pro_login_check.spec.ts`. They also cover a server that answers with an error, one that's slow, and a login that's no longer valid.

- [ ] **Works:** open Assistant, then Run Configs with the Assistant panel open. Both show the chat, also after a reload.
- [ ] **Fails:** leave Kiln running and turn off your computer's network. Reload both pages. They still show the chat, and never "Log In to Kiln". Turn the network on and reload: still the chat.

Three pages of Kiln Pro check the login too. Open them by their address: `/generate/PROJECT/TASK/data_guide_setup_copilot`, `/generate/PROJECT/TASK/synth?reason=fine_tune&splits=fine_tune_data%3A1&guide=skip&batch=pro`, and `/specs/pro_auth`.

- [ ] **Kiln Pro works:** the first two open, and the third leads on to Create Eval. None of them shows "Connect Kiln Pro".
- [ ] **Kiln Pro fails:** turn off the network and open the three again, each in its own tab. Each says "Couldn't reach the Kiln server. Check your connection and try again.", and never "Connect Kiln Pro". Turn the network on and click Retry in each: it goes on as in the first box.

### 2. Shift-click in Dataset and in Document Library

Data: five runs, and a tag on the first, third, and fifth. The same for five documents. Test: `range_selection.spec.ts`.

- [ ] **Dataset works:** filter by the tag. Click Select, the first box, then Shift-click the last. It says "3 selected", and Delete says "Delete 3 Runs". Delete them and remove the filter: the other two are still there.
- [ ] **Dataset fails:** the same with `*://*:*/api/projects/*/tasks/*/runs/delete` blocked. The dialog shows the error. Reload and remove the filter: all five runs are there.
- [ ] **Document Library works:** the same steps, with "Delete 3 Documents".
- [ ] **Document Library fails:** the same with `*://*:*/api/projects/*/documents/delete` blocked. The dialog shows the error. Reload and remove the filter: all five documents are there.

### 3. Create Eval keeps your settings when saving fails

Start: Evals, Create Eval, then a judge such as Pattern Match. Test: `create_eval_failures.spec.ts`, for each type of judge.

- [ ] **Works:** fill in every field and save. The list shows the priority. Open the eval, then Compare Judges: the judge has your pattern, match mode, and output to check.
- [ ] **Fails:** three times, each with a new form that you fill in completely. After each error, every field still has what you typed, and leaving the page asks about unsaved changes. Then turn off the block, correct the pattern, and save: it works.
  - Block `*://*:*/api/projects/*/tasks/*/create_evaluator`: the eval isn't saved.
  - Block nothing, and use the pattern `(?<order>[0-9]+)`: Kiln refuses the judge. No eval without a judge stays in Evals.
  - Block `*://*:*/api/projects/*/tasks/*/evals/*`: the error also says "An eval without a judge may be in your list." Afterwards, open the eval with "None" under Type, then Edit, and delete it with the trash can.
- [ ] **Leaving while it saves, works:** fill in a new form, pick "3G", save, and click Dataset in the sidebar at once. It doesn't ask about unsaved changes. Dataset opens, and it's still open 10 seconds later. The eval is in Evals.
- [ ] **Leaving while it saves, fails:** the same with `*://*:*/api/projects/*/tasks/*/create_evaluator` blocked, but wait for the error before you click Dataset. It asks about unsaved changes. Stay: every field still has what you typed.
- [ ] **Leaving before it fails:** the same with `*://*:*/api/projects/*/tasks/*/evals/*` blocked, and click Dataset at once. A message says "Failed to Create Eval", and why. Click OK: Dataset opens, and stays open. Turn off the block too, then delete the eval with "None" under Type.

### 4. Changes to an eval

Data: three evals made from a template, such as "Desired Behaviour". Test: `evals_list_changes.spec.ts`.

- [ ] **Works:** change the priority of one eval, then its status. Select the other two and archive them. The list shows each change, also after a reload. The filter's "Show Archived" shows the archived ones, and you can bring them back.
- [ ] **Fails:** if you archived some, bring them back first. Then do the same with `*://*:*/api/projects/*/tasks/*/evals/*` blocked, and pick a priority and a status that the eval doesn't have. For one eval, a message says "Failed to Change Priority" or "Failed to Change Status", and why. For several, the dialog says which ones it couldn't archive, and why, and they stay selected. The list stays and shows the old values. Turn off the block and archive again: it works.
- [ ] **An eval's own page works:** open an eval from the list. Change its priority, then its status, then click Archive. The page shows each change, also after a reload.
- [ ] **An eval's own page fails:** if it's archived, click Unarchive first. Then do the same with `*://*:*/api/projects/*/tasks/*/evals/*` blocked, and pick a priority and a status that the eval doesn't have. For the priority and the status, it's the same message as in the list. For Archive, it says "Failed to Archive Eval". The page stays and shows the old values. Turn off the block and archive: it works.

### 5. The tags of a document and of a run

Start: Run Configs, Docs & Search, Manage Documents, then a document with a tag. Test: `tag_changes.spec.ts`.

- [ ] **Works:** add a tag and remove another. Reload: both changes are still there.
- [ ] **Fails:** the same with `*://*:*/api/projects/*/documents/*` blocked. The removed tag comes back, the new one goes away, and the error is under the tags. Turn off the block and reload: the tags are as before.

For a run, start in Dataset and open a run with a tag. Do the same under the output on Run, after a run. That calls a model.

- [ ] **A run works:** add a tag and remove another. In Dataset, both changes are still there after a reload.
- [ ] **A run fails:** the same with `*://*:*/api/projects/*/tasks/*/runs/*` blocked. The removed tag comes back, the new one goes away, and the error is above the tags. Turn off the block and try again: it works.

A tag can also bring in something to rate. Test: `requirement_ratings.spec.ts`. Data: two evals made from a template. A run has an eval's goal under its rating when it has the eval's golden tag: for an eval named "Friendly Tone", that's `golden_friendly_tone`. Open a run in Dataset and add the tag of one of them.

- [ ] **Ratings work:** click Pass for the goal. Add the other eval's tag: the first goal still says Pass, and the second has no rating. Click Fail for it, then remove the first tag: it still says Fail. Add the tag again and reload: each goal has its own rating.
- [ ] **Ratings fail:** block `*://*:*/api/projects/*/tasks/*/runs/*` and click Pass for the second goal. A red icon beside "Rating and Feedback" has the error when you point at it. The second goal says Pass until you reload, and the first is as it was. Turn off the block and reload: each goal has the rating from before.

### 6. "Evals Without Clear Change" in Compare

Data: four run configs with scores, and an eval where they score about the same. The project of the sandbox has three. Test: `compare_page.spec.ts`.

- [ ] Compare two, three, and four run configs, in a window that's 1440px wide, 1280px wide, and 1280px wide with the Assistant open. The label is on one line and complete. When the run configs don't fit, the table scrolls sideways.

### 7. A link from one sub-agent to another

Data: two sub-agents. Test: `sub_agent_links.spec.ts`.

- [ ] **Works:** open the first one and follow a link to the second, `/sub_agents/PROJECT/SUB_AGENT`. Archive it, then unarchive it. Open the first one: it has its own name and "When to Use It", and it isn't archived.
- [ ] **Fails:** follow the link again, then block `*://*:*/api/projects/*/edit_kiln_task_tool/*` and archive. The error shows, the page still shows the second one, and neither has changed. Turn off the block and archive: it works.
- [ ] **Doesn't load:** from the first one, follow a link to `/sub_agents/PROJECT/123`. The page shows an error, and nothing of the first one: no name, no Archive, no Clone. With "3G", a link to the second one never shows the first one's name or buttons while it loads.

### 8. The same bug on other pages

These pages also kept what they had loaded for the first ID, and could save it to the second. Do the same on each one:

- **Works:** open the page for the first task, tool, or project, and type something. Follow a link to the same page for the second, and leave if it asks about unsaved changes. It shows the second one's values, and nothing of what you typed. Make the change. The second one has it, and the first is as it was.
- **Fails:** the same, but block the request before you make the change. The error shows, what you typed stays, and neither has changed. Turn off the block and try again: it works.

Data for all: two tasks in one project, "Refunds" and "Orders", with different prompts. What else a page needs is with the page. Where it says to pick a model, connect a provider first.

**Tasks, skills, and run configs.** Test: `same_page_tasks.spec.ts`

- Edit Task Prompt: `/prompts/PROJECT/TASK/edit_base_prompt`. Change the prompt and save.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*`
- Edit Task: `/settings/edit_task/PROJECT/TASK`. Use a third task as the second one, because you delete it, and do the box that fails first. Change the prompt and save. Then delete the task, and pick another one when Kiln asks for it.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*`
- Clone Task: `/settings/clone_task/PROJECT/TASK`. Save the copy.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks`
- Clone Skill: `/skills/PROJECT/clone/SKILL`, with two skills. Save the copy.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/skills`
- Create Run Config: `/run_configs/PROJECT/TASK/create`. Pick a model and save. It's in the second task's list.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/run_configs`
- Run Configs: `/run_configs/PROJECT/TASK`. Save a prompt for the first task, and a run config that uses it. In that run config's menu, click Clone, then close the dialog. Follow the link and click Create Run Config: its prompt isn't the one you saved for the first task. Pick a model and create it.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/run_configs`
- Edit Project: `/settings/edit_project/PROJECT`, with two projects that have Git Auto Sync. The Git Auto Sync card shows the second one's branch. Click Disable, then Delete. The first one is still connected. If you don't have two such projects, skip this one. The test covers it.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/git_sync/config/*`. The question stays open and shows the error

**Tools.** Test: `same_page_tools.spec.ts`. For an MCP server without an account, add a Local MCP Server with the command `uv` and the arguments `run python -m kiln_ai.tools.mcp_echo_server_for_tests`, when you run Kiln from a checkout.

- Edit Tool Server: `/tools/PROJECT/edit_tool_server/SERVER`, with two Local MCP Servers. Change the description and save.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/edit_local_mcp/*`. The error is in a box titled "Could Not Connect to MCP Server"
- Tool Server: `/tools/PROJECT/tool_servers/SERVER`, with the same two. Archive it. While the second one loads, nothing of the first shows.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/archive`
- Code Tool: `/tools/PROJECT/code_tools/TOOL`, with two code tools. Archive it.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/archive`
- OpenEnv Server: `/tools/PROJECT/openenv_servers/SERVER`, with two OpenEnv servers that are running. Archive it.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/archive`
- New Code Tool: `/tools/PROJECT/add_tools/code_tool`, with two projects. Fill it in and create the tool. In "Save Without Testing?", pick Save Anyway, and confirm that you trust the code when Kiln asks. It's in the second project.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/code_tools`. The question about trust comes only when you try again
- New Code Tool, once you have code: fill in the first page, Continue, and change the code. Follow a link to the same page for the second project. It asks about unsaved changes. Stay: your code is still there.
  - [ ] Works: create the tool. It opens, and nothing asks about unsaved changes
  - [ ] Fails: block `*://*:*/api/projects/*/code_tools`, then create the tool. After the error, the link asks again, and your code is still there. The question about trust comes only when you try again
- New Code Tool, left while it's created: do it once you trust the code. Pick "3G" and create a tool. After Save Anyway, press Escape and click Dataset in the sidebar at once. It doesn't ask about unsaved changes, and Dataset stays open.
  - [ ] Works: the tool is in Tools
  - [ ] Fails: the same, but change `def run` in the code to `def start`. A message says "Failed to Create Code Tool", and why
- New Task from Tool: `/tools/PROJECT/create_task_from_tool?tool_id=mcp::local::SERVER::TOOL`, for two tools of a Local MCP Server. Create the task.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/create_task_from_tool`
- Add MCP Tool As Run Config: `/tools/PROJECT/add_tool_to_task?tool_id=mcp::local::SERVER::TOOL`, for the same two tools. Pick a task and save.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/mcp_run_config`

**Evals.** Test: `same_page_evals.spec.ts`

- Create Eval, for a judge: `/specs/PROJECT/TASK/spec_builder?judge=contains`. Save the eval.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/create_evaluator`
- The eval builder, with Kiln Pro: `/specs/PROJECT/TASK/builder`. Write a description. Each task keeps its own: go back to the first, and its description is there.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/copilot/question_spec`, then Continue
- Create Eval with Kiln Pro: `/specs/PROJECT/TASK/select_template`, for tasks without a run config. Write a description, "Write My Eval", pick a model, and continue. The new run config is in the second task's list.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/run_configs`
- Compare: `/specs/PROJECT/TASK/compare`. Pick "New Run Config" as the baseline, pick a model, and create it. It's in the second task's list.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/run_configs`
- Compare Run Configs of an eval: `/specs/PROJECT/TASK/SPEC/EVAL/compare_run_configs`, with an eval in each task. "Add Run Config", pick a model, and create it.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/run_configs`
- Add Judge: `/specs/PROJECT/TASK/SPEC/EVAL/create_eval_config`, with two evals. Pick "LLM as Judge" and create it. Its prompt is about the second eval.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/evals/*/create_llm_judge_config`
- Eval: `/specs/PROJECT/TASK/SPEC`, with two evals that have tags. Remove a tag from the first and follow the link at once. The second one keeps its own tags.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/specs/*`, then remove a tag from the second

**Data.** Tests: `same_page_generate.spec.ts`, `same_page_runs.spec.ts` for Dataset Run, and `tag_changes.spec.ts` for its Add Feedback

- Data Guide: `/generate/PROJECT/TASK/data_guide`, with a guide for each task. Edit it, "Edit Manually", "Save Without Verifying". For the box that fails, delete the guide.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/data_gen_guide`
- Refine Data Guide: from the first guide, Edit, "Review & Refine". It calls a model. When the inputs show, follow a link to `/generate/PROJECT/TASK/data_guide/refine`. The second one's guide opens. Refine and save that one.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/data_gen_guide`, then save
- Set Up Data Guide: `/generate/PROJECT/TASK/data_guide_setup`, for tasks without a guide. Add an example. Continue calls a model. Save the guide.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/data_gen_guide`, then save
- Set Up Data Guide with Kiln Pro: `/generate/PROJECT/TASK/data_guide_setup_copilot`. Import an example from a CSV file, then Continue.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/copilot/data_guide_job/start`
- The draft that Kiln Pro writes: `/generate/PROJECT/TASK/data_guide_setup_copilot/JOB`, the page after Continue. Start a draft for each task. While the first page still works on its draft, follow a link to the second's. The second task's draft opens. Save it.
  - [ ] Works
  - [ ] Fails: start a new draft for each task, and block `*://*:*/api/projects/*/tasks/*/copilot/data_guide_job/*/result` before you follow the link. When the second draft is finished, the page shows the error and Retry. Turn off the block and retry: it's the second task's draft
- Synthetic Data: `/generate/PROJECT/TASK/synth`, with a session in each task that isn't saved yet. Save All.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/save_sample`
- Create Fine-Tune: `/fine_tune/PROJECT/TASK/create_finetune`, with a run in each task whose tag starts with `fine_tune`. Pick "OpenAI chat format (JSONL)", then create a dataset.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/dataset_splits`
- Dataset Run: `/dataset/PROJECT/TASK/RUN/run`, with two runs. With "3G", the first one shows until the second has loaded, and a spinner is in the place of the trash can. Delete the second.
  - [ ] Works
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/runs/*` before you follow the link. The error shows, "Run ID" is the second one's, and there's no Delete. Turn off the block, go Back, then Forward: each run shows
- Dataset Run, with the question about Delete open: open a run from the list in Dataset, and click Delete. Press the right arrow key.
  - [ ] Works: the question closes, and the next run opens. Click Delete and go Back: it closes again. Dataset still has both runs
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/runs/*` once the question is open, and confirm it. The error shows. Press the right arrow key: the question closes, and the next run can't load either. Turn off the block and open Dataset: both runs are there
- Dataset Run, left while it's deleted: open a run from the list in Dataset, with at least three runs. Pick "3G", delete the run, and press the right arrow key at once. The next run opens and stays, and it never says "Run Deleted".
  - [ ] Works: Dataset doesn't have the first run anymore
  - [ ] Fails: the same, but before you confirm, delete the run in a second tab. A message says "Failed to Delete Run", and why
- Dataset Run, with a rating: open a run from the list in Dataset. Press the right arrow key, rate that run, and go Back. The page shows the first run's answer, without the rating.
  - [ ] Works: rate the first one too. After a reload, each run has its own rating
  - [ ] Fails: with two other runs, block `*://*:*/api/projects/*/tasks/*/runs/*` before you rate the second, and turn off the block before you go Back. The error was there, and after a reload neither has a rating
- Dataset Run, for conversations: with three runs of a multi-turn task. Making them calls a model. Pick "3G", rate the first one, and press the right arrow key at once.
  - [ ] Works: the second one opens and stays, without a rating. Go Back: the first one has it
  - [ ] Fails: the same, but before you rate the first one, delete it in a second tab. The second one opens and stays, without an error
- Dataset Run, with Add Feedback open: with the two conversations that are left from the step before. Open the first from the list in Dataset, and press the right arrow key. Click Add Feedback, type something, go Back, and save.
  - [ ] Works: the page doesn't show the feedback. Go Forward: the conversation that you wrote it for does
  - [ ] Ctrl+Enter: block `*://*:*/api/projects/*/tasks/*/run*`, and write a message under the conversation without sending it. Click Add Feedback, type something, and press Ctrl+Enter (Cmd+Enter on a Mac). The dialog shows the error. Close it: your message is still there, without an error under it. Turn off the block
  - [ ] Fails: block `*://*:*/api/projects/*/tasks/*/runs/*/feedback` before you save. The dialog shows the error and your text. Turn off the block and save: it's the same as above. Then click Add Feedback again, pick "3G", and type something. Delete the conversation in a second tab, save, and press Escape at once: the dialog comes back with the error and your text

### 9. Work that was lost

**A finished draft of a Data Guide.** Test: `data_guide_draft.spec.ts`. With Kiln Pro and a task without a guide, open `/generate/PROJECT/TASK/data_guide_setup_copilot`. Import two examples from a CSV file, then Continue. While Kiln Pro works on the draft, block `*://*:*/api/projects/*/tasks/*/copilot/data_guide_job/*/result`. Once it's finished, the page shows an error.

- [ ] **Works:** click Back to Setup. It asks before it deletes the draft. Click Discard Draft: the setup opens with your two examples, and CSV Imports says 2. Continue makes a new draft. It ends in the same error, for the next box.
- [ ] **Fails:** click Back to Setup, then Cancel. Open the setup by its address: it leads back to the error. Turn off the block and click Retry: the draft opens. This calls a model.

Then start over, on the page that shows the draft. Rate one of its examples first.

- [ ] **Starting over works:** click Restart Data Guide Setup. It says that your draft, your examples, and your ratings will be deleted. Click Cancel: all of it is still there. Click it again, then Discard Draft: the setup is empty.
- [ ] **Starting over after an error:** block `*://*:*/api/projects/*/tasks/*/data_gen_guide_preview` and make a new draft from two examples. It opens with an error in place of its examples. Click Restart Data Guide Setup: it says that your examples are kept. Discard Draft: the setup has both.

**A change to a Data Guide.** Test: `data_guide_edit.spec.ts`. Open `/generate/PROJECT/TASK/data_guide` for a task with a guide. Click Edit, then "Edit Manually", and change the text.

- [ ] **Works:** click "Save Without Verifying". The dialog closes, and the page shows the new guide, also after a reload.
- [ ] **Fails:** the same with `*://*:*/api/projects/*/tasks/*/data_gen_guide` blocked. The dialog stays open with the error and what you typed. Turn off the block and save again: it works.
- [ ] **Closing it works:** change the text, then press Escape, click the ✕, and click beside the dialog. Each time it asks about unsaved changes. Cancel keeps your text. OK closes the dialog, and the guide is as before. Without a change, it doesn't ask.
- [ ] **Closing it while it saves, works:** change the text, pick "3G", save, and close the dialog at once. It doesn't ask, and the page shows the new guide. Do it again, and click Dataset right after you close the dialog: it doesn't ask either, and the guide has your text.
- [ ] **Closing it while it saves, fails:** the same with a task that you can lose, but delete the task in a second tab before you save. The dialog comes back with the error and what you typed. Save again, close it, and click Settings at once: a message says "Failed to Save Data Guide", and why.

**A form for a run config or an MCP server.** Test: `unsaved_forms.spec.ts`. The forms: `/run_configs/PROJECT/TASK/create`, `/tools/PROJECT/add_tools/local_mcp`, `/tools/PROJECT/add_tools/remote_mcp`, and `/tools/PROJECT/edit_tool_server/SERVER`. The last one is for a Local MCP Server, such as the one from part 8. Kiln connects to a server before it saves, so a remote one has to be running: `KILN_TEST_MCP_PORT=6578 uv run python -m kiln_ai.tools.mcp_echo_server_for_tests http` starts one at `http://127.0.0.1:6578/mcp`.

- [ ] **Works:** open each form, change nothing, and click Dataset in the sidebar. It doesn't ask. Open the form again and type a name. Click Dataset: it asks about unsaved changes. On the first form, also go Back and reload: it asks each time. Stay: the form has what you typed. Then fill in the rest and save: it doesn't ask.
- [ ] **Fails:** type a name, fill in the rest, block the request, and save. The error shows, for an MCP server in a box titled "Could Not Connect to MCP Server". Click Dataset: it asks. Stay, turn off the block, and save: it works. The requests:
  - Create Run Config: `*://*:*/api/projects/*/tasks/*/run_configs`
  - The forms for a new server: `*://*:*/api/projects/*/connect_local_mcp` and `*://*:*/api/projects/*/connect_remote_mcp`
  - Edit Tool Server: `*://*:*/api/projects/*/edit_local_mcp/*`, and for a remote server `*://*:*/api/projects/*/edit_remote_mcp/*`
- [ ] **Leaving while it saves, works:** pick "3G", save a new Local MCP Server, and click Dataset at once. It doesn't ask, and Dataset stays open. The server is in Tools.
- [ ] **Leaving while it saves, fails:** the same with the command `nope`. A message says "Failed to Save Tool Server", and why.
- [ ] **A removed row works:** open Edit Tool Server for a server with an environment variable. Add a second one, remove it, and click Dataset: it doesn't ask. Open it again, remove the variable and confirm it, and click Dataset: it asks. Stay and save: after a reload, it's gone.
- [ ] **A removed row fails:** the same with the request blocked. The error shows, the variable is still gone from the form, and it asks. Leave and open the form again: the variable is there.
