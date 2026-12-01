# Templates for the three documents

Outlines for `README.md`, `DETAILED_EXPLANATION.md` and `STUDY_GUIDE.md`, and what each depth includes. Adapt the section names to the project; keep the order, because each section builds on the ones before it.

## Contents

- [Output folder](#output-folder)
- [What each depth includes](#what-each-depth-includes)
- [README.md](#readmemd)
- [DETAILED_EXPLANATION.md](#detailed_explanationmd)
- [STUDY_GUIDE.md](#study_guidemd)
- [Reference conventions](#reference-conventions)

## Output folder

```
<repo-name>-explained/
├── README.md                  start here
├── DETAILED_EXPLANATION.md    the full explanation
├── STUDY_GUIDE.md             code map, concept map, reading order
├── diagrams/                  <name>.diagram.json specs and what diagram.py draws from them:
│                              <name>.svg (embedded in the docs), .excalidraw, .drawio
├── index.html                 the HTML edition, built from the three by scripts/build_site.py
├── tutor-progress.md          only after a tutoring session: the skill map, to resume from
└── video/                     optional: the narrated video and its source (see video.md)
```

If the user also wants the repository alongside (for offline reading), it can sit inside as `<repo-name>/`, and links then start with `<repo-name>/`.

## What each depth includes

| Section of the detailed explanation | quick | standard | deep |
|---|---|---|---|
| 0. The whole thing in two minutes | ✓ | ✓ | ✓ |
| 1. The problem it solves | short | ✓ | ✓ |
| 2. The big picture (context + containers diagrams, spine) | ✓ | ✓ | ✓ |
| 3. Core data structures | | ✓ | ✓ |
| 4…N. One section per component (five beats each) | top 3, short | all major | all significant |
| End-to-end flows (sequence diagrams) | 1 | 1–2 | 3+, incl. an error path |
| Cross-cutting concerns | | ✓ | ✓ |
| Design decisions | top 3 | ✓ | full decision log |
| Features map | | ✓ | ✓ |
| Running it | ✓ | ✓ | ✓ |
| How good is it, limits, known issues | | ✓ | ✓ |
| Worked example end to end | | ✓ | ✓ |
| Key concepts to learn | ✓ | ✓ | ✓ |
| Glossary | | ✓ | ✓ |
| Explore it yourself (reading order, exercises) | reading order only | ✓ | ✓, more exercises |
| `STUDY_GUIDE.md` | | ✓ | ✓ |

## README.md

```markdown
# <Project>, explained

One paragraph: what the project is, who this explanation is for, and what's in this folder.

Snapshot: `<owner>/<repo>` at commit `<short-hash>` (<date>). Line numbers match that commit.

## Where to start

| If you want to… | Open |
|---|---|
| Read it all in a browser: search, clickable code, diagrams you can explore | index.html |
| Understand the project properly | DETAILED_EXPLANATION.md |
| Find where something lives in the code | STUDY_GUIDE.md |
| Watch it (only if a video was made) | video/<name>.mp4, with CHAPTERS.md mapping timestamps to sections |
| Read the code | <link to the repository or local checkout> |

## What's in this folder
<a short tree>

## Sections
<the detailed explanation's table of contents, with links>
```

## DETAILED_EXPLANATION.md

Every heading below is a template. Write each component section with the five beats from `teaching.md`: question, intuition, idea, code, handoff.

```markdown
# <Project>: the detailed explanation

Who this is for, what it assumes, how it is organised (the five beats), and the snapshot
(commit and date). Say that code paths are relative to the repository root.

## Contents
<table: § | section | (optional) matching chapter of any video or talk>

## 0. The whole thing in two minutes
- What it is, in two sentences.
- The big-picture diagram (drawn with diagram.py: lanes are the stages, the main path numbered):
  `![<the question it answers>](diagrams/architecture.svg)`.
- The spine: "If you remember one function, make it this one", with a link.
- The one key idea that explains the design.

## 1. The problem it solves
The domain, from zero: what the user is trying to do, why it is hard, and the requirements
that follow from that. End with a table mapping each requirement to the part of the system
that meets it. This is where the reader's mental model starts.

## 2. The big picture
- A team or factory analogy, only if it maps one-to-one onto components.
- Component table: component | responsibility | main files | runs when | hands on.
- System context and container diagrams (drawn with diagram.py; see diagrams.md).
- The spine, quoted in full (trimmed), with a table: line/stage → what happens → section.
- How components communicate (calls, queues, events, shared state) and why.

## 3. Core data structures
The one or two structures everything passes around: real definition, a filled-in example,
and who reads and writes each field.

## 4…N. <Component>: <the question it answers>
**Where it sits:** stage X of the spine, when it runs. **Files:** links.
### N.1 The intuition
### N.2 The idea
### N.3 The code (excerpt + what to notice; repeat for 1–3 key excerpts)
### N.4 What it hands on

## Flows: what happens when …
For each traced flow: a flow diagram with numbered steps (call_graph.py --style spec, curated,
drawn with diagram.py) or a sequence diagram when the back-and-forth matters, then a walkthrough
table using the same numbers (step | `path:line` | what happens | data). Include an error path at
standard depth or above.

## Cross-cutting concerns
Configuration, errors and retries, logging and observability, security and secrets,
concurrency, persistence, performance, testing strategy. Only those that matter here.

## Design decisions
For each: context → decision → consequences → evidence (link). Include invariants
("X never imports Y") with the search that confirms them.

## Features
Table: feature | how a user triggers it | entry point | code path | tests.

## Running it
Install, configure, run, test: exact commands from CI or the manifests, and what each needs
(keys, services, disk). Keep it short; link the project's own install guide.

## How good is it? Limits and known issues
Evaluations, benchmarks, test coverage, known failures, each with its source and denominator.

## <A concrete scenario>, followed through the whole system
One real input through every stage: a table of step → what happens → values → section.
This is the payoff; every earlier section should make one row of it obvious.

## Key concepts
Grouped by field (e.g. language/framework, algorithms, architecture, domain). For each:
plain explanation (2–4 sentences), where it is used (link), what to read.
Mark prerequisites as must know first / learn as you go / nice to have.

## Glossary
Table of project and domain terms, each defined in one line (`| Term | Meaning |`). Keep the
heading's name: the HTML edition turns this table into hover definitions throughout the page.

## Explore it yourself
- Reading order through the code (numbered, with links).
- Exercises (5–10): small, concrete, runnable, each teaching one idea
  ("change X, predict Y, run Z").
- Where the project's own documentation lives.
```

## STUDY_GUIDE.md

A reference, not a narrative: short entries, tables, and links. Readers come back to it.

```markdown
# <Project>: study guide

How to use it (watch or read a section, then open the code listed here). Snapshot commit.
Link to DETAILED_EXPLANATION.md for the full story.

## 0. The one function to remember
<path:line, plus a table of its stages with line numbers>
Suggested reading order: <numbered file list>

## 1…N. <Section title> (matches the detailed explanation's numbering)
- Question: …
- Idea: … (one line)
- Code: `path:line` – what is there (3–6 bullets)
- Try it: one small exercise

## Codemap
Table: folder or module | responsibility | key files | depends on

## Key concepts and where to learn them
Table: concept | in plain words | where in the repo | read more

## Invariants and how to check them
Table: invariant | the search that confirms it
```

## Reference conventions

- **Snapshot:** state the commit hash (short is fine) and date in all three documents.
- **Code positions in prose:** `` `src/engine.py:121` ``, with the path from the repository root. Ranges: `` `src/engine.py:121-178` ``.
- **Links to code:** relative to the document (e.g. `../repo/src/engine.py`) when the reader will have the checkout beside the documents. Use commit-pinned permalinks (`https://github.com/<owner>/<repo>/blob/<commit>/src/engine.py#L121`) when the documents will be shared on their own.
- **Excerpt headers:** on the line just before a code block: `` [`engine.py`](<link>), line 121: `` so the checker can match the quote to the file.
- **Headings:** keep numbered headings stable; other documents link to them by anchor.
