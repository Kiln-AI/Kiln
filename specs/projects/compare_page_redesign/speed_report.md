---
status: draft
---

# Speed Report: Why This Build Took So Long

Phases 1 to 8 took 16.8 hours of unattended work. A third of that was building each phase the first time. The rest was reviews, fix rounds and checks.

The reviews were worth having. They caught bugs that would have shipped, mostly in the first pass, in 3 to 16 minutes per phase. The time went into what came after: repeat rounds for small findings, a full test run at nearly every step, and extra checks the manager added. About 5 of the 16.8 hours look avoidable without losing an important finding.

"The manager" is the agent that runs the `/spec implement` loop. It wrote this report, so some of these are its own mistakes.

## Where the time went

Minutes of elapsed time. Commits and gaps between steps are only in the totals.

| Phase | First build | Fix rounds | Waiting for reviews | Quick fixes | Total |
|---|---|---|---|---|---|
| 1. Statistics | 22 | 11 | 6 | 10 | 53 |
| 2. Comparison endpoint | 20 | 0 | 4 | 13 | 40 |
| 3. Drill-down endpoints | 28 | 11 | 11 | 12 | 63 |
| 4. Header and table | 56 | 23 | 21 | 0 | 104 |
| 5. Charts | 42 | 94 | 32 | 2 | 172 |
| 6. Changed cases | 70 | 97 | 40 | 4 | 217 |
| 7. Faster eval scores | 30 | 0 | 16 | 10 | 59 |
| 8. Compare Metrics chart | 59 | 101 | 136 | 0 | 300 |
| **Total** | **327** | **337** | **266** | **51** | **1,008** |
| **Share** | 32% | 33% | 26% | 5% | |

The UI feedback task took another 5.4 hours, about one of them waiting for the owner. It isn't in the table.

Two more numbers, added up over all agents, including those that ran side by side:

- **Agents spent 22% of their time thinking or writing.** The rest was tools running: tests, browsers and scripts.
- **The full check suite ran 37 times, at 8 to 11 minutes each.** That's about 6 hours.

## What worked

**First reviews found the important problems, quickly.** The first code review of each phase took 77 minutes in total across all eight phases.

| Phase | Found by | What it caught |
|---|---|---|
| 1 | Code review, 3 min | The five-star test got stricter above 25 changed cases. With 40 changed cases and a real 70/30 split, the chance of a High result fell from 70% to 58%. |
| 3 | Code review, 6 min | Skipped cases looked the same as cases never run. The page would have offered a run that did nothing and left the user stuck. |
| 4 | Code review, 15 min | An eval run lost its progress and errors when its row moved. |
| 4 | Second review, 6 min | Pressing Enter after closing the progress dialog could start a second paid run. This bug was probably older than the project. |
| 5 | Screenshot review, 12 min | Both charts broke when the Assistant panel was open. |
| 6 | Code review, 10 min | **The one critical bug.** A paid run stayed on "Running… 0 of 24" when the page's project wasn't the app's current one. |
| 7 | Code review, 16 min | On Python 3.11, loading one task's cases made other threads wait. |
| 8 | Browser tester | Front names sat beside the wrong points. Retry on the table went from 4–13 seconds to 56. |

**Other things that worked**

- **Reviewers who hadn't written the code, and who proved their findings.** They reproduced bugs with the real stores and runners, so little time went on false alarms.
- **Small backend phases.** Phases 1, 2, 3 and 7 took about an hour or less each.
- **Handoffs.** Commits and gaps between steps came to 27 minutes in total.
- **A narrow last review.** Phase 8's third review looked only at the fixes and only for bugs a user would hit. It took 5 minutes, where the first two took 11 and 14.

## What didn't work

### 1. Small findings cost as much as big ones

The code reviews returned about 120 findings: 1 critical, about 27 moderate and about 90 mild. A fix round costs nearly the same whatever is in it. The average was 37 minutes, against 41 for a first build, and then it needs another review.

