# Diagrams

How to draw diagrams that read like a good draw.io page or an Excalidraw sketch, and stay true to the code.

## Contents

- [The standard](#the-standard)
- [Which diagram for which question](#which-diagram-for-which-question)
- [Drawn diagrams with diagram.py](#drawn-diagrams-with-diagrampy)
- [The spec](#the-spec)
- [Making a diagram easy to read](#making-a-diagram-easy-to-read)
- [Flows from the call graph](#flows-from-the-call-graph)
- [Mermaid, for sequences, data and states](#mermaid-for-sequences-data-and-states)
- [Plain-text fallback](#plain-text-fallback)
- [Checking diagrams](#checking-diagrams)

## The standard

A reader should understand a diagram in ten seconds, without reading the text around it. That takes what a person drawing in draw.io does by instinct, and what automatic layouts don't:

- **Answer one question.** Put it in the sentence before the diagram ("What happens when a note is saved?") and in the diagram's caption.
- **Lanes tell the story.** Group boxes into 2–5 lanes, the stages of the story in reading order: inputs → processing → decision → output, or entry points → services → storage.
- **Few boxes, plain names.** 5–9 boxes. The title is the word the text uses ("Notes service", not `server/services/notes.py`); one short line under it says what it does.
- **Every arrow says what moves.** A noun of one to three words: "note text", "SQL rows", "refund request". A dashed arrow is a runtime link (HTTP, queue, event, injection).
- **Number the main path.** When order matters, number the arrows of the main flow 1, 2, 3, and use the same numbers in the walkthrough below the diagram.
- **Every box is real.** Each box maps to a file, folder, process, store or external system, through its `path`, so it can be checked and clicked.
- **No decoration.** If removing a diagram loses nothing, remove it.

The drawing itself (layout, routing, colours, shapes, spacing) is `scripts/diagram.py`'s job. Your job is the content: the question, the lanes, the boxes and the labels.

## Which diagram for which question

| Question | Diagram | Draw with | Include |
|---|---|---|---|
| What is this system, who uses it, what does it depend on? | System context | `diagram.py`: lanes *users → system → external services* | always |
| What are the main parts and how does work move through them? | Big picture (containers or pipeline) | `diagram.py`: lanes are the stages | always, in section 0 |
| What depends on what in the code? | Module map | `diagram.py init` (drawn from imports); the HTML edition adds it as its own page | standard and deep |
| What happens, step by step, when X occurs? | Main flow | `call_graph.py --style spec`, curated, then `diagram.py` (numbered arrows) | for each traced flow |
| Who calls what, with what, in what order, and what comes back? | Sequence | Mermaid `sequenceDiagram` (`call_graph.py --style sequence` drafts one) | when the back-and-forth matters |
| What are the main modules inside one part? | Components | `diagram.py init --focus <path>`, curated | for the 1–3 parts that matter most |
| What are the core entities and how do they relate? | Data model | Mermaid `erDiagram` | when data shapes drive the design |
| What states does a thing go through? | State machine | Mermaid `stateDiagram-v2` | for jobs, orders, connections, sessions |
| Which layer may depend on which? | Layers | `diagram.py`: one lane per layer, `"arrows": "calls"` | when there are layering rules |
| Where does this section sit in the big picture? | The big picture again, one box highlighted | copy the spec, set `"color": "red"` on that box | at the start of a component section, when it helps |

## Drawn diagrams with diagram.py

```
python scripts/diagram.py init <repo> -o <docs>/diagrams/architecture.diagram.json   # draft from imports
python scripts/diagram.py render <docs>/diagrams/*.diagram.json                      # draw them all
python scripts/diagram.py check <docs>/diagrams --repo <repo>                         # check them
```

1. **Start from the code.** `init` writes a spec drawn from the real imports: the most depended-on modules in lanes from the entry points to the foundation, arrows labelled with what is imported. `--focus <path>` draws one module and its direct relations; `--max-nodes` (default 9) and `--depth` work as in `code_graph.py`. For a flow, start from `call_graph.py` instead (below).
2. **Curate it into the story.** Rename lanes to the stages of the story and boxes to the words the text uses; give each box a line saying what it does; merge or drop boxes that don't answer the diagram's question; relabel arrows with what moves; add the arrows imports can't show (runtime links, data handed over by a caller); number the main path. Keep each box's `path`.
3. **Render.** `render` writes `<name>.svg`, `<name>.excalidraw` and `<name>.drawio` beside each `<name>.diagram.json`. `--style sketch` overrides the spec's style; `--formats svg` writes only the SVG.
4. **Embed** the SVG in the Markdown: `![Saving a note, step by step](diagrams/save-note.svg)`. GitHub, GitLab and any Markdown viewer show it. The HTML edition puts the drawing itself in the page, so pointing at a box lights up its connections (and shows the labels of a crowded map), and clicking a box opens its code; it also offers the Excalidraw and draw.io files for editing.
5. **Check** with `diagram.py check` (see [Checking diagrams](#checking-diagrams)).

Keep the specs and the drawn files in `<docs>/diagrams/`. After changing a spec, render it again; the SVG is never edited by hand.

**Clean or sketch.** `clean` looks like a draw.io page: soft fills, a coloured bar on each lane, crisp lines. `sketch` looks like an Excalidraw whiteboard: a hand-drawn font and wobbly double strokes. Both use the same layout. Use one style throughout a document; `clean` is the default and suits reference material, `sketch` suits a friendly onboarding guide.

## The spec

```json
{
  "title": "Saving a note",
  "caption": "The API stores the note at once; a worker sends its reminder later.",
  "lanes": [
    {"id": "browser", "title": "Browser"},
    {"id": "api", "title": "API", "note": "server/"},
    {"id": "later", "title": "Later", "note": "every minute"}
  ],
  "nodes": [
    {"id": "editor", "title": "Note editor", "text": "the form you type in", "lane": "browser",
     "kind": "ui", "path": "web/src/NoteEditor.tsx"},
    {"id": "routes", "title": "Notes routes", "text": "checks the request", "lane": "api",
     "path": "server/routes/notes.py:42"},
    {"id": "service", "title": "Notes service", "text": "applies the rules", "lane": "api",
     "path": "server/services/notes.py"},
    {"id": "db", "title": "Postgres", "text": "notes and tags", "lane": "api", "kind": "store"},
    {"id": "worker", "title": "Reminder worker", "text": "sends due reminders", "lane": "later",
     "path": "worker/reminders.py"},
    {"id": "mail", "title": "Email service", "text": "SendGrid", "lane": "later",
     "kind": "external"}
  ],
  "edges": [
    {"from": "editor", "to": "routes", "label": "POST /notes", "step": 1, "runtime": true},
    {"from": "routes", "to": "service", "label": "note", "step": 2},
    {"from": "service", "to": "db", "label": "INSERT", "step": 3, "runtime": true},
    {"from": "service", "to": "worker", "label": "remind-at time", "via": "stored in Postgres"},
    {"from": "worker", "to": "mail", "label": "reminder email", "runtime": true}
  ]
}
```

| Field | Meaning |
|---|---|
| `title`, `caption` | the question the diagram answers, and its one-line takeaway |
| `lanes` | the stages, in reading order; `note` is a short footnote inside the lane. Optional: without lanes, boxes are layered by the arrows |
| `nodes[].kind` | the shape: `component` (default, rounded box), `store` (cylinder: database, cache, files), `external` (dashed: a service you don't own), `actor` (a person), `ui` (a window), `queue`, `document` (a config or rules file) |
| `nodes[].path` | the file or folder the box stands for, optionally with a line: `src/engine.py:120` |
| `nodes[].color` | override the lane's colour: `blue`, `green`, `orange`, `purple`, `yellow`, `red`, `grey` |
| `edges[].step` | a number in a blue badge: the order of the main flow |
| `edges[].runtime` | dashed arrow: HTTP, queue, event, injection; not checked against imports |
| `edges[].via` | who hands the data over when the two ends don't import each other ("stored in Postgres", "the scheduler passes it"); the check accepts it |
| `arrows` | `data` (default): arrows follow what flows, either direction of import counts. `calls`: arrows go from caller or importer to callee, as in a dependency map |
| `direction` | `auto` (default: left to right up to four lanes, top to bottom beyond), `right`, `down` |
| `labels` | `always` (default), or `hover` for crowded maps: labels appear for the box you point at in the HTML edition |
| `order` | `auto` (default: boxes in a lane are reordered so arrows cross less), or `given` (keep the spec's order, as flows do) |
| `style` | `clean` (default) or `sketch` |
| `notes` | footnotes under the diagram |

## Making a diagram easy to read

Before rendering, check the spec against this list. After rendering, open the SVG and look.

- [ ] It answers one question, stated in the title or caption.
- [ ] 2–5 lanes, in the order a reader thinks about the stages. More than four lanes switches to top to bottom; that's fine for pipelines.
- [ ] 5–9 boxes. More means a second diagram (one zoom level down), not a bigger one.
- [ ] Box titles of one to three words, matching the text; the line under each says what it *does*.
- [ ] Arrow labels are short nouns for what moves. A label that needs a sentence belongs in the text.
- [ ] The main path is numbered, and the walkthrough below the diagram uses the same numbers.
- [ ] Shapes mean something: stores are cylinders, outside services are dashed, people are actors.
- [ ] Runtime links are dashed and labelled with the mechanism ("HTTP POST /notes").
- [ ] Few crossings. If arrows tangle, move a box to another lane, split the diagram, or drop an arrow that the text can carry.
- [ ] Every box that is code has a `path`, and `diagram.py check` is clean.

## Flows from the call graph

`scripts/call_graph.py` reads Python code with `ast` and resolves calls statically: functions in the same file, imported names (through re-exports), constructors, `self.method` and `super()` through base classes, `module.function`, and methods on variables and attributes whose class shows in an annotation or a constructor call. Calls through callbacks, `getattr` or untyped parameters are not drawn, so a drawing shows the calls you can be sure of.

```
python scripts/call_graph.py <repo> --list                     # busiest functions: spine candidates
python scripts/call_graph.py <repo> --list service             # filter by path or name
python scripts/call_graph.py <repo> --from notes.py:create_note --depth 2 --style spec > save-note.diagram.json
python scripts/call_graph.py <repo> --from NoteService.save --style sequence   # a Mermaid draft
python scripts/call_graph.py <repo> --from search.py:index_note --callers  # who calls it
```

`--from` takes `path:function`, `path:Class.method`, `path:line` (the function around that line), a path alone (its top-level code), or a unique name. A path can be shortened to its end (`engine.py`) when only one file ends that way. `--hide TEXT...` leaves out helpers by name, `--classes` adds constructing data classes, `--max-nodes` (default 20) and `--depth` (default 3) bound the drawing.

`--style spec` writes a spec for `diagram.py`: a lane per call depth (*starts here → calls directly → two calls deep*), a box per function coloured by its file, and every call numbered in the order it happens. Curate it like any spec: rename boxes to what they do, add a line of text to each, drop the helpers that don't help, then render. `--style tree` and `--style sequence` write Mermaid instead.

## Mermaid, for sequences, data and states

Mermaid renders on GitHub and GitLab and in the HTML edition, and suits the diagrams `diagram.py` doesn't draw: sequence diagrams, data models and state machines. Keep them small.

```mermaid
sequenceDiagram
    autonumber
    actor U as Note taker
    participant A as API routes/notes.py
    participant S as services/notes.py
    participant D as Postgres
    U->>A: POST /notes
    A->>S: create_note(user, body)
    S->>D: INSERT INTO notes
    D-->>S: new id
    S-->>A: Note
    A-->>U: 201 Created
```

Number the steps (`autonumber`) and repeat the numbers in the walkthrough table below, with `path:line` for each.

```mermaid
stateDiagram-v2
    [*] --> Queued
    Queued --> Running : worker picks it up
    Running --> Done : email sent
    Running --> Failed : error
    Failed --> Queued : retry, at most 3 times
```

Data models use `erDiagram` (`USER ||--o{ NOTE : writes`).

`code_graph.py mermaid <repo>` still draws a module flowchart in Mermaid, when a drawn diagram is not wanted: arrows get heavier with more imports, boxes from the same folder share a border colour, each box says how many modules use it, labels are dropped past 20 arrows (`--labels all|none` overrides), and `--focus <path>` draws one module's own relations. Each box is mapped with a `%% id: path` comment; keep those comments when you rename boxes. A comment may carry a line (`%% f2: src/engine.py:120`), which the HTML edition opens.

**Pitfalls.** Quote labels with parentheses, brackets, colons, semicolons or `#`: `save["save_note()"]`. `end` is a reserved id. Ids are letters, digits and underscores. A `;` ends a sequence message early. Line breaks in labels are `<br/>`.

## Plain-text fallback

For a terminal reader, or an annotation no tool can place, a fenced plain-text drawing works everywhere. Keep it under about 90 characters wide:

```
   request ──► routes/notes.py ──► services/notes.py ──► repository/notes.py ──► Postgres
```

## Checking diagrams

**Drawn diagrams.** `python scripts/diagram.py check <docs>/diagrams --repo <repo>` reads every `*.diagram.json`:

| Finding | Severity | Meaning | Fix |
|---|---|---|---|
| `bad-spec` | error | the spec isn't valid; the message names the field | fix the spec |
| `missing-path` | error | a box's `path` doesn't exist | correct it (paths are from the repository root) |
| `bad-line` | error | a box's line is past the end of the file | re-read the file; line numbers drift |
| `reversed-edge` | warning | with `"arrows": "calls"`, the arrow points against the import | flip it, or use `"arrows": "data"` if arrows show what flows |
| `unverified-edge` | warning | no import connects the two boxes | add `"via"` naming who hands it over, mark it `"runtime": true`, or remove it |

**Mermaid flowcharts.** `python scripts/code_graph.py verify <docs> --repo <repo>` reads every flowchart in the documents: `missing-node-path` and `bad-node-line` (errors), `reversed-edge` and `unverified-edge` (warnings), and a note for each core module (used by several others) that no diagram shows. Arrows to boxes that aren't code are not checked. Importing a package counts as importing what its `__init__.py` re-exports.

**Looking.** The checks prove the boxes and arrows are true, not that the drawing reads well. Open each SVG, and build the HTML edition: it shows Mermaid's error under any diagram that fails to draw.
