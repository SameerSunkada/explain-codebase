# Investigating a repository

How to build an accurate model of an unfamiliar codebase before writing a word about it.

## Contents

- [Reading order](#reading-order)
- [Where the spine usually is](#where-the-spine-usually-is)
- [Components and boundaries](#components-and-boundaries)
- [Tracing a flow](#tracing-a-flow)
- [The core data structures](#the-core-data-structures)
- [Decisions: where the "why" hides](#decisions-where-the-why-hides)
- [Invariants](#invariants)
- [Features](#features)
- [Numbers and claims](#numbers-and-claims)
- [Concepts and prerequisites](#concepts-and-prerequisites)
- [How to build, run and test it](#how-to-build-run-and-test-it)
- [Useful commands](#useful-commands)
- [When docs and code disagree](#when-docs-and-code-disagree)

## Reading order

Work top-down, then confirm bottom-up. Research on program comprehension finds that experienced developers form a hypothesis about what a program does from domain knowledge and documentation, then look for *beacons* (recognisable names, structures, patterns) in the code to confirm or reject it. Newcomers who start bottom-up, line by line, drown. So:

1. The project's own description: README, docs, ARCHITECTURE files.
2. The manifests: dependencies reveal the frameworks and therefore the shape (a web framework implies routes and handlers; an ML library implies training and inference stages).
3. The entry points: what runs when someone uses the project.
4. The spine (below), then each component it calls.
5. Tests, as executable statements of intended behaviour. Treat them as hypotheses, not truth: tests can drift from the code.

Write down a one-paragraph hypothesis of how the system works after step 3, and revise it as you read. The final explanation is that hypothesis, corrected and backed by evidence.

## Where the spine usually is

The spine is the smallest code from which the rest can be explained. Typical locations:

| Kind of project | Start at | The spine is usually |
|---|---|---|
| Web backend | route table / router setup | the request path: middleware → handler → service → data access |
| Frontend app | the root component and router | the state store and how a user action updates it (dispatch → reducer → render) |
| CLI tool | `main`, the console-script entry in the manifest | the command's run function that calls each stage |
| Library | the public API (`__init__`, `index`, `lib.rs`, exported types) | the core type and its main method, plus how the public API reaches it |
| Data / ML pipeline | the orchestration script, DAG or notebook | the pipeline function or DAG that lists the stages in order |
| Compiler / interpreter | the driver | lexer → parser → AST/IR → passes → backend |
| Game / simulation | the executable's main | the main loop: input → update → render |
| Service mesh / microservices | deployment manifests (compose, k8s) | the main user-facing request as a sequence across services |
| Agent / LLM application | the agent or chain definition | the loop or graph: observe → decide → act, and where tools and models are called |
| Mobile app | app delegate / main activity, navigation graph | the main screen's data flow: view → view model → repository |

If several candidates exist, pick the one through which the most important feature passes.

## Components and boundaries

- Group by responsibility. A folder called `utils/` is not a component; the five things inside it may belong to three different ones.
- For each component, record its responsibility in one sentence, its main files, what it depends on, what depends on it, and its key types.
- Find the real dependency direction from imports, not from the folder tree. `scripts/code_graph.py summary <repo>` does this for Python, JavaScript/TypeScript, Go and Java/Kotlin: which modules use which, the core, the orchestrators, and cycles. `--focus <path> --depth N` (with `mermaid`) zooms into one component. For other languages, or to confirm one dependency, search: `from app.db` or `import "app/db"` across the code shows who reaches the database layer.
- Note layering rules and where they are broken: breaks are often where the interesting history is.

## Tracing a flow

For Python, start with the call graph: `scripts/call_graph.py <repo> --list` names the functions that make the most calls (spine candidates), and `--from <path:function> --depth 2` lists what one calls, in order, with the line of each call (`--callers` lists who calls it). It resolves calls statically, so it misses callbacks and dynamic dispatch: treat it as a map of where to read, then read.

For each flow, fill a hop table while reading. It becomes the flow diagram (with the same step numbers) and the walkthrough:

| # | Where (`path:line`) | What happens | Data at this point |
|---|---|---|---|
| 1 | `src/cli.py:40` | parses arguments, builds `Config` | `Config(path=..., verbose=False)` |
| 2 | `src/engine.py:121` | `run(config)` loads input | `list[Record]` |

Rules: read each hop, never infer it from a name. Follow the real call, including indirection through interfaces, registries, decorators, dependency injection and event buses (search for where the handler is registered). Stop at I/O boundaries and name them. Note error handling at each hop, because the error path is where newcomers get lost.

## The core data structures

Most systems have one or two structures everything passes around: a request context, a state object, a message, a database schema, a config. Find them early: they are the vocabulary of the whole codebase. Explain them with their real definition and a filled-in example instance.

## Decisions: where the "why" hides

Sources, from most to least reliable:

1. ADRs and design docs (`docs/adr/`, `decisions/`, RFCs). A decision record typically states context, decision, status and consequences (Nygard's format).
2. Comments that justify rather than describe. Search for `because`, `instead of`, `we tried`, `workaround`, `hack`, `NOTE`, `XXX`, `FIXME`, and issue references like `#123`.
3. Commit history: `git log -S "<symbol>" --oneline` finds commits that added or removed a string; `git log --follow -p <file>` shows a file's evolution; `git blame -L 100,140 <file>` shows who changed those lines in which commit, and that commit's message often says why.
4. CHANGELOG entries and release notes.
5. Tests that pin a behaviour, especially regression tests named after a bug.
6. Configuration defaults with comments.

For each decision, record context → decision → alternatives considered → consequences (good and bad) → evidence (a link). If the evidence is missing, say "the repository does not record why", and offer a plausible reason only if clearly marked as unverified.

## Invariants

Invariants are rules that hold everywhere: "every query goes through the repository layer", "no function in `core/` performs I/O", "IDs are never reused". They are often expressed as an absence, so they can't be seen by reading one file. State one only after a search confirms it. Name the search in the study guide so readers can re-check it.

## Features

Build a table of features: feature → how a user triggers it (command, route, button) → entry point (`path:line`) → main code path → tests. Sources: README, docs, CLI `--help` output, route tables, UI menus, the CHANGELOG.

## Numbers and claims

For every number you quote (a limit, a default, a benchmark, an accuracy figure), record where it comes from. Prefer generated reports and code constants over prose. Check the denominator: "50 % accuracy" over 200 graded cases out of 600 eligible ones is a different claim from 50 % over all 600. When the docs and a generated report disagree, quote both and say which is newer.

## Concepts and prerequisites

Collect candidate concepts from:

- manifests and imports (frameworks, libraries, protocols);
- algorithm and pattern names in identifiers and comments (e.g. `retry_with_backoff`, `LRUCache`, `Saga`, `MonteCarlo`);
- domain vocabulary in type and variable names;
- anything the code assumes without explaining (concurrency model, transaction semantics, numerical methods).

Then tier them: *must know first* (without it the code is unreadable), *learn as you go* (explained in the documents when first met), *nice to have* (pointers only).

## How to build, run and test it

Trust, in order: CI workflow files, Makefile / task-runner targets, manifest scripts (`package.json` scripts, `[project.scripts]`), then README instructions. Quote the commands exactly. Don't run heavy installs or anything that touches the network or external services without the user's go-ahead; it is enough to report the commands and whether they were run.

## Useful commands

These work in both bash and PowerShell when git is installed:

```
git -C <repo> log -1 --format="%H %cd" --date=short     # snapshot
git -C <repo> ls-files | wc -l                           # tracked file count (bash)
git -C <repo> log --format= --name-only | sort | uniq -c | sort -rn | head -20   # hotspots (bash)
git -C <repo> log -S "symbol_name" --oneline             # when a symbol appeared or vanished
git -C <repo> blame -L 100,140 path/to/file.py           # line history
git -C <repo> grep -n "pattern"                          # search tracked files only
```

Prefer `git grep` or a code-search tool over grepping the whole folder, so vendored and generated files don't flood the results.

## When docs and code disagree

The code is the truth about behaviour; the docs may be the truth about intent. Explain what the code does, cite the doc, and point out the difference in one neutral sentence. These differences are among the most useful things a newcomer can learn.
