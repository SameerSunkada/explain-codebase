---
name: explain-codebase
description: Explains a software repository in depth for someone new to it, producing linked Markdown documents with architecture diagrams (C4-style Mermaid), the end-to-end flow, each major component traced to real code with file and line references, the concepts a reader needs to learn, features, design decisions and trade-offs, a worked example, a glossary and exercises, all checked against the source, plus an optional narrated 3Blue1Brown-style video. Use whenever someone wants to understand, learn, onboard onto, document or teach a codebase or GitHub repository, for example "explain this repo", "how does this project work", "walk me through the architecture", "I'm new to this codebase", "write onboarding docs", "make a study guide for this project" or "make an explainer video of this codebase", even if they never say "explain". Not for explaining a single function or snippet, or for reviewing code for bugs.
license: MIT
compatibility: Any coding agent that can read files and run shell commands (Claude Code, Codex, GitHub Copilot, Cursor, Gemini CLI, OpenCode and others). The bundled scripts need git and Python 3.11+ (standard library only). The optional narrated video needs Python 3.12 with Manim and an offline voice model, installed only if the user asks for it.
---

# Explain a codebase

Turn a repository into documents that let a newcomer genuinely understand it: what problem it solves, how it is built, how a request or event flows through it, why it was built that way, and what they need to learn to work on it. Every claim points at real code, and every diagram maps to real modules.

The method comes from what is known about how people learn unfamiliar code (the reasoning and sources are in `references/teaching.md`):

- **Big picture first, then down to the code.** Readers understand code by forming a hypothesis about the whole and confirming it against recognisable cues in the code. So give the big picture and one **spine** early: the single function, loop or flow that is the whole system in miniature. Then zoom into each part, and keep showing where it sits in the spine ("you are here").
- **Question before answer.** Introduce every part by the question it answers.
- **Concrete before abstract.** An intuition from a small example comes before the formal idea, and the idea comes before the code.
- **Concepts and code side by side.** Tie every concept to the file and line that implements it, and say what every code excerpt shows.
- **Honest.** Real numbers carry their source; invented numbers are labelled illustrative; rationale nobody recorded is called unknown.

## What it produces

A folder of three linked Markdown documents (outlines in `references/templates.md`):

| File | Purpose |
|---|---|
| `README.md` | Start here: what to read for what, a map of the folder, an index of sections |
| `DETAILED_EXPLANATION.md` | The full explanation, meant to be read top to bottom |
| `STUDY_GUIDE.md` | The compact companion: section → files and lines, concept → code, reading order |
| `video/` (optional, only if the user says yes) | A narrated, 3Blue1Brown-style video of the same explanation: animated diagrams, the real code highlighted as it's discussed, chapters and subtitles |

These follow the Diátaxis split: the detailed explanation is *explanation* (understanding-oriented), the study guide is *reference* (look-up-oriented). Keep them apart. Mixing a lookup table into the narrative, or a long narrative into the reference, makes both worse.

Choose the depth from the request (default **standard**):

| Depth | When | Produces |
|---|---|---|
| quick | "give me an overview", small repos, time pressure | `README.md` + a short `DETAILED_EXPLANATION.md` (big picture, spine, codemap, one flow, key concepts) |
| standard | most requests | all three documents with every major component, 1–2 traced flows, decisions, worked example, glossary, exercises |
| deep | "in depth", "everything", teaching material, onboarding a team | standard + every significant module, 3+ flows including an error path, a decision log, more exercises |

## Before starting: settle the scope

Infer these from the request and the repository. Ask only what cannot be inferred: at most one question, offering a default.

- **Repository.** A local path, or a URL to clone. Clone with `git clone --filter=blob:none <url>`: it keeps full history (a primary source for decisions) while fetching file contents only on demand.
- **Audience.** Default: a developer new to this codebase who knows the main language but maybe not the domain or the libraries.
- **Depth.** See the table above.
- **Output folder.** Default: `<repo-name>-explained/` beside the repository. If the working directory *is* the repository, use `docs/explained/` inside it. Never modify the project's own files.
- **Focus.** The whole repository, or one subsystem. For a monorepo or a very large repo, explain the top level and offer deep dives rather than spreading thin (see "Large repositories").
- **Video.** Don't assume it. If the user asked for a video, confirm the length and voice when you settle the scope. Otherwise offer it once the documents are done (step 11). It needs large downloads and a long render, so nothing is installed without a clear yes.

