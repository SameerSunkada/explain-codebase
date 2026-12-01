# explain-codebase

An [Agent Skill](https://agentskills.io/) that turns any code repository into an in-depth explanation a newcomer can actually learn from: architecture diagrams drawn from the real imports, the end-to-end flow, every major component traced to real code with file and line references, the concepts you need to learn, features, design decisions and their trade-offs, a worked example, a glossary and exercises. Checkers verify every link, code reference, quoted excerpt and diagram arrow against the source. Everything comes as Markdown **and as one interactive web page**, with search, clickable code, zoomable diagrams and hover definitions. On request, it also makes a **narrated, 3Blue1Brown-style video** of the same explanation.

It works with **any AI coding agent**: it's a plain folder in the open `SKILL.md` format, read natively by Claude Code, OpenAI Codex, GitHub Copilot, Cursor, Gemini CLI, OpenCode and many more. Agents without skill support can use it through a one-line prompt.

Ask your agent *"explain this repo"* and you get:

```
my-project-explained/
├── README.md                  start here: what to read for what
├── DETAILED_EXPLANATION.md    the full explanation, read top to bottom
├── STUDY_GUIDE.md             the code map: section → files and lines, concept → code
├── index.html                 the interactive edition of all three: open it in a browser
└── video/                     only if you say yes: the narrated video, chapters, subtitles
```

## Contents

- [Install](#install)
- [Use it](#use-it)
- [What makes the explanations good](#what-makes-the-explanations-good)
- [The interactive HTML edition](#the-interactive-html-edition)
- [Diagrams drawn from the code](#diagrams-drawn-from-the-code)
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
Make an explainer video of ./my-cli: short, with a British male voice.
```

To call it by name: `/explain-codebase` in Claude Code (`/explain-codebase:explain-codebase` as a plugin), `$explain-codebase` in Codex, or "use the explain-codebase skill" in any agent.

Options you can state in plain words:

| Option | Values | Default |
|---|---|---|
| Repository | local path or Git URL | the current folder |
| Depth | `quick` (overview), `standard`, `deep` (every module, a decision log, more exercises) | `standard` |
| Audience | e.g. "new backend engineers", "a data scientist new to Rust" | a developer new to the codebase |
| Focus | the whole repository, or a subsystem or flow | whole repository |
| Output folder | any path | `<repo-name>-explained/` beside the repository |
| Video | yes or no; short (8–12 min) or full (25–45 min); female or male, American or British voice | not made unless you say yes |

The skill never modifies the repository's own files. A URL is cloned with full history (`--filter=blob:none`), because commit history is one of the best sources for *why* things are the way they are.

## What makes the explanations good

The skill writes the way a good teacher explains a codebase:

- **Big picture first, then the code.** It finds the *spine*, the one function or flow that is the whole system in miniature. It shows that early, then zooms into each part, and every section says where that part sits in the spine ("you are here").
- **Five beats for every component.** The question it answers → an intuition from a small example → the idea, properly named → the real code, with file and line → what it hands on to the next part.
- **Diagrams that zoom in, drawn from the code.** C4-style Mermaid diagrams (context → containers → components), plus sequence diagrams for traced flows, data models and state machines. Dependency diagrams start from the real imports, every box maps to a real path, every arrow says what moves, and a checker confirms each arrow against the code.
- **Concepts tied to code.** Every concept points to where it lives in the code, and prerequisites are tiered: *must know first*, *learn as you go*, *nice to have*.
- **Decisions with evidence.** Context → decision → consequences, linked to the ADR, comment, commit or test that records it. Rationale nobody wrote down is called unknown, not invented.
- **Honest and verified.** Real numbers carry their source and denominator; invented ones are labelled *illustrative*; quoted code is checked against the file it cites.

## The interactive HTML edition

Every explanation also comes as `index.html`: all the documents in one page that opens straight from disk, with nothing to install.

- **Code one click away.** Every `path:line` reference and code link opens the real lines in a side panel, highlighted, with the surrounding code. The cited code is embedded in the page, so this works without the repository. A "View online" link points to the same lines on GitHub or GitLab, pinned to the explained commit.
- **Diagrams you can explore.** Mermaid diagrams are drawn in the page. Expand any of them to zoom and pan, and click a box to open the code it stands for.
- **Find and follow.** A sidebar of every document and section highlights where you are. Full-text search opens with `/`, and links between documents jump within the page.
- **Learn as you read.** Terms from the glossary are underlined, with their definition on hover. "Mark read" on each section fills a progress bar, remembered in your browser.
- **Comfortable anywhere.** Light and dark themes, phone-sized layouts, and a clean print style. If a video was made, it's embedded with clickable chapters.

The page's content is rendered in advance, so it works offline. Only two optional extras load from a CDN when online: Mermaid (draws the diagrams) and highlight.js (colours the code). Offline, diagrams show their source and code stays plain. You can build it for any folder of Markdown documents:

```bash
python skills/explain-codebase/scripts/build_site.py my-project-explained --repo my-project
```

## Diagrams drawn from the code

Diagrams drawn from memory drift from the code, so the skill starts from the real imports. `code_graph.py` reads import statements in Python, JavaScript/TypeScript, Go and Java/Kotlin. It never runs the code.

```bash
python skills/explain-codebase/scripts/code_graph.py summary my-project            # who depends on whom, core, cycles
python skills/explain-codebase/scripts/code_graph.py mermaid my-project            # a diagram of the main modules
python skills/explain-codebase/scripts/code_graph.py mermaid my-project --focus src/api --depth 3   # inside one part
python skills/explain-codebase/scripts/code_graph.py verify my-project-explained --repo my-project  # check drawn diagrams
```

- **Summary:** each module with how many others use it and how many it uses, the most imported names, the core (most depended on), the orchestrators, entry points and import cycles.
- **Mermaid:** the architecture first (modules others depend on), then the declared entry points in rounded boxes. Arrows go from importer to imported and are labelled with what flows: the imported functions and classes. Long shared prefixes are shortened, with each box's full path kept in a `%% id: path` comment.
- **Verify:** every flowchart box mapped to a path (in its label or a `%% id: path` comment) must exist, and every arrow between two mapped boxes must match a real import. Reversed and unmatched arrows are flagged, and core modules that no diagram shows are noted.

Tests are left out by default, because they import everything and hide the architecture (`--include-tests` brings them back). `--exclude legacy vendor` leaves out other folders.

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
5. **Traces one to three flows** hop by hop with `path:line`, which become the sequence diagrams and the worked example.
6. **Mines decisions, invariants, features and real numbers** from ADRs, comments, `git log -S`, `git blame` and tests.
7. **Lists the concepts** a newcomer needs, tiered by priority.
8. **Writes** the explanation, then the study guide, then the README, drafting dependency diagrams with `code_graph.py mermaid`.
9. **Verifies** with `check_refs.py` and `code_graph.py verify`, fixing and rerunning until there are no errors.
10. **Builds the HTML edition** with `build_site.py`.
11. **Reviews** against a quality checklist and reports what was verified, what wasn't, and anything surprising.
12. **Offers the video**, and makes it only if you say yes.

## The bundled scripts

The scripts are read-only, use only the Python 3.11+ standard library, and work on their own too. `code_graph.py` and `build_site.py` are described above.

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
- **Keeping docs current:** rerun `check_refs.py` and `code_graph.py verify` after the code changes. `bad-line`, `quote-mismatch`, `line-drift` and `unverified-edge` show exactly which passages and arrows went stale. Then rebuild `index.html`.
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
│   │   ├── diagrams.md               which diagram for which question, generating and checking them
│   │   ├── templates.md              outlines of the documents, depth levels
│   │   ├── verification.md           the checkers' findings, the HTML edition, quality checklist
│   │   └── video.md                  the optional video: script writing, scene design, checks
│   ├── scripts/
│   │   ├── repo_map.py               recon inventory
│   │   ├── code_graph.py             module map, diagrams from imports, diagram checks
│   │   ├── check_refs.py             link, reference and quote verifier
│   │   ├── build_site.py             builds the interactive HTML edition
│   │   └── mdlite.py                 the safe Markdown renderer build_site.py uses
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

MIT. See [LICENSE](LICENSE). The video kit's dependencies have their own licences: Manim (MIT), and Kokoro and kokoro-onnx (Apache-2.0).