| Change | Cost |
|---|---|
| Phase 5, round 3: the radar's tooltip covered the pointer, mostly with over 20 axes and the Assistant panel open | 42 min |
| Phase 6, round 3: column widths, dialog height, a title on two lines, and unrealistic numbers in the demo data. The code review had come back with one mild item. | 50 min |
| Phase 2, quick fixes: two field descriptions and a variable name, among a few others | 13 min |
| Phase 1, quick fixes: docstrings, spec wording and one test | 10 min |

### 2. Fix rounds grew, and caused the next round

The manager added mild findings to rounds that were already open, because the round seemed paid for. Each addition was new code that could break.

Phase 8 shows it best. Its first code review had one moderate finding, already marked as a quick fix. The browser tester added real problems, and the manager then sent 12 items back at once. That round took 76 minutes. Two of the three main problems in the next round came from it:

- **Scrolling after Retry.** A mild finding about keyboard focus became code that held the page in place. That code made the page jump by up to 826 pixels.
- **Front names.** The approved design said front names always show. The manager changed that to "leave out what doesn't fit", which dropped too many and had to be redone.

### 3. The manager added checks nobody asked for

- **A separate browser tester** ran on top of the code review and the builder's own browser checks. In Phase 8 it found real bugs, but waiting for it added 106 minutes. Its second pass took 84 minutes.
- **Screenshots and measurements.** Phase 8's builder made 44 screenshots and measured name placement over many sizes, for a chart where the owner had said to take whichever option was easier.
- **Longer briefs.** The builder's brief grew from about 210 words in Phase 1 to 850 in Phase 6 and 630 in Phase 8. Every extra line became work, and then something to review.
- **Overlapping rules.** The repo's UI skill asks for its own gate and a screenshot review by a fresh agent, on top of the spec skill's review.

### 4. Every step ran everything

The skill's prompts ask for the project's full checks after a build, a fix round and a quick-fix pass. Here that means more than 15,000 Python tests and 5,000 web tests, even after a change to one docstring.

### 5. Nothing made time visible

The skill warns that rounds are expensive, but only in the manager's instructions, and nothing measures it. Every agent's report came with its duration, and the manager didn't use it until the owner asked. Reviewers are told to act as the code's long-term owner, so they always find something. No one in the loop is asked "is this good enough?"

## What to change

**In the spec skill**

1. **Run the full suite once per phase, just before the commit.** Use targeted tests in builds, fix rounds and quick fixes.
2. **Raise the bar for another round.** Only a critical bug, a regression, or a moderate bug a user would hit. The rest gets one quick-fix pass or is dropped.
3. **Send only the blocking items to a fix round,** and allow no new behavior in it.
4. **Limit re-reviews to the fix.**
5. **Show time in the progress block.** When fixing has taken longer than the first build, commit and list what's left.
6. **Let the committing agent apply test-only and wording fixes,** in place of a separate agent.

**In how the manager works**

7. **Keep the brief to the template plus what the spec doesn't say.**
8. **Test in the browser once, after the last phase,** not after each round.
9. **Don't change an approved design to make a fix easier.** Ask, or leave it as built and report it.

### What it could save

| Change | Saves about |
|---|---|
| One full suite per phase, about 13 fewer runs | 2 h |
| No separate rounds for the two layout fixes in Phases 5 and 6 | 1.5 h |
| No waiting for the browser tester in Phase 8 | 1.75 h |
| **Total, without counting the overlap twice** | **5 h** |

### What it could cost

- **Problems between phases surface later.** With fewer full runs, a break elsewhere in the repo shows up at the end of a phase.
- **More small flaws reach the owner's UI review.** That's a fair trade when the owner looks at the UI anyway.
- **The browser tester's finds in Phase 8 were real.** Moving it to the end keeps them, but fixing them then means changing committed work.

## How far to trust this

- It's one project, on one 4-core cloud machine. The causes in sections 1, 4 and 5 are built into the skill, so they should show up elsewhere, but that hasn't been measured.
- Phase times come from the session's log, rounded to the minute. The agent totals and the counts of findings are rougher.
- The savings are estimates. Nobody has run the same project with the changes.
