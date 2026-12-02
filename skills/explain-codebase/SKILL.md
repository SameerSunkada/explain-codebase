---
name: explain-codebase
description: Explains a software repository in depth for someone new to it, in the formats the reader picks - detailed linked Markdown documents, an interactive HTML page, a Socratic tutoring session that teaches the codebase one question at a time, and a short or long narrated 3Blue1Brown-style video. Diagrams look like draw.io or Excalidraw pages, drawn from specs checked against the real imports and calls. Each component is traced to real code with file and line references, plus the concepts to learn, design decisions, a worked example and exercises. Use whenever someone wants to understand, learn, onboard onto, document or teach a codebase or GitHub repository, for example "explain this repo", "how does this project work", "walk me through the architecture", "teach me this codebase", "quiz me on this repo", "write onboarding docs" or "make an explainer video of this codebase", even if they never say "explain". Not for explaining a single function or snippet, or for reviewing code for bugs.
license: MIT
compatibility: Any coding agent that can read files and run shell commands (Claude Code, Codex, GitHub Copilot, Cursor, Gemini CLI, OpenCode and others). The bundled scripts need git and Python 3.11+ (standard library only). The optional narrated video needs Python 3.12 with Manim and an offline voice model, installed only if the user asks for it.
---

# Explain a codebase

Help a newcomer genuinely understand a repository: what problem it solves, how it is built, how a request or event flows through it, why it was built that way, and what they need to learn to work on it. Every claim points at real code, and every diagram maps to real modules.

The method comes from what is known about how people learn unfamiliar code (the reasoning and sources are in `references/teaching.md`):

- **Big picture first, then down to the code.** Readers understand code by forming a hypothesis about the whole and confirming it against cues in the code. So give the big picture and one **spine** early: the single function, loop or flow that is the whole system in miniature. Then zoom into each part, and keep showing where it sits in the spine ("you are here").
- **Question before answer.** Introduce every part by the question it answers.
- **Concrete before abstract.** An intuition from a small example comes before the formal idea, and the idea comes before the code.
- **Concepts and code side by side.** Tie every concept to the file and line that implements it, and say what every code excerpt shows.
- **Honest.** Real numbers carry their source; invented numbers are labelled illustrative; rationale nobody recorded is called unknown.

## Formats: let the reader choose

| Format | What the reader gets | Built from |
|---|---|---|
| **Detailed docs** (Markdown) | `README.md`, `DETAILED_EXPLANATION.md` (the full explanation, read top to bottom) and `STUDY_GUIDE.md` (section → files and lines, concept → code, reading order), with drawn diagrams in `diagrams/`. Outlines in `references/templates.md` | the investigation |
| **HTML page** | `index.html`: every document in one page that opens from disk, with search, code references that open the real lines, diagrams whose boxes light up their connections and open their code, an architecture map drawn from the imports, glossary tooltips and reading progress | the docs, by `scripts/build_site.py` (no extra writing) |
| **Socratic tutor** | an interactive session in chat: a diagnostic, a skill map of the codebase (levels 0–5), one question at a time about the real code, strict grading, spaced review and a final assessment. Progress is saved to `tutor-progress.md`. See `references/tutor.md` | the investigation; the docs, if any, as follow-up reading |
| **Video**, short (8–12 min) or long (25–45 min) | a narrated, 3Blue1Brown-style video: animated diagrams, the real code highlighted as it's discussed, chapters and subtitles. See `references/video.md` | the docs |

The docs follow the Diátaxis split: the detailed explanation is *explanation* (understanding-oriented), the study guide is *reference* (look-up-oriented). Keep them apart.

Choose the depth from the request (default **standard**):

| Depth | When | Produces |
|---|---|---|
| quick | "give me an overview", small repos, time pressure | `README.md` + a short `DETAILED_EXPLANATION.md` (big picture, spine, codemap, one flow, key concepts) |
| standard | most requests | all three documents with every major component, 1–2 traced flows, decisions, worked example, glossary, exercises |
| deep | "in depth", "everything", teaching material, onboarding a team | standard + every significant module, 3+ flows including an error path, a decision log, more exercises |

## Before starting: settle the scope

Infer these from the request and the repository. Ask only what cannot be inferred, in one message, offering defaults.

