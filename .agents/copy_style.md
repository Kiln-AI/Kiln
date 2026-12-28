## Copy Style

How to write every text a user can see in the app: titles, subtitles, buttons, menu items, help text, empty screens, errors, and labels for screen readers. Use it from the first draft on, also in a spec or a comp. How text looks is in `frontend_design_guide.md`.

We write for people with and without a technical background, in short, plain words. Technical terms are fine where they're the normal word for something.

Consent and legal texts are the exception. Report a problem in one, but don't reword it: a person decides that.

### Text says what and why. The button says how.

Say what something is, or why you'd want it. Leave out the steps, how it works inside, and what happens next: the button says how, and the docs explain the rest. Text that explains how a feature works belongs in the docs, even when it's correct.

| Don't | Do | Problem |
|---|---|---|
| Run your task once, then save the setup. | A config to start optimization from. | Steps. Say what it is |
| Every way you've set up this task: its prompt, model, and tools. | Saved configs for running your task: model, prompt, tools, and more. | Talks around it. Name the thing |
| Adding data will allow the model to improve at its task. | *(delete it)* | True of anything, and says nothing |
| When you finish these steps, you'll get a command to run. | *(delete it)* | The page already shows the steps |

- **Every text adds something.** Read it with the title above it and the button beside it. If it repeats one of them, or nobody would miss it, delete it. No text is better than filler.
- **Write about this feature,** not about Kiln in general. A line that would fit on any page is the product's pitch.
- **Name the gain in the user's terms,** such as quality, cost, speed, or less work. Not "powerful", "advanced", or "seamless". A text that starts with the user's work ("Change", "Set up", "Configure") usually leaves the gain out: say what the work is for.
- **Don't describe the page.** No "click", "hover", "above", or "use the dropdown". If people need that, change the design. Steps outside Kiln, such as getting an API key, are fine.

### What each text is for

| Text | What it says | Form |
|---|---|---|
| Page title | The page's name, as in the sidebar | Title Case |
| Subtitle of a page or section | What you find or get here. Not the title in other words | One short line |
| Text on a card or in a list of choices | What you get if you pick it. Not its title again | One line where it's shown |
| Empty screen | What the thing is, then why you'd want it. It's the one place that teaches the concept | Two short sentences, then the button |
| Tooltip, `info_description` | The one fact that a newcomer lacks, to keep it out of everyone else's way | One or two short sentences |
| Placeholder, empty choice in a list | What goes there, by its name: "Select a model" | No period |
| Button that does something | The action and its object: "Create Eval", "Generate Synthetic Data" | Verb first, Title Case |
| Button or link that opens something | The name of that thing: "Full Trace", "Eval Description". "Open" may come first: "Open Evals". Never "View ...", apart from "View Eval" on a success screen | Title Case |
| Requirement | What must be true: "Must be in snake_case format." Not "Use snake_case.", which reads as advice | A statement with "must" |
| Error | What went wrong, and what to do about it | One or two sentences |

### One name for one thing

- A thing has the same name in the sidebar, page title, breadcrumb, buttons, text, dialogs, and screen-reader labels. If they differ, ask the owner which one is right. Don't switch between a long and a short form, such as "Run Configuration" and "Run Config".
- Names in the code aren't names in the app. Take the name from the screen, not from the file or the variable.
- On the page of one thing, a button leaves out its name: "Delete" on a document's page, not "Delete Document". On a list, it keeps it: "Add Document".
- Use the user's word, not the internal one. "Create Eval", not "Eval With a Judge".
- Names of features are capitalized in a sentence (Harness Tuner, Kiln Pro). Ordinary things aren't (a run config, an eval).
- A rename covers every place at once: also dialog titles, tooltips, `aria-label`s, errors, `agentInfo`, and docs. Add the old name to `.agents/skills/kiln-ui/ui_gate_names.txt`, and run the gate with `--files` on all of `app/web_ui/src` to find what's left.

### Punctuation and grammar

- Subtitles, descriptions, help text, and messages end with a period. Titles, labels, and buttons don't, and neither does a text that is only a name or a value, or the second line of a suggestion on the Assistant's welcome screen.
- Lists of three or more have the serial comma: "images, audio, and video".
- Title Case for titles, headings, field labels, buttons, and menu items. Sentence case for the rest, such as options.
- No em-dashes. Use a period, a colon, or a comma.
- A count has a noun that fits it: "1 run", "3 runs".
- Cut "you can", "allows you to", "simply", and "in order to". What's left is usually the sentence.
