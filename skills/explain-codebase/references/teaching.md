# Teaching: how to write an explanation that clicks

How to turn an accurate model of the code into writing a newcomer can follow, and why each habit works.

## Contents

- [Why this approach](#why-this-approach)
- [The spine and "you are here"](#the-spine-and-you-are-here)
- [The five beats for every component](#the-five-beats-for-every-component)
- [Worked examples](#worked-examples)
- [Analogies](#analogies)
- [Code excerpts](#code-excerpts)
- [Tying concepts to code](#tying-concepts-to-code)
- [Design decisions](#design-decisions)
- [Honesty rules](#honesty-rules)
- [Voice and style](#voice-and-style)
- [A section checklist](#a-section-checklist)

## Why this approach

Each habit below rests on established work:

| Idea | Source | What it means here |
|---|---|---|
| Explanation is its own kind of documentation | Diátaxis (diataxis.fr) | The main document builds *understanding*; it is not a tutorial, how-to or reference. Commands and lookup tables go in their own places |
| Comprehension is top-down hypothesis plus bottom-up confirmation via *beacons* | Brooks 1983; program-comprehension literature | Give the whole picture and the spine first, then show recognisable code that confirms it |
| Zoom levels: context → containers → components → code | C4 model (c4model.com) | Diagrams and sections go from the outside in, one level at a time |
| A codemap, invariants and cross-cutting concerns orient contributors best | matklad, "ARCHITECTURE.md" (2021) | The study guide is a codemap; invariants and cross-cutting concerns get their own sections |
| Building blocks, runtime scenarios and crosscutting concepts are separate views | arc42 (sections 5, 6, 8) | Components (static), flows (runtime) and cross-cutting concerns are separate sections |
| Decisions are best recorded as context, decision, consequences | Nygard ADRs (2011) | Every design decision is explained in that shape, with evidence |
| Worked examples and concreteness help novices | cognitive-load research on the worked-example effect | Show a concrete case with real numbers before the general rule |

## The spine and "you are here"

Pick one function or flow that contains the whole system in miniature, show it early (section 2 of the template), and say: "every section below zooms into one of these lines". Then start each component section with its place in the spine ("Stage 3 in `run_pipeline`, called once per request"), and repeat a small version of the architecture diagram with that component highlighted. This one habit prevents the most common failure of codebase explanations: the reader understands each part but can't say how they fit together.

## The five beats for every component

Write every component (and every non-trivial concept) in this order:

1. **The question.** What does this part answer or do, in one sentence a newcomer would ask? ("How does search find a note among thousands in milliseconds?" beats "The search module.")
2. **The intuition.** A small concrete picture or example, before any jargon. ("Think of the index at the back of a book: instead of reading every page, you look the word up and get the page numbers.")
3. **The idea.** The proper concept, named and defined, with the formula or algorithm if there is one.
4. **The code.** The real excerpt that implements it, with its file and line, then one or two sentences on what to notice. ("Note the padding is on the left only: that is what makes it causal.")
5. **The handoff.** What this part produces and who consumes it next ("the matching note ids go to the ranking step, section 6"). This is the sentence that ties the parts together.

End the component with a one-line takeaway if the section is long.

## Worked examples

- Use real values from the repository where possible (a real config, a real record from fixtures or test data, a real run's output). Cite them.
- When inventing numbers, keep them simple, show the arithmetic, and label them *illustrative*.
- Include one end-to-end worked example near the end: one concrete input followed through every stage, with what each stage produces. It is the payoff of the whole document, so make it the scenario readers care most about.
- Check every calculation. A wrong sum destroys trust in everything around it.

## Analogies

Map an analogy explicitly onto the code ("the librarian = the search service, `search.py`"), use one analogy per idea, and say where it breaks down if the difference matters. Drop analogies that need more explaining than the thing itself.

## Code excerpts

- Verbatim, trimmed with `...` lines, under about 25 lines, and only the lines that carry the idea.
- Introduced by a source link and a line number on the line just before the block, so `check_refs.py` can verify the quote.
- Followed by what to notice. Never narrate code line by line: say what matters and why.
- Short trailing comments may be added to point at something (`# 2 % of each value`). Never change identifiers, values or logic.
- Prefer the definition (the class or function signature and its key lines) over a call site, unless the call site is the point.

## Tying concepts to code

Every concept named in the text appears in two places: where it is explained (in the detailed explanation) and where it lives in the code (in the study guide's concept table, with `path:line`). Every code excerpt illustrates a named concept. If a concept has no code anchor, either it doesn't belong in this document or the anchor still has to be found.

## Design decisions

Present each decision as:

- **Context:** the problem or pressure at the time;
- **Decision:** what was chosen (and what was rejected, if recorded);
- **Consequences:** what it costs and what it buys;
- **Evidence:** a link to the ADR, comment, commit or test.

Decisions that look odd until explained are the most valuable ones: a default chosen for safety, a duplicated constant kept on purpose, a slower algorithm chosen for reproducibility.

## Honesty rules

- A number without a source is either removed, or labelled illustrative.
- A rationale nobody recorded is called unknown. "The code doesn't say why" is a useful sentence.
- When the documents simplify, say so and point to the precise version.
- Report what is weak, unfinished or known to be wrong in the project, neutrally; a newcomer needs that more than praise.
- Distinguish "the code does X" (verified) from "the docs say X" (claimed).

## Voice and style

- Second person, present tense, plain words, short sentences. Write the way a good teacher talks a colleague through the code.
- Define every term at first use, and add it to the glossary.
- One idea per subsection. If a paragraph needs a second idea, it needs a second heading.
- Tables for comparisons and lookups, prose for reasoning, numbered lists for sequences.
- No filler: no "it's worth noting", no praise of the project, no summaries of what was just said.
- Keep the project's spelling conventions and terminology; don't rename its concepts.

## A section checklist

Before moving to the next section, check that it:

- [ ] opens with the question it answers;
- [ ] gives an intuition before jargon;
- [ ] shows real code with a verifiable source line;
- [ ] says where it sits in the spine, and what it hands on;
- [ ] defines new terms and adds them to the glossary;
- [ ] labels invented numbers as illustrative, and cites real ones.
