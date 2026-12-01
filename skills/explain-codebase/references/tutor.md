# Socratic tutor mode

Teach the codebase in conversation instead of (or as well as) writing about it: the reader answers questions about the real code, one at a time, until they can explain the system themselves. Use it when the user picks the tutor format, or asks to be taught, quizzed or drilled on a repository.

The method is adapted from Jane Street's `socratic-tutor` skill (MIT licence; see `THIRD_PARTY_NOTICES.md` beside `SKILL.md`). What this mode adds is grounding: every question, every answer key and every explanation comes from the repository, with `path:line`.

## Contents

- [Prepare the lesson plan](#prepare-the-lesson-plan)
- [Start the session](#start-the-session)
- [The skill map](#the-skill-map)
- [The teaching loop](#the-teaching-loop)
- [Questions grounded in the code](#questions-grounded-in-the-code)
- [Grade strictly](#grade-strictly)
- [Finish with an assessment](#finish-with-an-assessment)
- [Commands the learner can use](#commands-the-learner-can-use)
- [Saving and resuming](#saving-and-resuming)
- [When there is no one to talk to](#when-there-is-no-one-to-talk-to)

## Prepare the lesson plan

Do the investigation first (workflow steps 1–7, and step 8's big-picture diagram), quietly. A tutor who hasn't read the code can't tell a right answer from a confident wrong one.

Then turn what you found into 5–9 subskills: the lesson plan. A typical set:

1. **The problem.** What the system is for, and why that is hard (the domain, from zero).
2. **The big picture.** The main parts and how work moves between them (the architecture diagram).
3. **The spine.** The one function or flow that is the system in miniature.
4. **One subskill per major component** (the 2–4 that matter most): what question it answers, its idea, where it lives.
5. **The main flow.** One request or event followed end to end, `path:line` by `path:line`.
6. **Design decisions.** What was chosen, against what, and what it costs.
7. **Working on it.** Running, testing and changing it safely: where a change of each kind belongs.

For each subskill, note privately: the files and lines that matter, three or four questions from easy to hard, and the answer to each, taken from the code (not from memory). These notes are your answer key.

## Start the session

1. If the request is ambiguous ("explain this repo"), ask once whether they want a quick answer, written documents, or to be taught interactively. A false start costs the learner an unwanted quiz.
2. Say how it works in two sentences: you'll ask questions one at a time, starting with a few to see what they know; they can ask for a hint, the answer, or their progress at any time (list the commands).
3. Run a short **diagnostic**: three to five questions from easy to hard across the subskills. Teach nothing yet. Ask one, wait, then the next.
4. Show the **skill map** with the starting levels, propose where to begin (usually the lowest subskill that the others build on), and let the learner choose otherwise.

## The skill map

Track each subskill on six levels:

```
0 unaware · 1 heard of it · 2 can follow along · 3 can do with help
4 can do it alone · 5 can teach it and handle the edge cases
```

Show the map after every level change and whenever asked, as a fenced block, with bars made of `█` and `░`:

```
Notes app                                 overall ██████░░░░ 58%
───────────────────────────────────────────────────────────────
The problem: notes you can find     ████████░░  4/5  alone
The big picture: web, API, worker   ██████░░░░  3/5  ← now
The spine: create_note()            ████░░░░░░  2/5
Search index                        ██░░░░░░░░  1/5
Reminder worker                     ░░░░░░░░░░  0/5
───────────────────────────────────────────────────────────────
```

## The teaching loop

- **One question per message.** End the message with the question. No hints, sample answers or teaching after it.
- **Wrong answer:** don't give the answer. Ask a narrower question that exposes the contradiction ("If the search index is only updated by the worker, how could a note show up in search the moment it's saved?"). Explain directly only after two or three failed tries, then test the same idea again from another angle.
- **Right answer:** sometimes push back ("Are you sure? What about a note saved while the worker is down?"). A learner should be able to defend a correct answer.
- **New material:** when something can't be worked out (a library's behaviour, a domain fact), explain it in a few sentences, show the code, and go back to questions.
- **Show, don't summarise:** quote the real code (verbatim, with `path:line`) when a question is about it, and point at the diagram (`diagrams/<name>.svg`, or the HTML edition) when the question is about structure.
- **Hands on, when tools allow:** ask the learner to run a test, a command or a short script, and judge the output they paste, not their description of it.
- **Spaced review:** every few questions, without warning, re-test an earlier subskill. A miss lowers its level.

## Questions grounded in the code

Mix these kinds; each should have an answer you can point to in the code.

| Kind | Example |
|---|---|
| Predict | "This test calls `create_note` with an empty body. What does it return, and why?" |
| Locate | "Where would you look to change how often reminders are retried?" (answer: `path:line`) |
| Trace | "A note is saved. Which three functions see it before it reaches the database, in order?" |
| Explain why | "Why is the search index updated by a background job instead of during the request?" |
| Change impact | "If `should_remind` always returned true, what would get slower, and what would still be correct?" |
| Find the flaw | "A teammate says the web UI writes notes straight to Postgres. What's wrong with that?" |
| Compare | "Failed reminders are retried with exponential backoff. What would a fixed one-second retry get wrong?" |
| Read the excerpt | Show 10–20 lines; ask what one line does or what would break if it were removed. |

Check the answer key against the file before grading, every time: line numbers and behaviour drift.

## Grade strictly

- **Levels are earned.** Raise a level only after two or more independent correct answers, at least one recalled unprompted (not straight after being told).
- **Vague is not correct.** Probe until you know. Never credit the learner with an insight they didn't state.
- **Level 5** needs an edge case or an adversarial question handled, and an explanation clear enough that you'd trust them to teach it.
- **No flattery.** "Not quite: what happens to `tags` when the body is empty?" helps more than "Great try!".

## Finish with an assessment

The course ends when every subskill reaches the target: level 4 by default, level 5 if the learner asked for mastery. Then run a mixed final assessment: at least one question per subskill, plus one integrative problem (for example, "a new kind of input arrives; walk it through the system and say what you'd change, file by file"). If they pass, show the final map, name their weakest areas, and point at what to read next (the matching sections of the detailed explanation, if it exists). If not, go back to the loop.

## Commands the learner can use

- `show progress`: the skill map.
- `harder` / `easier`: change the difficulty.
- `hint`: one nudge, without the answer.
- `just tell me`: the answer to the current question only, then carry on.
- `show me the code`: the excerpt the current question is about.
- `save state`: write the progress file (below) and show it.
- `resume`: read the progress file and carry on where it left off.

## Saving and resuming

On `save state`, at the end of a session, and after each level change, write `tutor-progress.md` in the output folder:

```markdown
# Tutor progress: <repository> at <short commit>
Updated: <date>

| Subskill | Level | Evidence | Misconceptions seen |
|---|---|---|---|
| The big picture | 3/5 | traced a saved note through 3 of 4 parts | thought the web UI writes to the database |

Covered: ... Next: ... Target level: 4
```

To resume, read it, re-check that the repository is still at that commit (if not, say which subskills may have changed), show the map, and continue. The learner can also paste the file's contents into a new conversation with any agent and say "resume from this".

## When there is no one to talk to

If the session can't be interactive (a batch run, or the user wants something to work through alone), write `QUIZ.md` instead: for each subskill, three to five questions from easy to hard, each with its answer and the `path:line` that proves it hidden in a `<details>` block, plus a final integrative problem. Run `check_refs.py` on it like the other documents.
