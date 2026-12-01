# Verification

How to prove the documents match the code before handing them over.

## Contents

- [Run the checker](#run-the-checker)
- [What each finding means](#what-each-finding-means)
- [Check the diagrams](#check-the-diagrams)
- [What the checkers cannot see](#what-the-checkers-cannot-see)
- [Build and look at the HTML edition](#build-and-look-at-the-html-edition)
- [Quality checklist](#quality-checklist)
- [Reporting back](#reporting-back)

## Run the checker

```
python scripts/check_refs.py <output-folder> --repo <path-to-repository>
```

It reads every `.md` file in the folder (or a single file) and checks:

1. **Relative links and images** point to files or folders that exist (relative to the document).
2. **Heading anchors** (`file.md#some-heading` or `#some-heading`) exist, using GitHub's anchor rules (lowercase, punctuation removed, spaces to hyphens, `-1`, `-2` for duplicates).
3. **Code positions** written as `` `path/to/file.py:120` `` or `` `path/to/file.py:120-140` `` exist in the repository, and the lines are within the file.
4. **Line anchors** on links (`file.py#L120`, `#L120-L140`) and **GitHub or GitLab permalinks** (`…/blob/<commit>/<path>#L120`) point to files in the repository with enough lines. Permalinks are checked against the local checkout, so make sure it is at the same commit.
5. **Quoted code:** each fenced code block whose nearest preceding line links to or names a repository file is compared with that file. Lines containing `...` (elisions) are skipped, and short trailing comments are tolerated. If the preceding line also says "line N", the quote is expected near line N.

Exit code: `0` when there are no errors, `1` when there are errors. Warnings don't fail the run unless `--strict` is given. Without `--repo`, only links and anchors are checked.

Run it, fix, and rerun until it reports no errors. Then read every warning.

## What each finding means

| Finding | Severity | Usual cause | Fix |
|---|---|---|---|
| `missing-file` | error | typo in a link, wrong number of `../`, file moved | correct the path relative to the document |
| `missing-anchor` | error | heading renamed, or the anchor computed by hand | copy the anchor from the heading: lowercase, drop punctuation, spaces → `-` |
| `missing-ref` | error | `path:line` where the path is not in the repository (often relative to the wrong root) | use the path from the repository root |
| `bad-line` | error | line number past the end of the file | re-read the file; line numbers drifted or were guessed |
| `quote-mismatch` | warning | excerpt paraphrased, reformatted, or taken from a different file | copy the code verbatim from the cited file, or cite the right file |
| `line-drift` | warning | the quote exists but far from the stated line | update the line number |

## Check the diagrams

```
python scripts/diagram.py check <output-folder>/diagrams --repo <path-to-repository>
python scripts/code_graph.py verify <output-folder> --repo <path-to-repository>
```

The first reads every `*.diagram.json` spec: each box's path (and line) must exist, and each arrow between two boxes of code must match an import, unless it is marked `"runtime": true` or names who hands the data over (`"via"`). The second reads every Mermaid flowchart in the documents: each box is mapped to a path (from its label or a `%% id: path` comment) and each arrow between mapped boxes must match an import; it also notes core modules no diagram shows. `diagrams.md` explains every finding. Fix the errors; for each warning, fix the arrow or say what it stands for.

Then look at each SVG. The checks prove the boxes and arrows are true, not that the drawing reads well: run the checklist in `diagrams.md` ("Making a diagram easy to read").

## What the checkers cannot see

Check these by hand:

- **Claims in prose.** Pick at least five statements about behaviour ("retries three times", "runs only when X") and confirm each in the code.
- **Numbers.** Re-derive every calculation in worked examples. Check every quoted figure against its source and denominator.
- **Runtime arrows.** Arrows for HTTP calls, queues, events and injected dependencies have no import behind them, and `via` arrows rest on your reading; confirm each by finding where the call is made, the handler is registered or the data is handed over. Sequence diagrams aren't checked automatically either: walk each step against the traced flow.
- **Invariants.** Rerun the search behind each one.
- **Commands.** Running commands is not required, but say whether they were run. Don't install heavy dependencies without the user's agreement.

## Build and look at the HTML edition

```
python scripts/build_site.py <output-folder> --repo <path-to-repository>
```

It writes `<output-folder>/index.html` and prints what it found: documents, sections, code citations and embedded files, glossary terms, video chapters, drawn diagrams, and whether it added the architecture map. Check that the counts make sense (no citations usually means the code references use a different root than `--repo`; fewer drawn diagrams than SVGs you embedded means an image link is wrong), then open the page once and look: every diagram drawn (a failing Mermaid one shows its error under it), pointing at a box of a drawn diagram lights up its connections and clicking it opens the right code, a code reference opens the right lines, the glossary terms are underlined, and search finds a key term. Drawn diagrams are inline SVG and work offline; Mermaid and code colouring load from a CDN when online, and offline the page shows Mermaid source instead.

## Quality checklist

Before reporting back, confirm:

- [ ] The snapshot commit and date appear in all three documents.
- [ ] Section 0 alone tells a newcomer what the system is, its main parts, and its one key idea.
- [ ] The spine is shown early, and every component section says where it sits in it.
- [ ] Every component section has the five beats: question, intuition, idea, code, handoff.
- [ ] There's a big-picture diagram drawn with `diagram.py` (lanes as stages, 5–9 boxes, labelled arrows); every box that stands for code has its path.
- [ ] At least one flow is traced step by step with `path:line` for each step, and its diagram numbers the same steps.
- [ ] Design decisions have evidence links; unrecorded rationale is marked unknown.
- [ ] Every number has a source or is labelled illustrative; worked-example arithmetic is correct.
- [ ] The worked example follows one concrete input through every stage.
- [ ] Key concepts are tiered and each has a code anchor and something to read.
- [ ] Every term used is defined at first use or in the glossary.
- [ ] The study guide's section numbers match the detailed explanation's.
- [ ] `check_refs.py`, `diagram.py check` and (for Mermaid flowcharts) `code_graph.py verify` report no errors, and every warning has been read.
- [ ] `index.html` builds, and opening it shows the diagrams drawn and code references opening.
- [ ] Nothing in the project's own files was changed.

## Reporting back

Tell the user, briefly:

1. Where the folder is, and which document to open first (usually `index.html`).
2. The commit the explanation describes.
3. The verification result (errors fixed, warnings remaining and why), and what wasn't verified (for example, "commands were not run").
4. Notable findings: places where the docs and code disagree, weakly supported numbers, surprising design decisions. Keep these neutral; they are observations, not a review.
5. Natural follow-ups, such as a deep dive into a subsystem that was only summarised.