## Workflow

Copy this checklist into your task list or notes and tick items off as they're done:

```
- [ ] 1. Pin the snapshot (commit hash and date)
- [ ] 2. Recon: run scripts/repo_map.py
- [ ] 3. Read the project's own words: README, docs, ADRs, manifests, CI
- [ ] 4. Find the spine and the components
- [ ] 5. Trace 1–3 end-to-end flows through real code
- [ ] 6. Mine decisions, invariants, features and real numbers
- [ ] 7. List the concepts a newcomer must learn
- [ ] 8. Outline, then write the three documents
- [ ] 9. Verify with scripts/check_refs.py; fix and rerun until clean
- [ ] 10. Final read-through against the quality checklist; report back
- [ ] 11. Offer the narrated video; make it only if the user says yes
```

Paths like `scripts/repo_map.py` are relative to the folder containing this `SKILL.md`.

### 1. Pin the snapshot

Run `git -C <repo> log -1 --format="%H %cd" --date=short`. Line numbers are only true for one commit, so every document names the commit and its date near the top. If the folder is not a git repository, say so in the documents and use the date instead.

### 2. Recon

Run `python <skill-folder>/scripts/repo_map.py <repo>`. It prints a Markdown inventory: snapshot, languages, top-level layout, manifests and entry points, documentation, tests, largest source files, and git hotspots (the files changed most often, which are usually the core). Use it to decide where to read first. It is a starting map, not content for the output.

### 3. Read the project's own words

Read the README, any ARCHITECTURE or design docs, `docs/`, CONTRIBUTING, ADR folders, the CHANGELOG's headings, the manifests' scripts and entry points, and the CI workflows (CI is the most reliable record of how the project is really built and tested). Note every claim you will want to check against the code. `references/investigation.md` lists where decisions, numbers and invariants usually hide.

### 4. Find the spine and the components

The spine is the smallest piece of code from which the rest of the system can be explained: a pipeline function, a request handler chain, a main loop, a CLI command's run function, a reducer. Start from the entry points and follow calls until you reach the place where the main stages sit side by side. If no single function plays that role, the spine is a sequence diagram of the main flow. `references/investigation.md` has a table of where the spine usually is, by kind of project.

Group the code into components by responsibility, not by folder, and map each to real paths. Four to nine top-level components is a readable number; more is a sign to group further.

### 5. Trace flows

Pick the flows readers care about most: the primary feature, then an error or edge path, then startup if it is non-trivial. Trace each by reading the code, not by guessing from names. Record every hop as `path:line`, what calls what, and the shape of the data at that point. Stop at I/O boundaries (network, disk, database, external services). Traced flows become the sequence diagrams and the worked example.

### 6. Decisions, invariants, features and numbers

- **Decisions:** what was chosen, against what alternative, why, and at what cost. Look in ADRs, comments that explain *why* ("because", "instead of", "workaround", "NOTE"), commit messages (`git log -S <symbol>` finds the commit that introduced something), and tests that pin behaviour. Never invent a rationale. If nothing records why, say so.
- **Invariants:** rules the code keeps everywhere, often visible only as an absence ("the UI layer never imports the database module"). Confirm them with a search before stating them.
- **Features:** what a user can do, each mapped to its entry point, code path and tests.
- **Numbers:** limits, defaults, benchmarks, accuracy figures. Cite where each comes from and check the denominator (how many cases, out of how many).

### 7. Concepts and prerequisites

List what a newcomer must already know or learn: languages and frameworks (from imports and manifests), algorithms and patterns named in the code, and domain terms in identifiers. Sort them into *must know first*, *learn as you go* and *nice to have*. Each gets a one-line plain explanation, where it is used in the code, and something to read.

### 8. Write

