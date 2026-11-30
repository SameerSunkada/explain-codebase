# explain-codebase

A Claude skill that turns any code repository into an in-depth explanation a newcomer can actually learn from: architecture diagrams, the end-to-end flow, every major component traced to real code with file and line references, the concepts you need to learn, features, design decisions and their trade-offs, a worked example, a glossary and exercises. A checker script then verifies every link, code reference and quoted excerpt against the source.

Ask Claude *"explain this repo"* and you get a folder like this:

```
my-project-explained/
├── README.md                  start here: what to read for what
├── DETAILED_EXPLANATION.md    the full explanation, read top to bottom
└── STUDY_GUIDE.md             the code map: section → files and lines, concept → code
```

## Contents

- [What makes the explanations good](#what-makes-the-explanations-good)
- [Install](#install)
- [Use it](#use-it)
- [What it does, step by step](#what-it-does-step-by-step)
- [The bundled scripts](#the-bundled-scripts)
- [Tips](#tips)
- [Repository layout](#repository-layout)
- [Development](#development)
- [Research behind it](#research-behind-it)
- [License](#license)

## What makes the explanations good

The skill writes the way a good teacher explains a codebase:

- **Big picture first, then the code.** It finds the *spine*, the one function or flow that is the whole system in miniature. It shows that early, then zooms into each part, and every section says where that part sits in the spine ("you are here").
- **Five beats for every component.** The question it answers → an intuition from a small example → the idea, properly named → the real code, with file and line → what it hands on to the next part.
- **Diagrams that zoom in.** C4-style Mermaid diagrams (context → containers → components), plus sequence diagrams for traced flows, data models and state machines. Every box maps to a real path, and every arrow says what moves.
- **Concepts tied to code.** Every concept points to where it lives in the code, and prerequisites are tiered: *must know first*, *learn as you go*, *nice to have*.
- **Decisions with evidence.** Context → decision → consequences, linked to the ADR, comment, commit or test that records it. Rationale nobody wrote down is called unknown, not invented.
- **Honest and verified.** Real numbers carry their source and denominator; invented ones are labelled *illustrative*; quoted code is checked against the file it cites.

## Install

Pick one option.

### Option 1: as a Claude Code plugin (easy to update)

Inside Claude Code:

```
/plugin marketplace add SameerSunkada/explain-codebase
/plugin install explain-codebase@explain-codebase
```

Or from a terminal:

```bash
claude plugin marketplace add SameerSunkada/explain-codebase
claude plugin install explain-codebase@explain-codebase
```

### Option 2: as a personal skill (all your projects)

Copy the skill folder into your personal skills directory, `~/.claude/skills/`.

macOS / Linux / WSL:

```bash
git clone https://github.com/SameerSunkada/explain-codebase.git
mkdir -p ~/.claude/skills
cp -r explain-codebase/skills/explain-codebase ~/.claude/skills/
```

Windows (PowerShell):

```powershell
git clone https://github.com/SameerSunkada/explain-codebase.git
New-Item -ItemType Directory -Force "$env:USERPROFILE\.claude\skills" | Out-Null
Copy-Item -Recurse explain-codebase\skills\explain-codebase "$env:USERPROFILE\.claude\skills\"
```

To update later, `git pull` and copy again.

### Option 3: for one project only (shared with your team through git)

Copy `skills/explain-codebase` into the project's `.claude/skills/` folder and commit it.

### Option 4: in the Claude app (claude.ai or desktop)

Zip the `skills/explain-codebase` folder, so that `explain-codebase/SKILL.md` is inside the zip, and upload it where the app lets you add skills (Settings → Capabilities → Skills at the time of writing). Skills need code execution enabled there. The scripts need a shell with git and Python, so the skill works best in Claude Code.

## Use it

Just ask. The skill triggers on requests about understanding a codebase:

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
Give me a quick overview of the architecture of ~/code/my-cli, just the big picture.
```

You can also call it directly: `/explain-codebase` when installed as a personal or project skill, or `/explain-codebase:explain-codebase` when installed as a plugin, followed by the repository and any preferences:

```
/explain-codebase ../payments-api, deep, focus on the webhook flow, output to ./payments-explained
```

Options you can state in plain words:

| Option | Values | Default |
|---|---|---|
| Repository | local path or Git URL | the current folder |
| Depth | `quick` (overview), `standard`, `deep` (every module, a decision log, more exercises) | `standard` |
| Audience | e.g. "new backend engineers", "a data scientist new to Rust" | a developer new to the codebase |
| Focus | the whole repository, or a subsystem or flow | whole repository |
| Output folder | any path | `<repo-name>-explained/` beside the repository |

The skill never modifies the repository's own files. A URL is cloned with full history (`--filter=blob:none`), because commit history is one of the best sources for *why* things are the way they are.

## What it does, step by step

1. **Pins the snapshot**: the commit hash and date, because line numbers are only true for one commit.
2. **Recon**: runs `repo_map.py` for languages, layout, manifests, entry points, docs, tests, the largest files and git hotspots.
3. **Reads the project's own words**: README, docs, ADRs, manifests and CI workflows.
4. **Finds the spine and the components**, grouping code by responsibility rather than by folder.
5. **Traces one to three flows** hop by hop with `path:line`, which become the sequence diagrams and the worked example.
6. **Mines decisions, invariants, features and real numbers** from ADRs, comments, `git log -S`, `git blame` and tests.
7. **Lists the concepts** a newcomer needs, tiered by priority.
8. **Writes** the explanation, then the study guide, then the README.
9. **Verifies** with `check_refs.py`, fixing and rerunning until there are no errors.
10. **Reviews** against a quality checklist and reports what was verified, what wasn't, and anything surprising.

## The bundled scripts

Both are read-only, use only the Python 3.11+ standard library, and work on their own too.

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
- **Keeping docs current:** rerun `check_refs.py` after the code changes. `bad-line`, `quote-mismatch` and `line-drift` show exactly which passages went stale.
- **Sharing:** ask for commit-pinned permalinks instead of relative links if the documents will be read without a local checkout.
- **Private repositories:** everything runs locally. Nothing is sent anywhere except what your Claude session itself reads.
- **Time:** a `standard` explanation of a mid-sized repository takes a while and a good number of tokens, because the skill reads real code instead of guessing from file names.

## Repository layout

```
explain-codebase/
├── .claude-plugin/
│   ├── plugin.json              plugin manifest
│   └── marketplace.json         lets this repo be added as a plugin marketplace
├── skills/explain-codebase/     the skill itself (this is the folder you install)
│   ├── SKILL.md                 workflow and principles
│   ├── references/
│   │   ├── investigation.md     where to look, tracing flows, where the "why" hides
│   │   ├── teaching.md          the five beats, worked examples, voice, and why it works
│   │   ├── diagrams.md          which diagram for which question, Mermaid templates
│   │   ├── templates.md         outlines of the three documents, depth levels
│   │   └── verification.md      the checker's findings, quality checklist
│   └── scripts/
│       ├── repo_map.py          recon inventory
│       └── check_refs.py        link, reference and quote verifier
├── tests/                       pytest suite for the scripts
└── pyproject.toml               dev tooling (ruff, mypy, pytest, hypothesis)
```

## Development

```bash
uv sync                          # dev tools only; the scripts need no dependencies
uv run pytest                    # 79 tests, including property-based tests
uv run ruff check . && uv run ruff format --check .
uv run mypy                      # strict
claude plugin validate .         # plugin and marketplace manifests
```

## Research behind it

The structure follows established work on documentation and program comprehension:

- **Diátaxis**: explanation and reference are different kinds of documentation and work best apart ([diataxis.fr](https://diataxis.fr/)).
- **The C4 model**: architecture shown in zoom levels, from context to containers to components to code ([c4model.com](https://c4model.com/)).
- **arc42**: separate views for building blocks, runtime scenarios and cross-cutting concepts ([arc42.org](https://arc42.org/)).
- **ARCHITECTURE.md** by Alex Kladov (matklad): a codemap, invariants (often visible only as absences) and cross-cutting concerns ([matklad.github.io](https://matklad.github.io/2021/02/06/ARCHITECTURE.md.html)).
- **Architecture decision records**, Michael Nygard: context, decision, status and consequences ([cognitect.com](https://www.cognitect.com/blog/2011/11/15/documenting-architecture-decisions)).
- **Program comprehension**: developers form top-down hypotheses and confirm them through *beacons* in the code (Brooks 1983; overviews in the [program comprehension literature](https://www.cs.kent.edu/~jmaletic/Prog-Comp/Papers/OBrien01.pdf)).
- **Anthropic's skill authoring best practices**: concise `SKILL.md`, progressive disclosure through one level of reference files, scripts for deterministic steps, and validation loops ([docs](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)).

It was first developed by hand on [VforVitorio/F1-StratLab](https://github.com/VforVitorio/F1-StratLab), a multi-agent Formula 1 strategy system, and then generalised into this skill.

## License

MIT. See [LICENSE](LICENSE).