- **Formats.** If the request doesn't say, ask once which they want (any combination): detailed docs, the HTML page, a tutoring session, a short or long video. Default: **docs + HTML page**. The HTML page and the video are built from the docs, so choosing either includes the docs (at least at quick depth). A tutoring session can run on its own. "Teach me", "quiz me" or "help me learn this repo" means the tutor; "make a video" means the video (confirm the length and voice).
- **Repository.** A local path, or a URL to clone. Clone with `git clone --filter=blob:none <url>`: it keeps full history (a primary source for decisions) while fetching file contents only on demand.
- **Audience.** Default: a developer new to this codebase who knows the main language but maybe not the domain or the libraries.
- **Depth.** See the table above.
- **Output folder.** Default: `<repo-name>-explained/` beside the repository. If the working directory *is* the repository, use `docs/explained/` inside it. Never modify the project's own files.
- **Focus.** The whole repository, or one subsystem. For a monorepo or a very large repo, explain the top level and offer deep dives rather than spreading thin (see "Large repositories").
- **Video.** It needs about 1.3 GB of downloads and a long render, so nothing is installed without a clear yes.

## Workflow

Copy this checklist into your task list or notes, drop the steps for formats not chosen, and tick items off as they're done:

```
- [ ] 1. Pin the snapshot (commit hash and date)
- [ ] 2. Recon: scripts/repo_map.py, code_graph.py summary, call_graph.py --list
- [ ] 3. Read the project's own words: README, docs, ADRs, manifests, CI
- [ ] 4. Find the spine and the components
- [ ] 5. Trace 1–3 end-to-end flows through real code (call_graph.py)
- [ ] 6. Mine decisions, invariants, features and real numbers
- [ ] 7. List the concepts a newcomer must learn
- [ ] 8. Draw the key diagrams with scripts/diagram.py
- [ ] 9. Docs: outline, then write the three documents
- [ ] 10. Verify: check_refs.py, diagram.py check, code_graph.py verify; fix until clean
- [ ] 11. HTML page: build with scripts/build_site.py and look at it
- [ ] 12. Report back (and offer what wasn't chosen, once)
- [ ] 13. Tutor: run the session (references/tutor.md)
- [ ] 14. Video: only with a clear yes (references/video.md)
```

Paths like `scripts/repo_map.py` are relative to the folder containing this `SKILL.md`.

### 1. Pin the snapshot

Run `git -C <repo> log -1 --format="%H %cd" --date=short`. Line numbers are only true for one commit, so every document names the commit and its date near the top. If the folder is not a git repository, say so and use the date instead.

### 2. Recon

Run `python <skill-folder>/scripts/repo_map.py <repo>`. It prints a Markdown inventory: snapshot, languages, top-level layout, manifests and entry points, documentation, tests, largest source files, and git hotspots (the files changed most often, which are usually the core). It is a starting map, not content for the output.

Then run `python <skill-folder>/scripts/code_graph.py summary <repo>`. It reads import statements (Python, JavaScript/TypeScript, Go, Java/Kotlin; it never runs code) and shows which modules depend on which, the core (most depended on), the orchestrators (depend on the most), entry points, and import cycles. Tests are left out by default; add `--exclude <folder>` for legacy or vendored code. For Python, `python <skill-folder>/scripts/call_graph.py <repo> --list` adds the functions that make the most calls: candidates for the spine.

### 3. Read the project's own words

Read the README, any ARCHITECTURE or design docs, `docs/`, CONTRIBUTING, ADR folders, the CHANGELOG's headings, the manifests' scripts and entry points, and the CI workflows (CI is the most reliable record of how the project is really built and tested). Note every claim you will want to check against the code. `references/investigation.md` lists where decisions, numbers and invariants usually hide.

### 4. Find the spine and the components

The spine is the smallest piece of code from which the rest of the system can be explained: a pipeline function, a request handler chain, a main loop, a CLI command's run function, a reducer. Start from the entry points and follow calls until you reach the place where the main stages sit side by side. If no single function plays that role, the spine is the main flow. `references/investigation.md` has a table of where the spine usually is, by kind of project.

Group the code into components by responsibility, not by folder, and map each to real paths. Four to nine top-level components is a readable number; more is a sign to group further. The code graph's core and orchestrators are good candidates. Its cycles and one-way dependencies are where layering rules (invariants) live or break.

### 5. Trace flows

