# Diagrams

Which diagram answers which question, how to draw it in Mermaid, and how to keep it true to the code.

## Contents

- [Rules for every diagram](#rules-for-every-diagram)
- [Generate from the code, then curate](#generate-from-the-code-then-curate)
- [Map every box to its code](#map-every-box-to-its-code)
- [Which diagram for which question](#which-diagram-for-which-question)
- [Templates](#templates)
- [Mermaid pitfalls](#mermaid-pitfalls)
- [Plain-text fallback](#plain-text-fallback)
- [Checking diagrams](#checking-diagrams)

## Rules for every diagram

- **Answer one question.** Put the question in the sentence just before the diagram ("What talks to what when a note is saved?").
- **Every box is a real thing.** Each node maps to a path, process, data store or external system. Put the path in the label, or map it with a `%% id: path` comment (below), so the checker can verify it and the HTML edition can open its code.
- **Every arrow says what moves.** Label edges with the data, call or event, not just an arrow. For dependencies, name the imported functions or classes; for runtime links, name the protocol ("HTTP POST /notes", "enqueue job").
- **Stay small.** About 12 nodes at most. If it needs more, it needs a zoom level (C4 style): one diagram per level.
- **Same names as the text.** A box called "Scheduler" must not be "Job runner" in the prose.
- **No decoration.** If removing the diagram loses nothing, remove it.
- **Highlight without relying on colour.** Use a thick border (`classDef`), which works in light and dark themes and for colour-blind readers.

Mermaid renders natively on GitHub and GitLab, in Obsidian, in VS Code with a Mermaid preview extension, and in the HTML edition, so it is the default format.

## Generate from the code, then curate

Diagrams drawn from memory drift from the code. Start dependency diagrams from the real imports instead:

```
python scripts/code_graph.py mermaid <repo>                                  # the main modules
python scripts/code_graph.py mermaid <repo> --focus src/agents --depth 3     # inside one component
python scripts/code_graph.py mermaid <repo> --exclude legacy --max-nodes 10  # leave folders out
```

The draft shows the modules other modules depend on (the architecture) first, plus at most two entry points, preferring the commands the project's manifests declare. Entry points nothing imports get a rounded box. Arrows point from importer to imported, and each is labelled with up to two of the imported names (public names first), so a reader sees *what* flows. Tests are left out unless `--include-tests` is given.

Then curate it by hand. Keep the boxes that answer the diagram's question; rename them to the words the text uses ("Search service" rather than `server/services/search.py`); merge or drop the rest; and add arrows that imports can't show (HTTP calls, queues, events, dependency injection), labelled with what they carry. Don't delete the mapping comments when you rename boxes.

`code_graph.py summary <repo>` is the companion table: every module with how many modules use it and how many it uses, the most imported names, the core and the orchestrators, and import cycles. Cycles and one-way dependencies are where layering rules live, which makes them good material for the "Layers" diagram and the invariants section.

## Map every box to its code

A box can carry its path in its label (`api["routes/notes.py<br/>HTTP endpoints"]`). When a friendly label reads better, map the box with a comment line inside the diagram instead. Mermaid ignores comments, but the checker and the HTML edition read them:

```mermaid
flowchart LR
    %% search: server/services/search.py
    %% notes: server/services/notes.py
    notes["Notes service"] -- "index_note" --> search["Search service"]
```

Map folders the same way (`%% agents: src/agents`). Boxes for things outside the code (a database, a user, an external API) need no mapping. In the HTML edition, mapped boxes are clickable and open the file, or a list of the files in a folder.

## Which diagram for which question

| Question | Diagram | Mermaid type | Include |
|---|---|---|---|
| What is this system, who uses it, and what does it depend on? | System context (C4 level 1) | `flowchart LR` | always |
| What are the runnable parts and data stores, and how do they talk? | Containers (C4 level 2) | `flowchart LR` with `subgraph` | when there is more than one process or store |
| What are the main modules inside the most important part? | Components (C4 level 3) | `flowchart TB` | for the 1–3 parts that matter most |
| What happens, in order, when X occurs? | Sequence | `sequenceDiagram` | for each traced flow |
| What are the core entities and how do they relate? | Data model | `erDiagram` or `classDiagram` | when data shapes drive the design |
| What states does a thing go through? | State machine | `stateDiagram-v2` | for jobs, orders, connections, sessions… |
| How does data move through stages? | Pipeline | `flowchart LR` | for ETL, ML, compilers, build systems |
| Which layer may depend on which? | Layers | `flowchart TB` | when there are layering rules or invariants |
| Where am I in the big picture? | The spine diagram again, with one part highlighted | any of the above + `classDef` | at the start of each component section |

C4's advice applies: component diagrams only where they add value. A code-level (class) diagram is rarely worth it, because the code excerpt itself does that job better.

## Templates

All templates use one running example, a small notes app, so they can be compared. Replace every name with the real one.

### System context

```mermaid
flowchart LR
    user(["Note taker"])
    sys["Notes app<br/>stores and searches notes"]
    mail["Email service<br/>(SendGrid)"]
    auth["Identity provider<br/>(OAuth)"]
    user -- "writes and searches notes" --> sys
    sys -- "sends reminders" --> mail
    sys -- "verifies sign-in" --> auth
```

### Containers

```mermaid
flowchart LR
    user(["Note taker"])
    subgraph app [Notes app]
        web["Web UI<br/>React"]
        api["API<br/>FastAPI"]
        worker["Worker<br/>reminders"]
        db[("Postgres")]
        queue[("Redis queue")]
    end
    user -- "HTTPS" --> web
    web -- "JSON over HTTP" --> api
    api -- "SQL" --> db
    api -- "enqueue reminder" --> queue
    queue -- "job" --> worker
    worker -- "SQL" --> db
```

### Components, with "you are here"

```mermaid
flowchart TB
    routes["routes/notes.py<br/>HTTP endpoints"]
    service["services/notes.py<br/>business rules"]
    search["services/search.py<br/>full-text search"]
    repo["repository/notes.py<br/>SQL access"]
    routes --> service
    routes --> search
    service --> repo
    search --> repo
    classDef here stroke-width:4px
    class service here
```

### Sequence (one traced flow)

```mermaid
sequenceDiagram
    autonumber
    actor U as Note taker
    participant W as Web UI
    participant A as API routes/notes.py
    participant S as services/notes.py
    participant D as Postgres
    U->>W: types a note, clicks Save
    W->>A: POST /notes
    A->>S: create_note(user, body)
    S->>D: INSERT INTO notes
    D-->>S: new id
    S-->>A: Note
    A-->>W: 201 Created
    W-->>U: shows the saved note
```

Number the steps (`autonumber`) and repeat the numbers in the walkthrough table below the diagram, with `path:line` for each.

### Data model

```mermaid
erDiagram
    USER ||--o{ NOTE : writes
    NOTE }o--o{ TAG : "tagged with"
    USER {
        int id PK
        string email
    }
    NOTE {
        int id PK
        int user_id FK
        text body
        datetime remind_at
    }
    TAG {
        int id PK
        string name
    }
```

### State machine

```mermaid
stateDiagram-v2
    [*] --> Queued
    Queued --> Running : worker picks it up
    Running --> Done : email sent
    Running --> Failed : error
    Failed --> Queued : retry, at most 3 times
    Done --> [*]
```

### Pipeline

```mermaid
flowchart LR
    raw[("raw CSV files")] -->|parse| rows["rows"]
    rows -->|validate| clean["clean rows"]
    clean -->|aggregate| stats["daily stats"]
    stats -->|render| report["HTML report"]
```

### Layers

```mermaid
flowchart TB
    ui["ui/ - React components"] --> client["api_client/ - HTTP calls"]
    client --> routes["server/routes/"]
    routes --> services["server/services/"]
    services --> repo["server/repository/"]
    repo --> db[("Postgres")]
```

State the rule in words beside it ("arrows only point down; nothing in `services/` imports from `routes/`"), and name the search that confirms it.

## Mermaid pitfalls

- **Quote labels with special characters.** Parentheses, brackets, braces, colons, semicolons, `#` and quotes inside a label need the label in double quotes: `save["save_note()"]`.
- **`end` is reserved.** A node id of `end` (lowercase) breaks flowcharts; use `finish` or `End`.
- **Plain node ids.** Use letters, digits and underscores for ids; put spaces and punctuation in the label instead.
- **Semicolons end a statement.** In sequence-diagram messages, a `;` cuts the message off. Use a comma.
- **Line breaks** in labels are `<br/>`.
- **Subgraph titles** go in brackets after an id: `subgraph app [Notes app]`.
- **Ids that start with `o` or `x`** right after a link (`A---oB`) turn into circle or cross arrowheads. Rename them.
- **Arrow types:** `-->` solid, `-.->` dotted (use for async or optional), `==>` thick (use sparingly, for the main path).

## Plain-text fallback

When the reader will see the document in a terminal, or a diagram needs annotations Mermaid can't place, a fenced plain-text drawing works everywhere:

```
   request ──► routes/notes.py ──► services/notes.py ──► repository/notes.py ──► Postgres
                    │                      │
                    └──► services/search.py┘
```

Keep plain-text diagrams narrow (under about 90 characters) so they don't wrap.

## Checking diagrams

**Against the code.** `python scripts/code_graph.py verify <docs> --repo <repo>` reads every flowchart in the documents:

| Finding | Severity | Meaning | Fix |
|---|---|---|---|
| `missing-node-path` | error | a box names or maps a path that doesn't exist | correct the path in the label or the `%% id: path` line |
| `reversed-edge` | warning | the arrow points against the import (B imports A, the arrow says A → B) | flip it, unless the arrow means data flow; then say so in its label |
| `unverified-edge` | warning | no import connects the two boxes | remove the arrow, or label the runtime link it stands for (HTTP, queue, event, injection) |
| note | info | a core module (used by several others) appears in no diagram | consider adding it; it is probably part of the big picture |

Arrows to boxes that aren't source code (a database, a user, a config file) are not checked.

**Syntax.** The HTML edition draws every diagram, and shows the Mermaid error message under any diagram that fails, so building it is the quickest syntax check. Alternatively, if Node.js is available and the user agrees to the download, the Mermaid CLI renders every block and fails on a syntax error:

```
npx -y @mermaid-js/mermaid-cli -i DETAILED_EXPLANATION.md -o rendered/DETAILED_EXPLANATION.md
```

It downloads a headless browser the first time. Without either, re-read each diagram against the pitfalls above. Most errors are unquoted labels with parentheses.