Before writing, read `references/templates.md` (the outlines), `references/teaching.md` (how to write each part) and `references/diagrams.md` (which diagrams, with Mermaid patterns). Write `DETAILED_EXPLANATION.md` first, then `STUDY_GUIDE.md`, then the `README.md`.

Conventions that make the documents verifiable:

- Introduce each real code excerpt with a link to its file and the line number, for example: `` [`engine.py`](../repo/src/engine.py), line 121: ``. Copy code verbatim. Trim with a `...` line, and keep excerpts under about 25 lines. A short trailing comment may be added to a line, but never change the code itself.
- Refer to code positions in text as `` `path/to/file.py:120` `` (path from the repository root), or as a link.
- Use relative links when the documents sit beside a checkout the reader will have. Use commit-pinned permalinks (`https://github.com/<owner>/<repo>/blob/<commit>/<path>#L120`) when the documents will be shared on their own.
- Label anything made up for teaching as *illustrative*.

### 9. Verify

Run `python scripts/check_refs.py <output-folder> --repo <repo>`. It checks every relative link and heading anchor, every `path:line` reference and permalink against the repository, and every code excerpt that follows a source link against the real file. Fix every error and rerun until it reports none. Then read each warning: a quote that doesn't match usually means the code was paraphrased or the line numbers drifted. `references/verification.md` explains each finding, and also covers checking Mermaid syntax and spot-checking claims by hand.

### 10. Final review and report

Go through the quality checklist in `references/verification.md`. Then tell the user:

- where the folder is and what each document is for;
- the commit the explanation describes;
- what was verified (the checker's result) and what was not;
- anything surprising found along the way, such as documentation that disagrees with the code, or numbers with weak evidence. Frame these as observations, not a code review.

### 11. Optional: the narrated video

Offer, in one short message, a narrated 3Blue1Brown-style video of the explanation. Say what it is, what it costs (about 1.3 GB of downloads and a long render), and ask for the length (short or full) and the voice (female or male, American or British). Wait for a clear yes. Then read `references/video.md` and follow it. It copies the ready-made kit in `assets/video-kit/` beside the documents, writes the narration and one scene per section, then renders, checks and assembles the video. If the user declines, or the environment can't install packages or run long jobs, stop here. In that case you can offer to write the narration and scenes for the user to render themselves.

## Large repositories

Depth beats breadth. Explain the top level fully, then the two or three subsystems that matter most (rank them by entry points, hotspots and size from `repo_map.py`). List the rest in the codemap with one line each, and offer deep dives as follow-ups. If subagents are available and the repository is large, exploring independent subsystems in parallel works well: ask each for call chains with `path:line` evidence, and verify what they report before writing it down.

## Reference files

Read each one when its step comes up; none is needed up front.

| File | Read when |
|---|---|
| `references/investigation.md` | Steps 3–7: where to look, how to trace, where the spine usually is, where decisions hide |
| `references/teaching.md` | Step 8: the five-beat pattern for each component, worked examples, analogies, voice, and why this works |
| `references/diagrams.md` | Before drawing any diagram: which diagram answers which question, Mermaid templates, pitfalls |
| `references/templates.md` | Step 8: the outlines of the three documents and what each depth includes |
| `references/verification.md` | Steps 9–10: the checker's findings, Mermaid validation, the quality checklist |
| `references/video.md` | Step 11, only after the user says yes: the video's structure, narration writing, scene design, the kit's API, rendering and checks |

## Scripts and assets

Both scripts are standard-library Python 3.11+, are safe to run on any repository (they only read), and print `--help`.

- `scripts/repo_map.py <repo> [--hotspots N] [--max-commits N]` prints the recon inventory.
- `scripts/check_refs.py <docs-folder-or-file> --repo <repo> [--strict]` verifies links, anchors, code references and quotes. It exits with 1 when there are errors (or warnings, with `--strict`).
- `assets/video-kit/` is the video toolkit, used only in step 11. It covers the voice (`tts.py`), rendering (`render.py`), assembly (`build.py`) and checks (`qa.py`), with a working starter in `narration.py` and `scenes.py`.