Pick the flows readers care about most: the primary feature, then an error or edge path, then startup if it is non-trivial. Trace each by reading the code, not by guessing from names. Record every hop as `path:line`, what calls what, and the shape of the data at that point. Stop at I/O boundaries (network, disk, database, external services). For Python, `call_graph.py --from <path:function>` lists the calls in order and drafts the flow diagram; read the code it points at. Traced flows become the flow diagrams and the worked example.

### 6. Decisions, invariants, features and numbers

- **Decisions:** what was chosen, against what alternative, why, and at what cost. Look in ADRs, comments that explain *why* ("because", "instead of", "workaround", "NOTE"), commit messages (`git log -S <symbol>` finds the commit that introduced something), and tests that pin behaviour. Never invent a rationale. If nothing records why, say so.
- **Invariants:** rules the code keeps everywhere, often visible only as an absence ("the UI layer never imports the database module"). Confirm them with a search before stating them.
- **Features:** what a user can do, each mapped to its entry point, code path and tests.
- **Numbers:** limits, defaults, benchmarks, accuracy figures. Cite where each comes from and check the denominator (how many cases, out of how many).

### 7. Concepts and prerequisites

List what a newcomer must already know or learn: languages and frameworks (from imports and manifests), algorithms and patterns named in the code, and domain terms in identifiers. Sort them into *must know first*, *learn as you go* and *nice to have*. Each gets a one-line plain explanation, where it is used in the code, and something to read.

### 8. Draw the key diagrams

Read `references/diagrams.md` first. Diagrams are drawn by `scripts/diagram.py` from a small JSON spec (lanes, boxes, arrows), so they look like a careful draw.io page (or an Excalidraw sketch) instead of an automatic tangle, and every box stays mapped to its code:

- `python scripts/diagram.py init <repo> -o <out>/diagrams/architecture.diagram.json` drafts the architecture from the real imports. Curate it into the story: lanes are the stages, boxes get the words the text uses and a line saying what they do, arrows say what moves, the main path is numbered.
- `python scripts/call_graph.py <repo> --from <path:function> --style spec > <out>/diagrams/<flow>.diagram.json` drafts a flow with every call numbered in order (Python). Curate it the same way.
- `python scripts/diagram.py render <out>/diagrams/*.diagram.json` writes an SVG for each (embed it as `![...](diagrams/<name>.svg)`), plus `.excalidraw` and `.drawio` files the reader can open and edit.

At least: the big picture (always), and one diagram per traced flow. Mermaid stays the tool for sequence diagrams, data models and state machines.

### 9. Write the documents

Read `references/templates.md` (the outlines) and `references/teaching.md` (how to write each part). Write `DETAILED_EXPLANATION.md` first, then `STUDY_GUIDE.md`, then the `README.md`.

Conventions that make the documents verifiable:

- Introduce each real code excerpt with a link to its file and the line number, for example: `` [`engine.py`](../repo/src/engine.py), line 121: ``. Copy code verbatim. Trim with a `...` line, and keep excerpts under about 25 lines. A short trailing comment may be added to a line, but never change the code itself.
- Refer to code positions in text as `` `path/to/file.py:120` `` (path from the repository root), or as a link.
- Use relative links when the documents sit beside a checkout the reader will have. Use commit-pinned permalinks (`https://github.com/<owner>/<repo>/blob/<commit>/<path>#L120`) when the documents will be shared on their own.
- Label anything made up for teaching as *illustrative*.

### 10. Verify

Run `python scripts/check_refs.py <output-folder> --repo <repo>`. It checks every relative link, image and heading anchor, every `path:line` reference and permalink against the repository, and every code excerpt that follows a source link against the real file. Run `python scripts/diagram.py check <output-folder>/diagrams --repo <repo>`: every box's path (and line) exists, and every arrow between code matches an import unless it is marked as a runtime link or names who hands the data over. If the documents contain Mermaid flowcharts, run `python scripts/code_graph.py verify <output-folder> --repo <repo>` too.

Fix every error and rerun until all report none. Then read each warning: a quote that doesn't match usually means the code was paraphrased or the line numbers drifted, and an arrow with no matching import is either wrong or a link the spec should explain. `references/verification.md` explains each finding, and also covers spot-checking claims by hand.

### 11. Build the HTML page

