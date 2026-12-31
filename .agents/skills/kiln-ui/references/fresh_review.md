# Fresh review: what the reviewer does

You didn't build these screens, and you have no other job. Find what the owner would otherwise have to point out: text that reads like docs, a second style on a page, an action that leads nowhere. You report. You don't change code. Old problems on these screens count too: whoever reads the page sees both.

Read first: `.agents/copy_style.md`, `.agents/frontend_design_guide.md`, `.agents/card_style.md`, `.agents/tables_style.md`, and `.agents/frontend_controls.md`. They have the rules. Below is how to find where a screen breaks them.

**How far to go.** Your files are each screen's route file, the components and dialogs made for it, and the `.ts` files that hold its texts. In a shared control (`lib/ui/`, `lib/components/`, `lib/utils/`), look only at what the change touches and at the texts that show on the screen by default. A large shared form or dialog that didn't change gets its own review, not one for each screen that opens it.

## 1. Run the gate

`bash .agents/skills/kiln-ui/ui_gate.sh --files <your files>` finds the old problems too, and saves you from looking for them. Add its real hits to your findings.

## 2. Look before you read the code

Open each screen as a new user would (the `playwright` skill), and write one line for each question:

- What is this page for, and does its first line say so?
- What do I do first? Is that the one blue button?
- What is said or offered twice? What could go without anyone missing it?
- What looks like I can click it, and I can't? The other way round?
- What draws the eye first, and is it the most important thing?

## 3. See every state

Now list the states from the markup: every `{#if}` that changes what shows. Usually: empty, one item, many items, selecting or editing, loading, error, signed out, and each dialog, menu, and picker that the screen opens. A second task or project gives you the empty states, and a faked API response gives you the states that the data can't.

Take a screenshot of each state in a window 1440px wide. Then take each page at 1280px twice, with the Assistant panel closed and with it open, and its fullest state at 800px.

While a state is open, run `.agents/skills/kiln-ui/wraps.js` on it (its first lines say how), also with each menu and picker open and at each width. It lists the labels, names, and card texts that don't fit on their line. They're easy to miss in a picture.

If you can't reach a state, say so and read its markup instead. Don't skip it quietly.

## 4. Read every text

Read every text that a user can see or a screen reader can say, not only those in the diff: titles, subtitles, buttons, tooltips, placeholders, options, menus, empty and error texts, and `aria-label`s.

Check each one against `copy_style.md`, in its place: with the title above it and the button beside it. Is it about steps, or about what you get? For a subtitle or a card: what does the reader gain, and does the text say that? Would anyone miss it? For each one that fails, write the new text. "Could be clearer" is not a finding.

## 5. Collect the names

For each thing on the screen, write down every name it has: in the sidebar, the page title, the breadcrumb, the buttons, the texts, the dialogs, the `aria-label`s, and on the other screens in this review. More than one is a finding.

## 6. Try every action

- In each state, count the blue buttons, then follow each button, link, and menu item. Findings: nothing to act on yet, an empty page or a page with nothing to compare at the other end (unless this page would need a new request to know that), the same action twice, a page where you have to find the action again, a docs link to a page about something else.
- Make each save, archive, and delete fail once with a faked error. The page has to say so, and keep what the user typed. Fake only addresses with `/api/` in them: a wider pattern also blocks the app's own source files.

## 7. Compare the looks

- Per page, list each part title, section title, card title, card text, outline, group of buttons, and gap between sections with its classes or its measured size. Two styles for the same kind of thing, or for titles of the same level, is a finding.
- Do the same for a thing that also shows on another page or at another width, such as a card, or the highlight of the current page.
- Look for cards or buttons of different sizes side by side.

## Your report

1. **Coverage.** `| Screen | State | Width | Screenshot, or why not |`, one row for each, and the list of your files.
2. **Findings,** best first. Put the ones with the same cause in one row, with all their places. Say if it's new, old, or partly old.
   `| # | Screen and state | File:line | Now | Replace with | Why |`
3. **For the owner.** New names you'd suggest, problems in a consent or legal text, places where the guides contradict each other or the spec, and fixes that need a request to the server.

Report what you saw, not a number of findings. If a screen has none, say so: the coverage shows that you looked.
