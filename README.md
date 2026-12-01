# explain-codebase

An [Agent Skill](https://agentskills.io/) that turns any code repository into an in-depth explanation a newcomer can actually learn from: the big picture, the end-to-end flow, every major component traced to real code with file and line references, the concepts you need to learn, features, design decisions and their trade-offs, a worked example, a glossary and exercises. Diagrams look like a careful **draw.io page or Excalidraw sketch** (with the editable files), drawn from the real imports and calls. Checkers verify every link, code reference, quoted excerpt, diagram box and arrow against the source.

You choose how to learn it, in any combination: **detailed Markdown docs**, **one interactive web page** (search, clickable code, diagrams you can explore), a **Socratic tutor** that teaches you the codebase one question at a time, and a **narrated 3Blue1Brown-style video**, short or long.

It works with **any AI coding agent**: it's a plain folder in the open `SKILL.md` format, read natively by Claude Code, OpenAI Codex, GitHub Copilot, Cursor, Gemini CLI, OpenCode and many more. Agents without skill support can use it through a one-line prompt.

Ask your agent *"explain this repo"* and you get:

```
my-project-explained/
├── README.md                  start here: what to read for what
├── DETAILED_EXPLANATION.md    the full explanation, read top to bottom
├── STUDY_GUIDE.md             the code map: section → files and lines, concept → code
├── diagrams/                  the drawn diagrams: SVG, plus .excalidraw and .drawio to edit
├── index.html                 the interactive edition of all three: open it in a browser
├── tutor-progress.md          if you chose the tutor: your skill map, to pick up where you left off
└── video/                     only if you say yes: the narrated video, chapters, subtitles
```

## Contents

- [Install](#install)
- [Use it](#use-it)
- [Choose how you learn](#choose-how-you-learn)
- [What makes the explanations good](#what-makes-the-explanations-good)
- [The interactive HTML edition](#the-interactive-html-edition)
- [Diagrams like draw.io, drawn from the code](#diagrams-like-drawio-drawn-from-the-code)
- [The Socratic tutor](#the-socratic-tutor)
- [The narrated video](#the-narrated-video)
- [What it does, step by step](#what-it-does-step-by-step)
- [The bundled scripts](#the-bundled-scripts)
- [Tips](#tips)
- [Repository layout](#repository-layout)
- [Development](#development)
- [Research behind it](#research-behind-it)
- [License](#license)

## Install

Pick whichever suits you. Each puts the folder `skills/explain-codebase` where your agent looks for skills.

### One command, any agent (needs Node.js)

```bash
npx skills add SameerSunkada/explain-codebase
```

The [`skills` CLI](https://github.com/vercel-labs/skills) asks which agents to install for. Add `-g` to install for all your projects rather than the current one, or `-a <agent>` to choose agents up front (for example `-a codex -a cursor`).

### No Node? The Python installer

```bash
git clone https://github.com/SameerSunkada/explain-codebase.git
cd explain-codebase
python install.py
```

It finds the agents on your machine and copies the skill into the fewest folders that cover all of them. Several agents read each other's folders, so this avoids duplicate listings. Other options:

```bash
python install.py --list                     # agents, their skill folders, which were found
python install.py --agent codex gemini       # only these agents
python install.py --project ../my-app        # into one project, so the team gets it through git
python install.py --uninstall                # remove it
python install.py --dry-run                  # show what would happen
```

Run it again after `git pull` to update. It needs Python 3.11+ and nothing else.

### By hand: copy one folder

Copy `skills/explain-codebase` into the folder your agent reads:

| Agent | For all your projects | For one project |
|---|---|---|
| Claude Code | `~/.claude/skills/` | `.claude/skills/` |
| OpenAI Codex | `~/.codex/skills/` | `.agents/skills/` |
| GitHub Copilot (VS Code, CLI) | `~/.copilot/skills/` | `.github/skills/` |
| Cursor | `~/.agents/skills/` (also reads `~/.claude/skills/`) | `.agents/skills/` or `.cursor/skills/` |
| Gemini CLI | `~/.gemini/skills/` | `.gemini/skills/` |
| OpenCode | `~/.config/opencode/skills/` (also reads `~/.claude/skills/`, `~/.agents/skills/`) | `.opencode/skills/` |
| Others | see your agent's docs for "Agent Skills" | `.agents/skills/` is the most widely read |

macOS, Linux or WSL:

```bash
mkdir -p ~/.codex/skills && cp -r explain-codebase/skills/explain-codebase ~/.codex/skills/
```

Windows (PowerShell):

```powershell
Copy-Item -Recurse explain-codebase\skills\explain-codebase "$env:USERPROFILE\.codex\skills\"
```

Restart the agent, or reload its skills, to pick the skill up.

### Claude Code plugin

```
/plugin marketplace add SameerSunkada/explain-codebase
/plugin install explain-codebase@explain-codebase
```

### Claude app (claude.ai or desktop)

Zip the `skills/explain-codebase` folder, so that `explain-codebase/SKILL.md` is inside the zip, and upload it where the app lets you add skills (Settings → Capabilities → Skills at the time of writing). The scripts need a shell with git and Python, so a coding agent gets the most out of it.

### Any other agent

If your agent doesn't support skills, point it at the instructions directly:

```
Read /path/to/explain-codebase/skills/explain-codebase/SKILL.md and follow it to explain this repository.
```

Or add one line to the project's `AGENTS.md` (or your agent's rules file) so it applies every time:

```
To explain this codebase, follow /path/to/explain-codebase/skills/explain-codebase/SKILL.md.
```

## Use it

Just ask. Agents load the skill when a request matches:

```
Explain this repo to me: https://github.com/fastapi/full-stack-fastapi-template
```

```
I'm joining the team that owns ./billing-service next week. Walk me through how it works.
```

```
Write onboarding docs for this codebase, in depth, for new backend engineers.
```

```
Teach me how ./payments works. Quiz me until I really get it.
```

```
Make an explainer video of ./my-cli: short, with a British male voice.
```

To call it by name: `/explain-codebase` in Claude Code (`/explain-codebase:explain-codebase` as a plugin), `$explain-codebase` in Codex, or "use the explain-codebase skill" in any agent.

Options you can state in plain words:

| Option | Values | Default |
|---|---|---|
| Formats | any of: detailed docs, HTML page, tutor, video (short or long) | docs + HTML page; it asks if unclear |
| Repository | local path or Git URL | the current folder |
| Depth | `quick` (overview), `standard`, `deep` (every module, a decision log, more exercises) | `standard` |
| Audience | e.g. "new backend engineers", "a data scientist new to Rust" | a developer new to the codebase |
| Focus | the whole repository, or a subsystem or flow | whole repository |
| Output folder | any path | `<repo-name>-explained/` beside the repository |
| Video | short (8–12 min) or long (25–45 min); female or male, American or British voice | not made unless you say yes |
| Diagram style | clean (draw.io) or sketch (Excalidraw) | clean |

The skill never modifies the repository's own files. A URL is cloned with full history (`--filter=blob:none`), because commit history is one of the best sources for *why* things are the way they are.

## Choose how you learn

| Format | What you get |
|---|---|
| **Detailed docs** | Three linked Markdown documents: the full explanation, a study guide (section → files and lines), and a README to start from. They render on GitHub, including the diagrams. |
| **HTML page** | All of it as one page that opens from disk: search, code references that open the real lines, diagrams whose boxes light up their connections and open their code, an architecture map drawn from the imports, glossary tooltips, reading progress. |
| **Socratic tutor** | A conversation instead of a document: a few questions to see what you know, a skill map of the codebase, then one question at a time about the real code, until you can explain it yourself. |
| **Video** | A narrated 3Blue1Brown-style video: short (the big picture, the spine, the main flow) or long (every section). |

If you don't say, the skill asks once, offering docs + HTML page. The page and the video are built from the docs; the tutor can run on its own.

## What makes the explanations good

The skill writes the way a good teacher explains a codebase:

- **Big picture first, then the code.** It finds the *spine*, the one function or flow that is the whole system in miniature. It shows that early, then zooms into each part, and every section says where that part sits in the spine ("you are here").
- **Five beats for every component.** The question it answers → an intuition from a small example → the idea, properly named → the real code, with file and line → what it hands on to the next part.
- **Diagrams a person would draw, true to the code.** The big picture in lanes that tell the story, the main flow with numbered steps, the module map, at C4-style zoom levels. They start from the real imports and calls, every box maps to a real path, every arrow says what moves, and a checker confirms each one against the code. Mermaid covers sequence diagrams, data models and state machines.
- **Concepts tied to code.** Every concept points to where it lives in the code, and prerequisites are tiered: *must know first*, *learn as you go*, *nice to have*.
- **Decisions with evidence.** Context → decision → consequences, linked to the ADR, comment, commit or test that records it. Rationale nobody wrote down is called unknown, not invented.
- **Honest and verified.** Real numbers carry their source and denominator; invented ones are labelled *illustrative*; quoted code is checked against the file it cites.

## The interactive HTML edition

Every explanation also comes as `index.html`: all the documents in one page that opens straight from disk, with nothing to install.

- **Code one click away.** Every `path:line` reference and code link opens the real lines in a side panel, highlighted, with the surrounding code. The cited code is embedded in the page, so this works without the repository. A "View online" link points to the same lines on GitHub or GitLab, pinned to the explained commit.
- **Diagrams you can explore.** Point at a box to light up what it connects to (and what flows along each arrow); click it to open its code; expand any diagram to zoom and pan; download the Excalidraw or draw.io file to edit. An *Architecture map* page, drawn from the imports, shows every main module, a table of who uses whom, and any import cycles.
- **Find and follow.** A sidebar of every document and section highlights where you are. Full-text search opens with `/`, and links between documents jump within the page.
- **Learn as you read.** Terms from the glossary are underlined, with their definition on hover. "Mark read" on each section fills a progress bar, remembered in your browser.
- **Comfortable anywhere.** Light and dark themes, phone-sized layouts, and a clean print style. If a video was made, it's embedded with clickable chapters.

The page's content is rendered in advance, so it works offline, drawn diagrams included. Only two optional extras load from a CDN when online: Mermaid (draws sequence and state diagrams) and highlight.js (colours the code). Offline, Mermaid diagrams show their source and code stays plain. You can build it for any folder of Markdown documents:

```bash
python skills/explain-codebase/scripts/build_site.py my-project-explained --repo my-project
```

## Diagrams like draw.io, drawn from the code

Automatic graph layouts make tangles, and diagrams drawn from memory drift from the code. So the skill does what a careful person does in draw.io: it decides the story (lanes for the stages, a few boxes with plain names, short labels saying what moves, the main path numbered), and lets a script do the drawing. The content starts from the real code and is checked against it.

```bash
S=skills/explain-codebase/scripts
python $S/diagram.py init my-project -o docs/diagrams/architecture.diagram.json   # draft from imports
python $S/call_graph.py my-project --from engine.py:run --style spec > docs/diagrams/run.diagram.json
python $S/diagram.py render docs/diagrams/*.diagram.json            # SVG + .excalidraw + .drawio
python $S/diagram.py check docs/diagrams --repo my-project          # boxes and arrows vs the code
```

- **`diagram.py`** lays out a small JSON spec (lanes, boxes with a title, a line of text and the path they stand for, arrows with labels and step numbers) and draws it as an SVG for the docs, plus an Excalidraw scene and a draw.io file to edit. Two styles: `clean` (draw.io: soft fills, coloured lanes) and `sketch` (Excalidraw: hand-drawn). Shapes mean something: cylinders for stores, dashed boxes for outside services, a person for users. `init` drafts the spec from the imports; `check` confirms every box's path and every arrow against the code.
- **`call_graph.py`** traces Python calls statically (functions, imports and re-exports, constructors, `self` and `super()` through base classes, typed variables and attributes): `--list` names the busiest functions (spine candidates), `--from` draws what a function calls, numbered in order, and `--callers` who calls it, as a spec for `diagram.py` or as Mermaid.
- **`code_graph.py`** maps module dependencies from imports in Python, JavaScript/TypeScript, Go and Java/Kotlin: `summary` (who uses whom, the core, the orchestrators, cycles), `mermaid` (a flowchart with heavier arrows for more imports and colours per folder) and `verify` (checks Mermaid flowcharts in the docs).

None of them runs the code. Tests are left out by default, because they import everything and hide the architecture (`--include-tests` brings them back); `--exclude legacy vendor` leaves out other folders.

## The Socratic tutor

Choose the tutor, or just say "teach me this repo" or "quiz me on this codebase", and the skill teaches instead of writing. It investigates the code first, turns it into a lesson plan of 5–9 subskills (the problem, the big picture, the spine, each major component, the main flow, the design decisions, working on it), runs a short diagnostic, and shows a skill map:

```
F1 StratLab                               overall ██████░░░░ 58%
───────────────────────────────────────────────────────────────
The big picture: six specialists    ██████░░░░  3/5  ← now
The spine: run_strategy_orchestrator ████░░░░░░  2/5
```

Then it asks one question at a time about the real code: predict what this test returns, find where a change belongs, trace a request, explain why the design chose this. It grades strictly against the code, re-tests earlier topics without warning, and finishes with an assessment. Say `hint`, `just tell me`, `show me the code`, `harder`, `show progress` or `save state` at any time; progress is saved to `tutor-progress.md`, so you can resume later with any agent.

The method is adapted from Jane Street's [`socratic-tutor`](https://github.com/janestreet/agent_skills) skill (MIT), grounded here in the repository: every question and answer key comes from the code, with `path:line`.

## The narrated video

Once the documents are done, the skill offers a video and makes it only if you say yes. It asks how long (short or full) and which voice.

- **What you get:** a 3Blue1Brown-style MP4 with a calm, teacher-like offline voice. Diagrams build up as each sentence is spoken, and the real code from the repository appears with the line being discussed highlighted. A "you are here" view of the spine opens every chapter. It has chapter markers, soft English subtitles, an `.srt` file, and the full script.
- **How:** [Manim](https://www.manim.community/) for the animation and [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) for the voice, both running locally, plus a ready-made kit in `skills/explain-codebase/assets/video-kit/`. The kit voices the narration sentence by sentence and records exact timings, so animations land on the words. It also renders in parallel, assembles the chapters, subtitles and loudness, and checks its own work: contact sheets for layout, and speech recognition to catch mispronounced names.
- **What it costs:** about 1.3 GB of downloads (Python packages and a 340 MB voice model) and a long render, roughly an hour or more for a 30–40 minute video on a laptop. Python 3.12 is recommended.

The kit works on its own too. See [its README](skills/explain-codebase/assets/video-kit/README.md).

## What it does, step by step

1. **Pins the snapshot**: the commit hash and date, because line numbers are only true for one commit.
2. **Recon**: runs `repo_map.py` for languages, layout, manifests, entry points, docs, tests, the largest files and git hotspots, and `code_graph.py summary` for the module dependency structure.
3. **Reads the project's own words**: README, docs, ADRs, manifests and CI workflows.
4. **Finds the spine and the components**, grouping code by responsibility rather than by folder.
5. **Traces one to three flows** hop by hop with `path:line` (`call_graph.py` lists the calls in order), which become the flow diagrams and the worked example.
6. **Mines decisions, invariants, features and real numbers** from ADRs, comments, `git log -S`, `git blame` and tests.
7. **Lists the concepts** a newcomer needs, tiered by priority.
8. **Draws the key diagrams** with `diagram.py`: the big picture and each traced flow.
9. **Writes** the explanation, then the study guide, then the README.
10. **Verifies** with `check_refs.py`, `diagram.py check` and `code_graph.py verify`, fixing and rerunning until there are no errors.
11. **Builds the HTML edition** with `build_site.py`.
12. **Reviews** against a quality checklist and reports what was verified, what wasn't, and anything surprising.
13. **Tutors you**, if you chose it.
14. **Makes the video**, only if you say yes.

## The bundled scripts

The scripts are read-only, use only the Python 3.11+ standard library, and work on their own too. `diagram.py`, `call_graph.py`, `code_graph.py` and `build_site.py` are described above.

**`repo_map.py`** prints a Markdown inventory of a repository:

```bash
python skills/explain-codebase/scripts/repo_map.py path/to/repo --hotspots 15
```

It shows the snapshot (credentials are stripped from remote URLs), languages, top-level layout, manifests, entry points (from `pyproject.toml`, `package.json`, Makefiles and conventional names), docs and ADR folders, CI workflows, tests, the largest source files, the most-changed files, and recent commits.

**`check_refs.py`** verifies Markdown documents against a repository:

```bash
python skills/explain-codebase/scripts/check_refs.py path/to/docs --repo path/to/repo
```

| Check | Finding |
|---|---|
| Relative links and images point to existing files | `missing-file` (error) |
| Heading anchors exist (GitHub's rules, including `-1` for duplicates) | `missing-anchor` (error) |
| `` `path/to/file.py:120` `` references and `#L120` anchors are within the file | `missing-ref`, `bad-line` (error) |
| GitHub and GitLab permalinks map to files and lines in the local checkout | `missing-ref`, `bad-line` (error) |
| Code excerpts match the file cited just above them (elisions and added comments allowed) | `quote-mismatch` (warning) |
| Excerpts sit near the line they claim | `line-drift` (warning) |

It exits with 1 on errors, or on warnings too with `--strict`, so it can run in CI to keep docs in sync with the code.

## Tips

- **Big repositories:** ask for `quick` first, then a deep dive into the part you care about. The skill explains the top level fully and the two or three most important subsystems in depth, and lists the rest.
- **Keeping docs current:** rerun `check_refs.py`, `diagram.py check` and `code_graph.py verify` after the code changes. `bad-line`, `quote-mismatch`, `line-drift` and `unverified-edge` show exactly which passages, boxes and arrows went stale. Re-render the diagrams and rebuild `index.html`.
- **Sharing:** ask for commit-pinned permalinks instead of relative links if the documents will be read without a local checkout.
- **Private repositories:** the scripts and the video's voice run locally. Only what your agent itself reads goes to its model provider.
- **Time:** a `standard` explanation of a mid-sized repository takes a while and a good number of tokens, because the skill reads real code instead of guessing from file names.

## Repository layout

```
explain-codebase/
├── skills/explain-codebase/          the skill itself: this folder is what gets installed
│   ├── SKILL.md                      workflow and principles (open Agent Skills format)
│   ├── references/
│   │   ├── investigation.md          where to look, tracing flows, where the "why" hides
│   │   ├── teaching.md               the five beats, worked examples, voice, and why it works
│   │   ├── diagrams.md               which diagram for which question, the spec, readability, checks
│   │   ├── templates.md              outlines of the documents, depth levels
│   │   ├── verification.md           the checkers' findings, the HTML edition, quality checklist
│   │   ├── tutor.md                  the Socratic tutoring session
│   │   └── video.md                  the optional video: script writing, scene design, checks
│   ├── scripts/
│   │   ├── repo_map.py               recon inventory
│   │   ├── code_graph.py             module map from imports, Mermaid flowcharts and their checks
│   │   ├── call_graph.py             Python call graph: busiest functions, numbered flows, callers
│   │   ├── diagram.py                draws diagram specs (SVG, Excalidraw, draw.io) and checks them
│   │   ├── check_refs.py             link, reference and quote verifier
│   │   ├── build_site.py             builds the interactive HTML edition
│   │   └── mdlite.py                 the safe Markdown renderer build_site.py uses
│   ├── THIRD_PARTY_NOTICES.md        credit and licence for the adapted tutoring method
│   └── assets/
│       ├── site/                     the HTML edition's template, styles and behaviour
│       └── video-kit/                voice, Manim helpers, render, build and QA tools, starter
├── install.py                        cross-agent installer (standard library only)
├── .claude-plugin/                   Claude Code plugin and marketplace manifests
├── AGENTS.md                         instructions for agents working on this repository
├── tests/                            pytest suite
└── pyproject.toml                    dev tooling (ruff, mypy, pytest, hypothesis)
```

## Development

```bash
uv sync                          # dev tools only; the skill's scripts need no dependencies
uv run pytest                    # unit and property-based tests for the scripts, kit and installer
uv run ruff check . && uv run ruff format --check .
uv run mypy                      # strict
```

The video kit's Manim and voice code is tested end to end by rendering its starter video. See the kit's README.

## Research behind it

The structure follows established work on documentation and program comprehension:

- **Diátaxis**: explanation and reference are different kinds of documentation and work best apart ([diataxis.fr](https://diataxis.fr/)).
- **The C4 model**: architecture shown in zoom levels, from context to containers to components to code ([c4model.com](https://c4model.com/)).
- **arc42**: separate views for building blocks, runtime scenarios and cross-cutting concepts ([arc42.org](https://arc42.org/)).
- **ARCHITECTURE.md** by Alex Kladov (matklad): a codemap, invariants (often visible only as absences) and cross-cutting concerns ([matklad.github.io](https://matklad.github.io/2021/02/06/ARCHITECTURE.md.html)).
- **Architecture decision records**, Michael Nygard: context, decision, status and consequences ([cognitect.com](https://www.cognitect.com/blog/2011/11/15/documenting-architecture-decisions)).
- **Program comprehension**: developers form top-down hypotheses and confirm them through *beacons* in the code (Brooks 1983; overviews in the [program comprehension literature](https://www.cs.kent.edu/~jmaletic/Prog-Comp/Papers/OBrien01.pdf)).
- **3Blue1Brown's visual style**, through [Manim](https://www.manim.community/), the community edition of Grant Sanderson's animation engine: one idea on screen at a time, built up as it's spoken.
- **The Agent Skills format** ([agentskills.io](https://agentskills.io/specification)) and skill authoring guidance from [Anthropic](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices), [OpenAI Codex](https://developers.openai.com/codex/skills), [GitHub Copilot](https://code.visualstudio.com/docs/copilot/customization/agent-skills), [Cursor](https://cursor.com/docs/skills), [Gemini CLI](https://geminicli.com/docs/cli/skills/) and [OpenCode](https://opencode.ai/docs/skills).

It was first developed by hand on [VforVitorio/F1-StratLab](https://github.com/VforVitorio/F1-StratLab), a multi-agent Formula 1 strategy system (written explanation plus a 42-minute narrated video), and then generalised into this skill.

## License

MIT. See [LICENSE](LICENSE). The tutoring method is adapted from Jane Street's `socratic-tutor` (MIT); see [THIRD_PARTY_NOTICES.md](skills/explain-codebase/THIRD_PARTY_NOTICES.md). The video kit's dependencies have their own licences: Manim (MIT), and Kokoro and kokoro-onnx (Apache-2.0).