Run `python scripts/build_site.py <output-folder> --repo <repo>`. It writes `<output-folder>/index.html`: one page that opens straight from disk, with every document, a section sidebar, search, code references that open the cited lines (embedded, with a commit-pinned "view online" link), the drawn diagrams inline (point at a box to light up its connections, click it to open its code, download the Excalidraw or draw.io file), an architecture map page drawn from the imports (`--no-map` leaves it out), glossary tooltips, reading progress, light and dark themes, and the video with chapters if one exists. It needs no packages. Open it once and look; link it from `README.md`.

### 12. Report back

Go through the quality checklist in `references/verification.md`. Then tell the user:

- where the folder is, what each file is for, and the easiest way in (usually `index.html`);
- the commit the explanation describes;
- what was verified (each checker's result) and what was not;
- anything surprising found along the way, such as documentation that disagrees with the code, or numbers with weak evidence. Frame these as observations, not a code review.

Offer, in one line each, the formats that weren't chosen: the tutoring session, and the video (with its download size).

### 13. Tutoring session

Read `references/tutor.md` and follow it: the investigation becomes a lesson plan of 5–9 subskills, then a diagnostic, the skill map, and questions about the real code one at a time until each subskill reaches the target level. Every answer key comes from the code, re-checked before grading. Save progress to `<output-folder>/tutor-progress.md` so the learner can resume later, with any agent. If the session can't be interactive, write `QUIZ.md` instead.

### 14. Narrated video

Only after a clear yes to the size and the length (short: 8–12 minutes, the big picture, the spine and the main flow; long: 25–45 minutes, every section). Ask for the voice (female or male, American or British). Then read `references/video.md` and follow it: it copies the kit in `assets/video-kit/` beside the documents, writes the narration and one scene per section, then renders, checks and assembles the video. If the environment can't install packages or run long jobs, offer to write the narration and scenes for the user to render themselves.

## Large repositories

Depth beats breadth. Explain the top level fully, then the two or three subsystems that matter most (rank them by entry points, hotspots and size from `repo_map.py`). List the rest in the codemap with one line each, and offer deep dives as follow-ups. If subagents are available and the repository is large, exploring independent subsystems in parallel works well: ask each for call chains with `path:line` evidence, and verify what they report before writing it down.

## Reference files

Read each one when its step comes up; none is needed up front.

| File | Read when |
|---|---|
| `references/investigation.md` | Steps 3–7: where to look, how to trace, where the spine usually is, where decisions hide |
| `references/diagrams.md` | Step 8, before drawing anything: which diagram for which question, the spec, making diagrams easy to read, flows from the call graph, Mermaid, checks |
| `references/teaching.md` | Step 9: the five-beat pattern for each component, worked examples, analogies, voice, and why this works |
| `references/templates.md` | Step 9: the outlines of the three documents and what each depth includes |
| `references/verification.md` | Steps 10–12: the checkers' findings, the HTML page, the quality checklist |
| `references/tutor.md` | Step 13: the Socratic tutoring session |
| `references/video.md` | Step 14, only after the user says yes: the video's structure, narration, scenes, the kit's API, rendering and checks |

## Scripts and assets

The scripts are standard-library Python 3.11+, are safe to run on any repository (they only read it), and print `--help`.

- `scripts/repo_map.py <repo>` prints the recon inventory.
- `scripts/code_graph.py summary|mermaid <repo> [--depth N] [--focus PATH] [--exclude PREFIX ...]` maps module dependencies from imports; `code_graph.py verify <docs> --repo <repo>` checks Mermaid flowcharts against the code.
- `scripts/call_graph.py <repo> --list [TEXT]` and `--from FUNCTION [--callers] [--depth N] [--style tree|sequence|spec]` trace Python calls statically.
- `scripts/diagram.py init|render|check` drafts diagram specs from the imports, draws them (SVG, Excalidraw, draw.io; `clean` or `sketch` style) and checks them against the code.
- `scripts/check_refs.py <docs> --repo <repo> [--strict]` verifies links, anchors, code references and quotes. The checkers exit with 1 when there are errors (or warnings, with `--strict`).
- `scripts/build_site.py <docs> --repo <repo> [-o FILE] [--no-map]` builds the HTML page (`mdlite.py` is its Markdown renderer; the template, styles and behaviour are in `assets/site/`).
- `assets/video-kit/` is the video toolkit, used only in step 14.
- `THIRD_PARTY_NOTICES.md` credits the tutoring method's source.
