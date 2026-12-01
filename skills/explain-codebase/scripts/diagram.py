"""Draw architecture and flow diagrams that read like a draw.io page or an Excalidraw sketch.

A diagram is a small JSON spec: lanes (the stages, in order), boxes with a plain-English title,
a one-line role and the code they stand for, and arrows with a short label (and, for a flow, a
step number). This script lays the spec out (lanes left to right or top to bottom, boxes ordered
to keep arrows from crossing, labels kept apart) and writes:

- ``<name>.svg``: embed it in the Markdown (``![...](diagrams/<name>.svg)``); GitHub shows it,
  and the HTML edition makes it interactive (point at a box to light up its relations, click it
  to open its code);
- ``<name>.excalidraw`` and ``<name>.drawio``: open them in Excalidraw or diagrams.net to edit.

usage:
  python diagram.py init <repo> [-o SPEC] [--max-nodes 9] [--focus PATH] [--depth N]
      a starter spec drawn from the imports, to rename, regroup and relabel by hand
  python diagram.py render SPEC... [--style clean|sketch] [--formats svg excalidraw drawio]
      lay out and draw each spec beside it (name.diagram.json -> name.svg, ...)
  python diagram.py check SPEC-OR-FOLDER... --repo <repo> [--strict]
      every box's path exists (and its line); every arrow between code matches an import,
      or is marked "runtime" (HTTP, queue, event, injection)

The spec (JSON):
  {"title": "...", "caption": "...", "direction": "auto|right|down", "labels": "always|hover",
   "style": "clean|sketch", "arrows": "data|calls", "order": "auto|given",
   "lanes": [{"id": "ingest", "title": "Ingest", "note": "optional"}],
   "nodes": [{"id": "loader", "title": "CSV loader", "text": "reads the uploaded files",
              "lane": "ingest", "kind": "component|store|external|actor|ui|queue|document",
              "path": "src/data/loader.py:40",
              "color": "blue|green|orange|purple|yellow|red|grey"}],
   "edges": [{"from": "loader", "to": "model", "label": "rows", "step": 1, "runtime": false}],
   "notes": ["optional footnotes"]}
"""

from __future__ import annotations

import argparse
import html
import io
import itertools
import json
import logging
import math
import random
import re
import sys
import zlib
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from check_refs import Severity
from code_graph import (
    auto_depth,
    build_graph,
    covers,
    depends,
    edge_label,
    fan,
    line_in_file,
    module_graph,
    select_nodes,
    snapshot,
)

logger = logging.getLogger(__name__)

Point = tuple[float, float]
Cubic = tuple[Point, Point, Point, Point]
Style = Literal["clean", "sketch"]

GENERATOR = "explain-codebase diagram.py"
SPEC_SUFFIX = ".diagram.json"
KINDS = ("component", "store", "external", "actor", "ui", "queue", "document")
# draw.io's standard fill and border pairs: soft enough for text, distinct enough for lanes.
COLORS = {
    "blue": ("#dae8fc", "#6c8ebf"),
    "green": ("#d5e8d4", "#82b366"),
    "orange": ("#ffe6cc", "#d79b00"),
    "purple": ("#e1d5e7", "#9673a6"),
    "yellow": ("#fff2cc", "#d6b656"),
    "red": ("#f8cecc", "#b85450"),
    "grey": ("#f5f5f5", "#666666"),
}
LANE_COLORS = ("blue", "green", "orange", "purple", "yellow", "red")
FONTS: dict[Style, str] = {
    "clean": "Inter, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif",
    "sketch": "'Segoe Print', 'Bradley Hand', 'Comic Sans MS', 'Chalkboard SE', cursive",
}
CHAR_EM: dict[Style, float] = {"clean": 0.53, "sketch": 0.6}  # average glyph width, in ems
INK: dict[Style, str] = {"clean": "#1f2328", "sketch": "#1e1e1e"}
MUTED = "#57606a"
EDGE_INK: dict[Style, str] = {"clean": "#57606a", "sketch": "#1e1e1e"}
PAPER: dict[Style, str] = {"clean": "#ffffff", "sketch": "#fffdf7"}
STEP_FILL = "#1f6feb"

TITLE_SIZE = 14.5
TEXT_SIZE = 12.5
LABEL_SIZE = 12.0
HEAD_SIZE = 18.0
TITLE_LINE = 18.0
TEXT_LINE = 16.0
LABEL_LINE = 15.0
BOX_MIN_W = 150.0
BOX_MAX_W = 220.0
PAD_X = 14.0
PAD_Y = 12.0
MAX_TEXT_LINES = 3
LABEL_MAX_W = 140.0
LABEL_PAD = 7.0
BADGE_R = 9.5
MARGIN = 24.0
LANE_PAD = 16.0
LANE_HEAD = 30.0
LANE_NOTE = 16.0  # room under a lane's boxes for its note
LANE_SEP = 14.0
CROSS_GAP = {True: 28.0, False: 40.0}  # between boxes in a lane (horizontal layout, vertical)
FLOW_GAP_MIN = {True: 64.0, False: 52.0}  # between lanes along the flow
BRACKET = 46.0  # how far an arrow between two boxes in one lane bulges out
MAX_RIGHTWARD_LANES = 4  # "auto" lays more lanes than this top to bottom, to stay readable
ORDER_PASSES = 8
MAX_TIERS = 4  # lanes in a map drawn from imports: entry points, two middle layers, foundation
MAX_ALWAYS_LABELS = 10  # past this many arrows, a drawn-from-imports map labels on hover
ALIGN_PASSES = 4
CORNER_STEPS = 6


class SpecError(ValueError):
    """The spec is malformed; the message says what to fix."""


# ── The spec ─────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Lane:
    id: str
    title: str
    note: str = ""


@dataclass(frozen=True, slots=True)
class Node:
    id: str
    title: str
    text: str = ""
    lane: str = ""
    kind: str = "component"
    path: str = ""
    color: str = ""


@dataclass(frozen=True, slots=True)
class Edge:
    source: str
    target: str
    label: str = ""
    step: int | None = None
    runtime: bool = False
    via: str = ""  # who hands this over, when no import connects the two ends


@dataclass(frozen=True, slots=True)
class Spec:
    name: str
    title: str
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...] = ()
    lanes: tuple[Lane, ...] = ()
    caption: str = ""
    direction: str = "auto"
    labels: str = "always"
    style: Style = "clean"
    notes: tuple[str, ...] = ()
    arrows: str = "data"  # "data": arrows follow what flows; "calls": caller/importer to callee
    order: str = "auto"  # "auto": reorder boxes in a lane to untangle arrows; "given": keep order


ID = re.compile(r"^[A-Za-z][\w-]*$")


def _text(raw: Mapping[str, Any], key: str, where: str, default: str = "") -> str:
    value = raw.get(key, default)
    if not isinstance(value, str):
        raise SpecError(f"{where}: '{key}' must be text")
    return value.strip()


def _choice(raw: Mapping[str, Any], key: str, options: Sequence[str], where: str) -> str:
    value = _text(raw, key, where, options[0]) or options[0]
    if value not in options:
        raise SpecError(f"{where}: '{key}' must be one of {', '.join(options)}, not {value!r}")
    return value


def _objects(data: Any, key: str) -> list[Mapping[str, Any]]:
    items = data.get(key) or []
    if not isinstance(items, list):
        raise SpecError(f"'{key}' must be a list")
    for i, item in enumerate(items):
        if not isinstance(item, Mapping):
            raise SpecError(f"{key}[{i}] must be an object")
    return items


def _ident(raw: Mapping[str, Any], where: str) -> str:
    ident = _text(raw, "id", where)
    if not ID.match(ident):
        raise SpecError(
            f"{where}: id {ident!r} must start with a letter (then letters, digits, _, -)"
        )
    return ident


def _parse_lanes(data: Mapping[str, Any]) -> list[Lane]:
    lanes = []
    for i, raw in enumerate(_objects(data, "lanes")):
        where = f"lanes[{i}]"
        lane_id = _ident(raw, where)
        lanes.append(
            Lane(lane_id, _text(raw, "title", where) or lane_id, _text(raw, "note", where))
        )
    if len({lane.id for lane in lanes}) != len(lanes):
        raise SpecError("two lanes share an id")
    return lanes


def _parse_nodes(data: Mapping[str, Any], lane_ids: Sequence[str]) -> list[Node]:
    raw_nodes = _objects(data, "nodes")
    if not raw_nodes:
        raise SpecError("'nodes' must be a non-empty list")
    nodes = []
    for i, raw in enumerate(raw_nodes):
        where = f"nodes[{i}]"
        node_id = _ident(raw, where)
        lane = _text(raw, "lane", where)
        if lane_ids and lane not in lane_ids:
            raise SpecError(
                f"{where} ({node_id}): lane {lane!r} is not one of {', '.join(lane_ids)}"
                if lane
                else f"{where} ({node_id}): every box needs a lane when the spec has lanes"
            )
        color = _text(raw, "color", where)
        if color and color not in COLORS:
            raise SpecError(f"{where}: color must be one of {', '.join(COLORS)}")
        path = _text(raw, "path", where).replace("\\", "/").removeprefix("./")
        title = _text(raw, "title", where) or node_id
        kind = _choice(raw, "kind", KINDS, where)
        nodes.append(Node(node_id, title, _text(raw, "text", where), lane, kind, path, color))
    if len({n.id for n in nodes}) != len(nodes):
        raise SpecError("two boxes share an id")
    return nodes


def _parse_edges(data: Mapping[str, Any], known: Sequence[str]) -> list[Edge]:
    edges = []
    for i, raw in enumerate(_objects(data, "edges")):
        where = f"edges[{i}]"
        source, target = _text(raw, "from", where), _text(raw, "to", where)
        for end in (source, target):
            if end not in known:
                raise SpecError(f"{where}: no box with id {end!r}")
        step = raw.get("step")
        if step is not None and (not isinstance(step, int) or isinstance(step, bool) or step < 1):
            raise SpecError(f"{where}: step must be a whole number from 1")
        runtime = raw.get("runtime", raw.get("dashed", False))
        if not isinstance(runtime, bool):
            raise SpecError(f"{where}: runtime must be true or false")
        label, via = _text(raw, "label", where), _text(raw, "via", where)
        edges.append(Edge(source, target, label, step, runtime, via))
    return edges


def parse_spec(data: Any, name: str = "diagram") -> Spec:
    """Check and read a spec. Raises SpecError naming the first problem."""
    if not isinstance(data, Mapping):
        raise SpecError("the spec must be a JSON object")
    lanes = _parse_lanes(data)
    nodes = _parse_nodes(data, [lane.id for lane in lanes])
    edges = _parse_edges(data, [n.id for n in nodes])
    notes = data.get("notes") or []
    if not isinstance(notes, list) or not all(isinstance(n, str) for n in notes):
        raise SpecError("'notes' must be a list of text")
    style = _choice(data, "style", ("clean", "sketch"), "spec")
    return Spec(
        name=name,
        title=_text(data, "title", "spec"),
        nodes=tuple(nodes),
        edges=tuple(edges),
        lanes=tuple(lanes),
        caption=_text(data, "caption", "spec"),
        direction=_choice(data, "direction", ("auto", "right", "down"), "spec"),
        labels=_choice(data, "labels", ("always", "hover"), "spec"),
        style="sketch" if style == "sketch" else "clean",
        notes=tuple(n.strip() for n in notes if n.strip()),
        arrows=_choice(data, "arrows", ("data", "calls"), "spec"),
        order=_choice(data, "order", ("auto", "given"), "spec"),
    )


def load_spec(path: Path) -> Spec:
    """Read a spec file. Raises SpecError (also for invalid JSON) or OSError."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SpecError(f"not valid JSON: {exc}") from exc
    return parse_spec(data, spec_name(path))


def spec_name(path: Path) -> str:
    name = path.name
    for suffix in (SPEC_SUFFIX, ".json"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return path.stem


# ── Measuring text ───────────────────────────────────────────────────────────────────────────

NARROW = frozenset("iljtfrI.,:;'|!()[]{} /")
WIDE = frozenset("mwMW@%")


def text_width(text: str, size: float, style: Style, *, bold: bool = False) -> float:
    """Approximate rendered width; good enough to size boxes without a font engine."""
    em = CHAR_EM[style] * (1.08 if bold else 1.0)
    units = sum(
        0.55 if c in NARROW else 1.45 if c in WIDE else 1.15 if c.isupper() else 1.0 for c in text
    )
    return units * size * em


def _pieces(word: str) -> list[str]:
    """A long word split after path separators, so ``server/services/search.py`` wraps sensibly."""
    return [p for p in re.split(r"(?<=[/_.\-])", word) if p]


def wrap(
    text: str, size: float, style: Style, max_width: float, *, bold: bool = False
) -> list[str]:
    """Greedy word wrap by estimated width; overlong words break after ``/ _ . -``."""
    tokens: list[tuple[str, str]] = []  # (piece, what joins it to the piece before)
    for word in text.split():
        if text_width(word, size, style, bold=bold) <= max_width:
            tokens.append((word, " "))
        else:
            tokens += [(p, " " if k == 0 else "") for k, p in enumerate(_pieces(word))]
    lines: list[str] = []
    for piece, glue in tokens:
        candidate = f"{lines[-1]}{glue}{piece}" if lines else piece
        if lines and text_width(candidate, size, style, bold=bold) <= max_width:
            lines[-1] = candidate
        else:
            lines.append(piece)
    return lines or [""]


def clip(lines: list[str], limit: int) -> list[str]:
    if len(lines) <= limit:
        return lines
    return [*lines[: limit - 1], lines[limit - 1].rstrip(".,; ") + "…"]


# ── Layout ───────────────────────────────────────────────────────────────────────────────────


@dataclass(slots=True)
class Box:
    node: Node
    layer: int
    w: float
    h: float
    title_lines: list[str]
    text_lines: list[str]
    fill: str
    stroke: str
    x: float = 0.0
    y: float = 0.0


@dataclass(slots=True)
class LaneBox:
    lane: Lane
    x: float
    y: float
    w: float
    h: float
    color: str


@dataclass(slots=True)
class Wire:
    edge: Edge
    index: int
    segments: list[Cubic]
    label_lines: list[str]
    label_w: float
    label_h: float
    label_at: Point = (0.0, 0.0)


@dataclass(slots=True)
class Layout:
    spec: Spec
    style: Style
    horizontal: bool
    width: float
    height: float
    boxes: dict[str, Box]
    lanes: list[LaneBox]
    wires: list[Wire]
    legend: list[str] = field(default_factory=list)
    footer_y: float = 0.0


def longest_path_layers(ids: Sequence[str], edges: Iterable[tuple[str, str]]) -> dict[str, int]:
    """Layer per node so arrows point forward: sources first, each node after its sources.

    Arrows that close a loop are ignored for layering (found by a depth-first search in the
    order given), so cycles don't stretch the drawing.
    """
    adjacency: dict[str, list[str]] = defaultdict(list)
    for a, b in edges:
        if a != b:
            adjacency[a].append(b)
    state: dict[str, int] = {}  # 1 visiting, 2 done
    forward: list[tuple[str, str]] = []
    for root in ids:
        if root in state:
            continue
        stack: list[tuple[str, Iterable[str]]] = [(root, iter(adjacency[root]))]
        state[root] = 1
        while stack:
            node, children = stack[-1]
            child = next(iter(children), None)
            if child is None:
                state[node] = 2
                stack.pop()
                continue
            if state.get(child) == 1:
                continue  # a back edge: closes a cycle
            forward.append((node, child))
            if child not in state:
                state[child] = 1
                stack.append((child, iter(adjacency[child])))
    layer = dict.fromkeys(ids, 0)
    for _ in ids:  # relax; at most one pass per node
        changed = False
        for a, b in forward:
            if layer[b] < layer[a] + 1:
                layer[b] = layer[a] + 1
                changed = True
        if not changed:
            break
    return layer


def _neighbours(spec: Spec) -> dict[str, list[str]]:
    found: dict[str, list[str]] = defaultdict(list)
    for e in spec.edges:
        if e.source != e.target:
            found[e.source].append(e.target)
            found[e.target].append(e.source)
    return found


def order_layers(columns: list[list[str]], neighbours: Mapping[str, Sequence[str]]) -> None:
    """Reorder each lane's boxes towards the average position of what they connect to
    (the barycentre heuristic), which removes most crossings. Stable for ties."""
    where = {n: (i, k) for i, column in enumerate(columns) for k, n in enumerate(column)}

    def centred(n: str) -> float:
        i, k = where[n]
        return k - (len(columns[i]) - 1) / 2

    for sweep in range(ORDER_PASSES):
        indexes = range(len(columns)) if sweep % 2 == 0 else reversed(range(len(columns)))
        for i in indexes:
            column = columns[i]
            keys = {}
            for k, n in enumerate(column):
                others = [centred(m) for m in neighbours.get(n, ()) if where[m][0] != i]
                keys[n] = (sum(others) / len(others) if others else centred(n), k)
            column.sort(key=lambda n: keys[n])
            for k, n in enumerate(column):
                where[n] = (i, k)


def _measure(node: Node, style: Style, fill: str, stroke: str, layer: int) -> Box:
    inner = BOX_MAX_W - 2 * PAD_X
    extra_w = 26.0 if node.kind == "actor" else 0.0
    titles = clip(wrap(node.title, TITLE_SIZE, style, inner - extra_w, bold=True), 2)
    texts = (
        clip(wrap(node.text, TEXT_SIZE, style, inner - extra_w), MAX_TEXT_LINES)
        if node.text
        else []
    )
    widest = max(
        [text_width(t, TITLE_SIZE, style, bold=True) for t in titles]
        + [text_width(t, TEXT_SIZE, style) for t in texts]
    )
    w = min(BOX_MAX_W, max(BOX_MIN_W, widest + 2 * PAD_X + extra_w))
    h = 2 * PAD_Y + len(titles) * TITLE_LINE + (4 + len(texts) * TEXT_LINE if texts else 0)
    h += {"store": 18.0, "ui": 12.0, "document": 6.0}.get(node.kind, 0.0)
    return Box(node, layer, w, max(h, 48.0), titles, texts, fill, stroke)


def _label(edge: Edge, style: Style) -> tuple[list[str], float, float]:
    lines = clip(wrap(edge.label, LABEL_SIZE, style, LABEL_MAX_W), 2) if edge.label else []
    badge = 2 * BADGE_R + (4 if lines else 0) if edge.step else 0.0
    if not lines and not badge:
        return [], 0.0, 0.0
    text_w = max((text_width(t, LABEL_SIZE, style) for t in lines), default=0.0)
    w = badge + text_w + (2 * LABEL_PAD if lines else 0)
    h = max(len(lines) * LABEL_LINE + 2 * 4, 2 * BADGE_R + 2 if edge.step else 0)
    return lines, w, h


def resolve_direction(spec: Spec) -> bool:
    """True for left to right, False for top to bottom."""
    if spec.direction != "auto":
        return spec.direction == "right"
    count = (
        len(spec.lanes)
        if spec.lanes
        else 1
        + max(
            longest_path_layers(
                [n.id for n in spec.nodes], [(e.source, e.target) for e in spec.edges]
            ).values()
        )
    )
    return count <= MAX_RIGHTWARD_LANES


def _bezier(c: Cubic, t: float) -> Point:
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = c
    a, b, cc, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t**2, t**3
    return (a * x0 + b * x1 + cc * x2 + d * x3, a * y0 + b * y1 + cc * y2 + d * y3)


def _line(p: Point, q: Point) -> Cubic:
    return (
        p,
        (p[0] + (q[0] - p[0]) / 3, p[1] + (q[1] - p[1]) / 3),
        (p[0] + 2 * (q[0] - p[0]) / 3, p[1] + 2 * (q[1] - p[1]) / 3),
        q,
    )


def _curve_u(p: Point, q: Point) -> Cubic:
    """A curve leaving and arriving along the flow axis (u is the first coordinate)."""
    d = (q[0] - p[0]) / 2
    return (p, (p[0] + d, p[1]), (q[0] - d, q[1]), q)


def _curve_v(p: Point, q: Point) -> Cubic:
    d = (q[1] - p[1]) / 2
    return (p, (p[0], p[1] + d), (q[0], q[1] - d), q)


class _Planner:
    """Works out a layout in flow coordinates: ``u`` along the flow (lane after lane) and
    ``v`` across it (box after box in a lane). ``to_xy`` turns them into x and y."""

    def __init__(self, spec: Spec, style: Style) -> None:
        self.spec, self.style = spec, style
        self.horizontal = resolve_direction(spec)
        ids = [n.id for n in spec.nodes]
        if spec.lanes:
            lane_index = {lane.id: i for i, lane in enumerate(spec.lanes)}
            self.layer_of = {n.id: lane_index[n.lane] for n in spec.nodes}
            self.n_layers = len(spec.lanes)
        else:
            self.layer_of = longest_path_layers(ids, [(e.source, e.target) for e in spec.edges])
            self.n_layers = max(self.layer_of.values()) + 1
        self.boxes: dict[str, Box] = {}
        for n in spec.nodes:
            layer = self.layer_of[n.id]
            color = n.color or (LANE_COLORS[layer % len(LANE_COLORS)] if spec.lanes else "blue")
            self.boxes[n.id] = _measure(n, style, *COLORS[color], layer)
        self.columns: list[list[str]] = [[] for _ in range(self.n_layers)]
        for n in spec.nodes:
            self.columns[self.layer_of[n.id]].append(n.id)
        self.neighbours = _neighbours(spec)
        if spec.order == "auto":
            order_layers(self.columns, self.neighbours)
        self.hover = spec.labels == "hover"
        self.labels = {i: _label(e, style) for i, e in enumerate(spec.edges)}
        self.note_room = LANE_NOTE if any(lane.note for lane in spec.lanes) else 0.0
        self.title_block = (HEAD_SIZE + 14 if spec.title else 0) + (18 if spec.caption else 0)
        self.v_gap = CROSS_GAP[self.horizontal]
        self.col_u: list[float] = []
        self.u_start: list[float] = []
        self.pos_u: dict[str, float] = {}
        self.pos_v: dict[str, float] = {}
        self.v0 = self.v_end = 0.0

    def du(self, n: str) -> float:
        b = self.boxes[n]
        return b.w if self.horizontal else b.h

    def dv(self, n: str) -> float:
        b = self.boxes[n]
        return b.h if self.horizontal else b.w

    def to_xy(self, p: Point) -> Point:
        return p if self.horizontal else (p[1], p[0])

    def gap_of(self, e: Edge) -> int | None:
        """The gap between lanes that an arrow's label sits in (None within one lane)."""
        a, b = self.layer_of[e.source], self.layer_of[e.target]
        return None if a == b else (a if b > a else a - 1)

    # Placing boxes

    def place_along(self) -> None:
        """Lane widths along the flow, then gaps between lanes wide enough for labels."""
        spec, horizontal = self.spec, self.horizontal
        self.col_u = [max((self.du(n) for n in c), default=BOX_MIN_W) for c in self.columns]
        if spec.lanes and horizontal:
            for i, lane in enumerate(spec.lanes):
                need = text_width(lane.title.upper(), 12, self.style, bold=True) + 24
                self.col_u[i] = max(self.col_u[i], need - 2 * LANE_PAD)
        lane_room = 2 * LANE_PAD + LANE_SEP + (0 if horizontal else LANE_HEAD + self.note_room)
        base = lane_room if spec.lanes else 0.0
        gaps = [max(FLOW_GAP_MIN[horizontal], base)] * max(0, self.n_layers - 1)
        for i, e in enumerate(spec.edges):
            _lines, w, h = self.labels[i]
            gap = self.gap_of(e)
            if self.hover or gap is None or not (w or h):
                continue
            extra = base - 2 * LANE_PAD if spec.lanes else 0
            gaps[gap] = max(gaps[gap], (w if horizontal else h) + 2 * 14 + extra)
        u = MARGIN + (LANE_PAD + (0 if horizontal else LANE_HEAD) if spec.lanes else 0)
        u += 0 if horizontal else self.title_block
        self.u_start = [u]
        for i in range(1, self.n_layers):
            self.u_start.append(self.u_start[-1] + self.col_u[i - 1] + gaps[i - 1])
        self.pos_u = {
            n: self.u_start[self.layer_of[n]] + (self.col_u[self.layer_of[n]] - self.du(n)) / 2
            for n in self.boxes
        }

    def place_across(self) -> None:
        """Stack each lane's boxes, then nudge them towards what they connect to."""
        pos_v = self.pos_v
        totals = [
            sum(self.dv(n) for n in c) + self.v_gap * max(0, len(c) - 1) for c in self.columns
        ]
        tallest = max(totals, default=0.0)
        for column, total in zip(self.columns, totals, strict=True):
            v = (tallest - total) / 2
            for n in column:
                pos_v[n] = v
                v += self.dv(n) + self.v_gap
        for sweep in range(ALIGN_PASSES):
            indexes = range(self.n_layers) if sweep % 2 == 0 else reversed(range(self.n_layers))
            for i in indexes:
                if self.columns[i]:
                    self._align(i)
        v_min = min(pos_v.values())
        lanes = self.spec.lanes
        self.v0 = MARGIN + (LANE_PAD + (LANE_HEAD if self.horizontal else 0) if lanes else 0)
        self.v0 += self.title_block if self.horizontal else 0
        for n in pos_v:
            pos_v[n] += self.v0 - v_min
        self.v_end = max(pos_v[n] + self.dv(n) for n in self.boxes)
        for n, b in self.boxes.items():
            b.x, b.y = self.to_xy((self.pos_u[n], pos_v[n]))

    def _align(self, i: int) -> None:
        """Move lane ``i``'s boxes towards the middle of their neighbours, keeping their order
        and spacing: each box is pushed down by the one above, then the lane is re-centred."""
        column, pos_v = self.columns[i], self.pos_v
        desired = {}
        for n in column:
            others = [
                pos_v[m] + self.dv(m) / 2
                for m in self.neighbours.get(n, ())
                if self.layer_of[m] != i
            ]
            centre = sum(others) / len(others) if others else pos_v[n] + self.dv(n) / 2
            desired[n] = centre - self.dv(n) / 2
        floor = -math.inf
        placed: dict[str, float] = {}
        for n in column:
            placed[n] = max(desired[n], floor)
            floor = placed[n] + self.dv(n) + self.v_gap
        shift = sum(desired[n] - placed[n] for n in column) / len(column)
        for n in column:
            pos_v[n] = placed[n] + shift

    def lanes(self) -> list[LaneBox]:
        out = []
        for i, lane in enumerate(self.spec.lanes):
            if self.horizontal:
                x, w = self.u_start[i] - LANE_PAD, self.col_u[i] + 2 * LANE_PAD
                y = self.v0 - LANE_PAD - LANE_HEAD
                h = self.v_end - self.v0 + 2 * LANE_PAD + LANE_HEAD + self.note_room
            else:
                y = self.u_start[i] - LANE_PAD - LANE_HEAD
                h = self.col_u[i] + 2 * LANE_PAD + LANE_HEAD + self.note_room
                x, w = self.v0 - LANE_PAD, self.v_end - self.v0 + 2 * LANE_PAD
            color = COLORS[LANE_COLORS[i % len(LANE_COLORS)]][1]
            out.append(LaneBox(lane, x, y, w, h, color))
        return out

    # Routing arrows

    def sides(self, e: Edge) -> tuple[str, str]:
        """Which side an arrow leaves and enters: the lane-facing ends ("start", "end"), or,
        between neighbours in one lane, the facing edges ("after", "before")."""
        a, b = self.layer_of[e.source], self.layer_of[e.target]
        if b > a:
            return "end", "start"
        if b < a:
            return "start", "end"
        column = self.columns[a]
        i, j = column.index(e.source), column.index(e.target)
        if abs(i - j) == 1:
            return ("after", "before") if i < j else ("before", "after")
        return "end", "end"

    def ports(self) -> dict[tuple[int, int], Point]:
        """Where each arrow touches its boxes, spread out when several share a side."""
        users: dict[tuple[str, str], list[tuple[float, int, int]]] = defaultdict(list)
        for i, e in enumerate(self.spec.edges):
            if e.source == e.target:
                continue
            for end, (box, side), other in (
                (0, (e.source, self.sides(e)[0]), e.target),
                (1, (e.target, self.sides(e)[1]), e.source),
            ):
                along = side in ("start", "end")
                key = self.pos_v[other] + self.dv(other) / 2 if along else self.pos_u[other]
                users[(box, side)].append((key, i, end))
        port: dict[tuple[int, int], Point] = {}
        for (n, side), items in users.items():
            items.sort()
            for k, (_key, i, end) in enumerate(items):
                frac = 0.15 + 0.7 * (k + 1) / (len(items) + 1)
                if side in ("start", "end"):
                    u = self.pos_u[n] + (self.du(n) if side == "end" else 0.0)
                    port[(i, end)] = (u, self.pos_v[n] + self.dv(n) * frac)
                else:
                    v = self.pos_v[n] + (self.dv(n) if side == "after" else 0.0)
                    port[(i, end)] = (self.pos_u[n] + self.du(n) * frac, v)
        return port

    def free_v(self, layer: int, v: float) -> float:
        """A v inside lane ``layer`` that doesn't run through a box, as near ``v`` as possible."""
        spans = sorted(
            (self.pos_v[n] - 8, self.pos_v[n] + self.dv(n) + 8) for n in self.columns[layer]
        )
        hit = next((s for s in spans if s[0] < v < s[1]), None)
        if hit is None:
            return v
        above, below = hit[0] - self.v_gap / 2 + 8, hit[1] + self.v_gap / 2 - 8
        return above if v - above <= below - v else below

    def route(self, i: int, e: Edge, port: Mapping[tuple[int, int], Point]) -> Wire:
        lines, lw, lh = self.labels[i]
        wire = Wire(e, i, [], lines, lw, lh)
        if e.source == e.target:  # a loop on one box: a small arc off its end side
            u, v, d = (
                self.pos_u[e.source] + self.du(e.source),
                self.pos_v[e.source],
                self.dv(e.source),
            )
            top, bottom = (u, v + d * 0.3), (u, v + d * 0.7)
            wire.segments = [(top, (u + 40, top[1] - 10), (u + 40, bottom[1] + 10), bottom)]
            wire.label_at = (u + 30 + lw / 2, v + d / 2)
            return wire
        s_side, t_side = self.sides(e)
        p0, p1 = port[(i, 0)], port[(i, 1)]
        a, b = self.layer_of[e.source], self.layer_of[e.target]
        if s_side in ("after", "before"):
            seg = _curve_v(p0, p1) if abs(p0[0] - p1[0]) > 1 else _line(p0, p1)
            mid = _bezier(seg, 0.5)
            wire.segments, wire.label_at = [seg], (mid[0] + lw / 2 + 10, mid[1])
            return wire
        if s_side == t_side:  # two boxes apart in one lane: bulge out past the lane
            edge_u = self.u_start[a] + self.col_u[a] + BRACKET
            wire.segments = [(p0, (edge_u, p0[1]), (edge_u, p1[1]), p1)]
            wire.label_at = _bezier(wire.segments[0], 0.5)
            return wire
        step = 1 if b > a else -1
        points = [p0]
        for layer in range(a + step, b, step):
            frac = (self.u_start[layer] - p0[0]) / ((p1[0] - p0[0]) or 1)
            v = self.free_v(layer, p0[1] + (p1[1] - p0[1]) * frac)
            near, far = self.u_start[layer], self.u_start[layer] + self.col_u[layer]
            points += [(near, v), (far, v)] if step > 0 else [(far, v), (near, v)]
        points.append(p1)
        for k, (p, q) in enumerate(itertools.pairwise(points)):
            inside = k % 2 == 1 and len(points) > 2  # straight through a lane it crosses
            wire.segments.append(_line(p, q) if inside else _curve_u(p, q))
        wire.label_at = _bezier(wire.segments[0], 0.5)
        return wire

    def spread_labels(self, wires: Sequence[Wire]) -> None:
        """Push labels sharing a gap apart across the flow, then re-centre them as a group."""
        groups: dict[int | None, list[Wire]] = defaultdict(list)
        for w in wires:
            if w.label_w:
                groups[self.gap_of(w.edge)].append(w)
        for members in groups.values():
            members.sort(key=lambda w: w.label_at[1])
            extent = [w.label_h if self.horizontal else w.label_w for w in members]
            original = [w.label_at[1] for w in members]
            placed = list(original)
            for k in range(1, len(members)):
                least = placed[k - 1] + (extent[k - 1] + extent[k]) / 2 + 4
                placed[k] = max(placed[k], least)
            shift = sum(o - p for o, p in zip(original, placed, strict=True)) / len(members)
            for w, p in zip(members, placed, strict=True):
                w.label_at = (w.label_at[0], p + shift)


def _legend(spec: Spec) -> list[str]:
    """Legend entries worth showing: line styles only when both are used, steps when numbered."""
    runtime = [e.runtime for e in spec.edges]
    entries = ["solid", "runtime"] if any(runtime) and not all(runtime) else []
    entries += ["runtime"] if runtime and all(runtime) else []
    return entries + (["step"] if any(e.step for e in spec.edges) else [])


def layout(spec: Spec, style: Style | None = None) -> Layout:
    """Place lanes, boxes, arrows and labels. Coordinates are worked out along the flow (u)
    and across it (v), then turned into x and y for the chosen direction."""
    style = style or spec.style
    plan = _Planner(spec, style)
    plan.place_along()
    plan.place_across()
    lanes = plan.lanes()
    port = plan.ports()
    wires = [plan.route(i, e, port) for i, e in enumerate(spec.edges)]
    if not plan.hover:  # hover labels stay on their arrows; the page spreads the few it shows
        plan.spread_labels(wires)
    for w in wires:
        w.segments = [
            (plan.to_xy(s[0]), plan.to_xy(s[1]), plan.to_xy(s[2]), plan.to_xy(s[3]))
            for s in w.segments
        ]
        w.label_at = plan.to_xy(w.label_at)
    boxes = plan.boxes
    legend = _legend(spec)
    extents = [_wire_extent(w) for w in wires]
    right = max(
        [b.x + b.w for b in boxes.values()]
        + [ln.x + ln.w for ln in lanes]
        + [x for x, _ in extents]
    )
    bottom = max(
        [b.y + b.h for b in boxes.values()]
        + [ln.y + ln.h for ln in lanes]
        + [y for _, y in extents]
    )
    footer = bottom + 18
    extra = (22 if legend else 0) + 17 * len(spec.notes)
    title_w = text_width(spec.title, HEAD_SIZE, style, bold=True) + 2 * MARGIN
    width = math.ceil(max(right + MARGIN, title_w))
    return Layout(
        spec,
        style,
        plan.horizontal,
        width,
        math.ceil(footer + extra + MARGIN - 8),
        boxes,
        lanes,
        wires,
        legend,
        footer,
    )


def _wire_extent(w: Wire) -> Point:
    xs = [p[0] for seg in w.segments for p in seg] + [w.label_at[0] + w.label_w / 2]
    ys = [p[1] for seg in w.segments for p in seg] + [w.label_at[1] + w.label_h / 2]
    return max(xs), max(ys)


# ── Shapes ───────────────────────────────────────────────────────────────────────────────────


def _arc(centre: Point, radii: Point, a0: float, a1: float, steps: int) -> list[Point]:
    (cx, cy), (rx, ry) = centre, radii
    return [
        (
            cx + rx * math.cos(a0 + (a1 - a0) * k / steps),
            cy + ry * math.sin(a0 + (a1 - a0) * k / steps),
        )
        for k in range(steps + 1)
    ]


def rounded_rect(x: float, y: float, w: float, h: float, r: float = 10.0) -> list[Point]:
    r = min(r, w / 2, h / 2)
    pi = math.pi
    return (
        _arc((x + w - r, y + r), (r, r), -pi / 2, 0, CORNER_STEPS)
        + _arc((x + w - r, y + h - r), (r, r), 0, pi / 2, CORNER_STEPS)
        + _arc((x + r, y + h - r), (r, r), pi / 2, pi, CORNER_STEPS)
        + _arc((x + r, y + r), (r, r), pi, 3 * pi / 2, CORNER_STEPS)
    )


def outlines(b: Box) -> tuple[list[Point], list[list[Point]]]:
    """A box's filled outline, and the extra strokes that make its kind recognisable."""
    x, y, w, h = b.x, b.y, b.w, b.h
    kind = b.node.kind
    if kind == "store":  # a cylinder: body with a rounded bottom, and the rim of its lid
        ry, cx = 9.0, x + w / 2
        bottom = _arc((cx, y + h - ry), (w / 2, ry), math.pi, 0, 16)  # left to right, below
        lid = _arc((cx, y + ry), (w / 2, ry), 0, -math.pi, 16)  # right to left, above
        return [(x, y + ry), *bottom, (x + w, y + ry), *lid], [
            _arc((cx, y + ry), (w / 2, ry), math.pi, 0, 16)
        ]
    if kind == "document":
        fold = 14.0
        outline = [(x, y), (x + w - fold, y), (x + w, y + fold), (x + w, y + h), (x, y + h)]
        return outline, [[(x + w - fold, y), (x + w - fold, y + fold), (x + w, y + fold)]]
    outline = rounded_rect(x, y, w, h)
    extras: list[list[Point]] = []
    if kind == "ui":
        extras.append([(x + 1, y + 16), (x + w - 1, y + 16)])
        extras += [_arc((x + 12 + 8 * k, y + 8), (2.2, 2.2), 0, 2 * math.pi, 8) for k in range(3)]
    elif kind == "queue":
        extras += [[(x + w - 10 - 6 * k, y + 8), (x + w - 10 - 6 * k, y + h - 8)] for k in range(3)]
    elif kind == "actor":
        cx, cy = x + 20, y + h / 2
        extras.append(_arc((cx, cy - 7), (5, 5), 0, 2 * math.pi, 12))
        extras.append(_arc((cx, cy + 10), (9, 8), math.pi, 2 * math.pi, 10))
    return outline, extras


def _content_left(b: Box) -> float:
    return b.x + (26.0 if b.node.kind == "actor" else 0.0)


def _text_top(b: Box) -> float:
    lines_h = len(b.title_lines) * TITLE_LINE + (
        4 + len(b.text_lines) * TEXT_LINE if b.text_lines else 0
    )
    offset = {"store": 18.0, "ui": 14.0}.get(b.node.kind, 0.0)
    return b.y + offset + (b.h - offset - lines_h) / 2


# ── SVG ──────────────────────────────────────────────────────────────────────────────────────


def _f(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def _d_poly(points: Sequence[Point], closed: bool) -> str:
    d = "M" + " L".join(f"{_f(x)} {_f(y)}" for x, y in points)
    return d + (" Z" if closed else "")


def _d_smooth(points: Sequence[Point], closed: bool) -> str:
    """Catmull-Rom through the points, as cubic Béziers: hand-drawn wobble without kinks."""
    pts = list(points)
    pts = [pts[-1], *pts, pts[0], pts[1]] if closed else [pts[0], *pts, pts[-1]]
    d = f"M{_f(pts[1][0])} {_f(pts[1][1])}"
    for k in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[k - 1], pts[k], pts[k + 1], pts[k + 2]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f" C{_f(c1[0])} {_f(c1[1])} {_f(c2[0])} {_f(c2[1])} {_f(p2[0])} {_f(p2[1])}"
    return d + (" Z" if closed else "")


def _d_cubics(segments: Sequence[Cubic]) -> str:
    d = f"M{_f(segments[0][0][0])} {_f(segments[0][0][1])}"
    for _p, c1, c2, q in segments:
        d += f" C{_f(c1[0])} {_f(c1[1])} {_f(c2[0])} {_f(c2[1])} {_f(q[0])} {_f(q[1])}"
    return d


def _resample(points: Sequence[Point], closed: bool, spacing: float = 28.0) -> list[Point]:
    """Points at most ``spacing`` apart, so long straight sides can wobble."""
    out: list[Point] = []
    pairs = list(zip(points, [*points[1:], points[0]] if closed else points[1:], strict=False))
    for (x0, y0), (x1, y1) in pairs:
        steps = max(1, int(math.hypot(x1 - x0, y1 - y0) // spacing))
        out += [(x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps) for k in range(steps)]
    if not closed:
        out.append(points[-1])
    return out


def _wobble(points: Sequence[Point], rng: random.Random, amount: float) -> list[Point]:
    return [(x + rng.uniform(-amount, amount), y + rng.uniform(-amount, amount)) for x, y in points]


def _rng(*parts: object) -> random.Random:
    return random.Random(zlib.crc32("|".join(map(str, parts)).encode()))


def _stroke_paths(
    points: Sequence[Point],
    closed: bool,
    style: Style,
    seed: str,
    attrs: str,
    *,
    wobble: float = 1.3,
) -> list[str]:
    """One crisp path (clean), or two wobbly passes over it (sketch, like a pen drawn twice)."""
    if style == "clean":
        return [f'<path d="{_d_poly(points, closed)}" {attrs}/>']
    rng = _rng(seed)
    base = _resample(points, closed)
    first = _d_smooth(_wobble(base, rng, wobble), closed)
    second = _d_smooth(_wobble(base, rng, wobble), closed)
    return [f'<path d="{first}" {attrs}/>', f'<path d="{second}" {attrs} opacity="0.75"/>']


def _arrowhead(seg: Cubic, style: Style, ink: str, seed: str) -> str:
    tip = seg[3]
    back = next(
        (p for p in (seg[2], seg[1], seg[0]) if math.hypot(p[0] - tip[0], p[1] - tip[1]) > 0.5),
        seg[0],
    )
    angle = math.atan2(tip[1] - back[1], tip[0] - back[0])
    size, spread = 11.0, 0.42
    left = (tip[0] - size * math.cos(angle - spread), tip[1] - size * math.sin(angle - spread))
    right = (tip[0] - size * math.cos(angle + spread), tip[1] - size * math.sin(angle + spread))
    if style == "clean":
        points = " ".join(f"{_f(x)},{_f(y)}" for x, y in (left, tip, right))
        return f'<polygon points="{points}" fill="{ink}"/>'
    attrs = f'fill="none" stroke="{ink}" stroke-width="1.6" stroke-linecap="round"'
    return "".join(
        _stroke_paths([left, tip, right], False, style, seed + "head", attrs, wobble=0.6)
    )


def _sample(segments: Sequence[Cubic], per: int = 10) -> list[Point]:
    pts = [segments[0][0]]
    for seg in segments:
        pts += [_bezier(seg, k / per) for k in range(1, per + 1)]
    return pts


def _text_el(
    at: Point,
    text: str,
    size: float,
    fill: str,
    *,
    bold: bool = False,
    anchor: str = "middle",
    extra: str = "",
) -> str:
    weight = ' font-weight="700"' if bold else ""
    return (
        f'<text x="{_f(at[0])}" y="{_f(at[1])}" font-size="{_f(size)}"{weight} fill="{fill}" '
        f'text-anchor="{anchor}"{extra}>{html.escape(text)}</text>'
    )


def describe(spec: Spec) -> str:
    """A plain-text account of the diagram, for screen readers and search."""
    titles = {n.id: n.title for n in spec.nodes}
    parts = [f"{n.title}: {n.text}" if n.text else n.title for n in spec.nodes]
    arrows = [
        (f"step {e.step}: " if e.step else "")
        + f"{titles[e.source]} to {titles[e.target]}"
        + (f" ({e.label})" if e.label else "")
        for e in spec.edges
    ]
    return "Boxes: " + "; ".join(parts) + ". Arrows: " + "; ".join(arrows) + "."


def _svg_head(lay: Layout, uid: str) -> list[str]:
    spec, style = lay.spec, lay.style
    classes = f"xd xd-{style}" + (" xd-hover-labels" if spec.labels == "hover" else "")
    size = f'viewBox="0 0 {_f(lay.width)} {_f(lay.height)}" width="{_f(lay.width)}" '
    size += f'height="{_f(lay.height)}"'
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" {size} class="{classes}" '
        f'data-generator="{GENERATOR}" role="img" aria-labelledby="{uid}-t {uid}-d" '
        f'font-family="{html.escape(FONTS[style], quote=True)}">',
        f'<title id="{uid}-t">{html.escape(spec.title or spec.name)}</title>',
        f'<desc id="{uid}-d">{html.escape(describe(spec))}</desc>',
        f'<defs><filter id="{uid}-shadow" x="-10%" y="-10%" width="120%" height="140%">'
        '<feDropShadow dx="0" dy="1.5" stdDeviation="1.6" flood-color="#000" '
        'flood-opacity="0.13"/></filter></defs>',
    ]
    if spec.labels == "hover":
        # Too many arrows to label at once: labels show for the arrows of the box in focus.
        out.append(f"<style>#{uid}-labels .xd-label:not(.hi){{opacity:0}}</style>")
    out.append(f'<rect class="xd-paper" width="100%" height="100%" rx="14" fill="{PAPER[style]}"/>')
    ink = INK[style]
    if spec.title:
        top = (MARGIN, MARGIN + HEAD_SIZE - 2)
        out.append(_text_el(top, spec.title, HEAD_SIZE, ink, bold=True, anchor="start"))
    if spec.caption:
        under = (MARGIN, MARGIN + HEAD_SIZE + 17)
        out.append(_text_el(under, spec.caption, TEXT_SIZE, MUTED, anchor="start"))
    return out


def _svg_lanes(lay: Layout, uid: str) -> list[str]:
    out = []
    for k, ln in enumerate(lay.lanes):
        out.append(f'<g class="xd-lane" data-lane="{html.escape(ln.lane.id, quote=True)}">')
        attrs = 'fill="#f6f7f9" stroke="#d8dce2" stroke-width="1.2"'
        outline = rounded_rect(ln.x, ln.y, ln.w, ln.h, 14)
        out += _stroke_paths(outline, True, lay.style, f"{uid}lane{k}", attrs, wobble=1.0)
        if lay.style == "clean":  # a coloured bar along the top, like a draw.io swimlane
            out.append(
                f'<rect x="{_f(ln.x + 14)}" y="{_f(ln.y)}" width="{_f(ln.w - 28)}" '
                f'height="3.5" rx="1.75" fill="{ln.color}"/>'
            )
        title = ln.lane.title.upper()
        spacing = ' letter-spacing="0.6"'
        out.append(
            _text_el(
                (ln.x + 14, ln.y + 21),
                title,
                12,
                ln.color,
                bold=True,
                anchor="start",
                extra=spacing,
            )
        )
        if ln.lane.note:
            note = clip(wrap(ln.lane.note, 11, lay.style, ln.w - 28), 1)[0]
            out.append(_text_el((ln.x + 14, ln.y + ln.h - 9), note, 11, MUTED, anchor="start"))
        out.append("</g>")
    return out


def _svg_edges(lay: Layout, uid: str) -> list[str]:
    out = []
    ink = EDGE_INK[lay.style]
    for w in lay.wires:
        e = w.edge
        dash = ' stroke-dasharray="7 5"' if e.runtime else ""
        attrs = f'fill="none" stroke="{ink}" stroke-width="1.7"{dash} stroke-linecap="round"'
        out.append(
            f'<g class="xd-edge" data-i="{w.index}" data-from="{e.source}" data-to="{e.target}">'
        )
        if lay.style == "clean":
            out.append(f'<path d="{_d_cubics(w.segments)}" {attrs}/>')
        else:
            seed = f"{uid}e{w.index}"
            out += _stroke_paths(_sample(w.segments), False, lay.style, seed, attrs, wobble=0.9)
        out.append(_arrowhead(w.segments[-1], lay.style, ink, f"{uid}e{w.index}"))
        out.append("</g>")
    return out


def _svg_box(b: Box, style: Style, uid: str) -> list[str]:
    n = b.node
    ink = INK[style]
    path_attr = f' data-path="{html.escape(n.path, quote=True)}"' if n.path else ""
    out = [f'<g class="xd-node" data-id="{n.id}" data-kind="{n.kind}"{path_attr}>']
    if n.path:
        out.append(f"<title>{html.escape(n.path)}</title>")
    outline, extras = outlines(b)
    dash = ' stroke-dasharray="6 4"' if n.kind == "external" else ""
    if style == "clean":
        shadow = f' filter="url(#{uid}-shadow)"'
        out.append(
            f'<path class="xd-shape" d="{_d_poly(outline, True)}" fill="{b.fill}" '
            f'stroke="{b.stroke}" stroke-width="1.6"{dash}{shadow}/>'
        )
    else:
        rough_fill = _wobble(_resample(outline, True), _rng(uid, n.id, "fill"), 1.2)
        out.append(f'<path d="{_d_smooth(rough_fill, True)}" fill="{b.fill}" stroke="none"/>')
        attrs = f'class="xd-shape" fill="none" stroke="{ink}" stroke-width="1.5"{dash}'
        out += _stroke_paths(outline, True, style, f"{uid}{n.id}", attrs, wobble=1.4)
    for k, extra in enumerate(extras):
        ends = math.hypot(extra[0][0] - extra[-1][0], extra[0][1] - extra[-1][1])
        attrs = f'fill="none" stroke="{b.stroke if style == "clean" else ink}" stroke-width="1.4"'
        seed = f"{uid}{n.id}x{k}"
        out += _stroke_paths(extra, len(extra) > 4 and ends < 1, style, seed, attrs, wobble=0.8)
    cx = (_content_left(b) + b.x + b.w) / 2
    y = _text_top(b)
    for line in b.title_lines:
        y += TITLE_LINE
        out.append(_text_el((cx, y - 4.5), line, TITLE_SIZE, ink, bold=True))
    if b.text_lines:
        y += 4
        for line in b.text_lines:
            y += TEXT_LINE
            out.append(_text_el((cx, y - 4), line, TEXT_SIZE, "#4b5563"))
    out.append("</g>")
    return out


def _svg_labels(lay: Layout, uid: str) -> list[str]:
    out = [f'<g id="{uid}-labels">']
    for w in lay.wires:
        if not (w.label_w or w.label_h):
            continue
        e = w.edge
        x, y = w.label_at
        left = x - w.label_w / 2
        out.append(
            f'<g class="xd-label" data-i="{w.index}" data-from="{e.source}" data-to="{e.target}">'
        )
        out.append(
            f'<rect x="{_f(left)}" y="{_f(y - w.label_h / 2)}" width="{_f(w.label_w)}" '
            f'height="{_f(w.label_h)}" rx="{_f(min(9.0, w.label_h / 2))}" '
            f'fill="{PAPER[lay.style]}" fill-opacity="0.94"/>'
        )
        text_x = left + LABEL_PAD
        if e.step:
            bx = left + BADGE_R + (1 if w.label_lines else 0)
            out.append(f'<circle cx="{_f(bx)}" cy="{_f(y)}" r="{_f(BADGE_R)}" fill="{STEP_FILL}"/>')
            out.append(_text_el((bx, y + 4), str(e.step), 11.5, "#ffffff", bold=True))
            text_x = left + 2 * BADGE_R + 5
        top = y - (len(w.label_lines) * LABEL_LINE) / 2
        for k, line in enumerate(w.label_lines):
            at = (text_x, top + (k + 1) * LABEL_LINE - 3.5)
            out.append(_text_el(at, line, LABEL_SIZE, "#24292f", anchor="start"))
        out.append("</g>")
    out.append("</g>")
    return out


LEGEND_WORDS = {
    "solid": ("", "calls or imports"),
    "runtime": (' stroke-dasharray="7 5"', "runtime link (HTTP, queue, event, injection)"),
}


def _svg_footer(lay: Layout) -> list[str]:
    out = []
    y = lay.footer_y
    x = MARGIN
    for key in lay.legend:
        if key == "step":
            words = "order of the steps"
            out.append(f'<circle cx="{_f(x + 9)}" cy="{_f(y + 6)}" r="8" fill="{STEP_FILL}"/>')
            out.append(_text_el((x + 9, y + 10), "1", 10.5, "#ffffff", bold=True))
            out.append(_text_el((x + 24, y + 10), words, 11.5, MUTED, anchor="start"))
            x += 24 + text_width(words, 11.5, lay.style) + 26
            continue
        dash, words = LEGEND_WORDS[key]
        out.append(
            f'<path d="M{_f(x)} {_f(y + 6)} L{_f(x + 30)} {_f(y + 6)}" '
            f'stroke="{EDGE_INK[lay.style]}" stroke-width="1.7"{dash}/>'
        )
        out.append(_text_el((x + 38, y + 10), words, 11.5, MUTED, anchor="start"))
        x += 38 + text_width(words, 11.5, lay.style) + 26
    y += 22 if lay.legend else 0
    for note in lay.spec.notes:
        out.append(_text_el((MARGIN, y + 10), note, 11.5, MUTED, anchor="start"))
        y += 17
    return out


def render_svg(lay: Layout, uid: str | None = None) -> str:
    """The laid-out diagram as a standalone SVG (no scripts, no external fonts)."""
    uid = re.sub(r"[^A-Za-z0-9_-]+", "-", uid or lay.spec.name) or "diagram"
    out = _svg_head(lay, uid) + _svg_lanes(lay, uid) + _svg_edges(lay, uid)
    for b in lay.boxes.values():
        out += _svg_box(b, lay.style, uid)
    out += _svg_labels(lay, uid) + _svg_footer(lay) + ["</svg>"]
    return "\n".join(out) + "\n"


# ── Excalidraw and draw.io ───────────────────────────────────────────────────────────────────


def _excalidraw_base(
    kind: str, ident: str, rect: tuple[float, float, float, float], style: Style
) -> dict[str, Any]:
    x, y, w, h = rect
    seed = zlib.crc32(ident.encode()) % 2_000_000_000
    return {
        "id": ident,
        "type": kind,
        "x": round(x, 1),
        "y": round(y, 1),
        "width": round(w, 1),
        "height": round(h, 1),
        "angle": 0,
        "strokeColor": "#1e1e1e",
        "backgroundColor": "transparent",
        "fillStyle": "solid",
        "strokeWidth": 2,
        "strokeStyle": "solid",
        "roughness": 1 if style == "sketch" else 0,
        "opacity": 100,
        "groupIds": [],
        "frameId": None,
        "roundness": None,
        "seed": seed,
        "version": 1,
        "versionNonce": seed + 1,
        "isDeleted": False,
        "boundElements": None,
        "updated": 1,
        "link": None,
        "locked": False,
    }


def _excalidraw_text(
    ident: str,
    text: str,
    at: Point,
    size: float,
    style: Style,
    *,
    container: str | None = None,
    color: str = "#1e1e1e",
) -> dict[str, Any]:
    x, y = at
    lines = text.split("\n")
    w = max(text_width(t, size, style) for t in lines)
    el = _excalidraw_base("text", ident, (x, y, w, len(lines) * size * 1.25), style)
    el.update(
        {
            "strokeColor": color,
            "text": text,
            "originalText": text,
            "fontSize": size,
            "fontFamily": 1 if style == "sketch" else 2,
            "textAlign": "center" if container else "left",
            "verticalAlign": "middle" if container else "top",
            "containerId": container,
            "lineHeight": 1.25,
            "autoResize": True,
        }
    )
    return el


def render_excalidraw(lay: Layout) -> dict[str, Any]:
    """The diagram as an Excalidraw scene: boxes with bound text, arrows bound to boxes."""
    style = lay.style
    elements: list[dict[str, Any]] = []
    if lay.spec.title:
        elements.append(_excalidraw_text("title", lay.spec.title, (MARGIN, MARGIN), 24, style))
    for k, ln in enumerate(lay.lanes):
        rect = _excalidraw_base("rectangle", f"lane-{ln.lane.id}", (ln.x, ln.y, ln.w, ln.h), style)
        rect.update(
            {
                "backgroundColor": "#f6f7f9",
                "strokeColor": "#ced4da",
                "strokeWidth": 1,
                "roundness": {"type": 3},
            }
        )
        elements.append(rect)
        elements.append(
            _excalidraw_text(
                f"lane-title-{k}", ln.lane.title, (ln.x + 14, ln.y + 8), 16, style, color=ln.color
            )
        )
    bound: dict[str, list[dict[str, str]]] = defaultdict(list)
    arrows = []
    for w in lay.wires:
        e = w.edge
        ident = f"edge-{w.index}"
        pts = [w.segments[0][0]] + [_bezier(seg, t) for seg in w.segments for t in (0.5, 1.0)]
        x0, y0 = pts[0]
        rel = [[round(px - x0, 1), round(py - y0, 1)] for px, py in pts]
        xs, ys = [p[0] for p in rel], [p[1] for p in rel]
        arrow = _excalidraw_base(
            "arrow", ident, (x0, y0, max(xs) - min(xs), max(ys) - min(ys)), style
        )
        arrow.update(
            {
                "strokeColor": "#495057",
                "strokeStyle": "dashed" if e.runtime else "solid",
                "roundness": {"type": 2},
                "points": rel,
                "lastCommittedPoint": None,
                "startBinding": {"elementId": f"node-{e.source}", "focus": 0, "gap": 4},
                "endBinding": {"elementId": f"node-{e.target}", "focus": 0, "gap": 4},
                "startArrowhead": None,
                "endArrowhead": "arrow",
                "elbowed": False,
            }
        )
        bound[f"node-{e.source}"].append({"id": ident, "type": "arrow"})
        bound[f"node-{e.target}"].append({"id": ident, "type": "arrow"})
        text = (f"{e.step}. " if e.step else "") + e.label
        if text:
            arrow["boundElements"] = [{"id": f"{ident}-label", "type": "text"}]
            lx, ly = w.label_at
            arrows.append(
                _excalidraw_text(f"{ident}-label", text, (lx, ly), 14, style, container=ident)
            )
        arrows.insert(0, arrow)
    for b in lay.boxes.values():
        n = b.node
        ident = f"node-{n.id}"
        kind = "ellipse" if n.kind == "store" else "rectangle"
        box = _excalidraw_base(kind, ident, (b.x, b.y, b.w, b.h), style)
        box.update(
            {
                "backgroundColor": b.fill,
                "strokeColor": b.stroke if style == "clean" else "#1e1e1e",
                "strokeStyle": "dashed" if n.kind == "external" else "solid",
                "roundness": {"type": 3} if kind == "rectangle" else {"type": 2},
                "link": n.path or None,
            }
        )
        text = n.title + (f"\n{n.text}" if n.text else "")
        box["boundElements"] = [{"id": f"{ident}-text", "type": "text"}, *bound.get(ident, [])]
        elements.append(box)
        elements.append(
            _excalidraw_text(f"{ident}-text", text, (b.x + 8, b.y + 8), 16, style, container=ident)
        )
    elements += arrows
    return {
        "type": "excalidraw",
        "version": 2,
        "source": "https://github.com/SameerSunkada/explain-codebase",
        "elements": elements,
        "appState": {"viewBackgroundColor": PAPER[style], "gridSize": None},
        "files": {},
    }


DRAWIO_SHAPES = {
    "component": "rounded=1;arcSize=12;",
    "store": "shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=9;",
    "external": "rounded=1;arcSize=12;dashed=1;",
    "actor": "rounded=1;arcSize=12;",
    "ui": "rounded=1;arcSize=8;",
    "queue": "shape=process;backgroundOutline=1;",
    "document": "shape=document;boundedLbl=1;size=0.12;",
}


DRAWIO_SKETCH = "sketch=1;curveFitting=1;jiggle=2;fontFamily=Architects Daughter;"
DRAWIO_EDGE = (
    "edgeStyle=orthogonalEdgeStyle;rounded=1;curved=1;orthogonalLoop=1;html=1;endArrow=block;"
    "endFill=1;strokeColor=#57606a;strokeWidth=1.5;fontSize=11;labelBackgroundColor=#ffffff;"
)
DRAWIO_LANE = (
    "rounded=1;arcSize=4;whiteSpace=wrap;html=1;fillColor=#f6f7f9;strokeColor=#d8dce2;"
    "verticalAlign=top;align=left;spacingLeft=12;spacingTop=4;fontStyle=1;"
)


def _attr(text: str) -> str:
    return html.escape(text, quote=True)


def _vertex(
    ident: str, value: str, style: str, rect: tuple[float, float, float, float], extra: str = ""
) -> str:
    x, y, w, h = rect
    return (
        f'<mxCell id="{_attr(ident)}" value="{_attr(value)}" style="{style}"{extra} vertex="1" '
        f'parent="1"><mxGeometry x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}" '
        'as="geometry"/></mxCell>'
    )


def render_drawio(lay: Layout) -> str:
    """The diagram as an uncompressed draw.io (diagrams.net) file."""
    sketch = DRAWIO_SKETCH if lay.style == "sketch" else ""
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    if lay.spec.title:
        width = max(200, text_width(lay.spec.title, 18, lay.style, bold=True) + 20)
        style = f"text;html=1;fontSize=18;fontStyle=1;align=left;{sketch}"
        cells.append(_vertex("title", lay.spec.title, style, (MARGIN, MARGIN - 6, width, 28)))
    for ln in lay.lanes:
        style = f"{DRAWIO_LANE}fontColor={ln.color};{sketch}"
        rect = (ln.x, ln.y, ln.w, ln.h)
        cells.append(_vertex(f"lane-{ln.lane.id}", ln.lane.title.upper(), style, rect))
    for b in lay.boxes.values():
        n = b.node
        value = f"<b>{html.escape(n.title)}</b>"
        if n.text:
            value += (
                f'<br><font style="font-size: 11px" color="#4b5563">{html.escape(n.text)}</font>'
            )
        style = (
            f"{DRAWIO_SHAPES[n.kind]}whiteSpace=wrap;html=1;fillColor={b.fill};"
            f"strokeColor={b.stroke};fontSize=13;{sketch}"
        )
        tooltip = f' tooltip="{_attr(n.path)}"' if n.path else ""
        cells.append(_vertex(f"node-{n.id}", value, style, (b.x, b.y, b.w, b.h), tooltip))
    for w in lay.wires:
        e = w.edge
        label = (f"{e.step}. " if e.step else "") + e.label
        style = DRAWIO_EDGE + ("dashed=1;" if e.runtime else "") + sketch
        cells.append(
            f'<mxCell id="edge-{w.index}" value="{_attr(label)}" style="{style}" edge="1" '
            f'parent="1" source="node-{e.source}" target="node-{e.target}">'
            '<mxGeometry relative="1" as="geometry"/></mxCell>'
        )
    diagram = (
        f'<diagram id="{_attr(lay.spec.name)}" name="{_attr(lay.spec.title or lay.spec.name)}">'
    )
    return (
        f'<mxfile host="explain-codebase" type="device">{diagram}'
        '<mxGraphModel grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" '
        'fold="1" page="0" pageScale="1" math="0" shadow="0"><root>'
        + "".join(cells)
        + "</root></mxGraphModel></diagram></mxfile>\n"
    )


def write_outputs(
    spec: Spec, base: Path, style: Style | None, formats: Sequence[str]
) -> list[Path]:
    """Lay out once, write each format beside ``base``; returns the files written."""
    lay = layout(spec, style)
    base.parent.mkdir(parents=True, exist_ok=True)
    written = []
    for fmt in formats:
        if fmt == "svg":
            target, text = base.with_suffix(".svg"), render_svg(lay)
        elif fmt == "excalidraw":
            target, text = (
                base.with_suffix(".excalidraw"),
                json.dumps(render_excalidraw(lay), indent=1) + "\n",
            )
        else:
            target, text = base.with_suffix(".drawio"), render_drawio(lay)
        target.write_text(text, encoding="utf-8")
        written.append(target)
    return written


# ── A starter spec from the imports ──────────────────────────────────────────────────────────


def tiers(
    ids: Sequence[str], edges: Sequence[tuple[str, str]], limit: int = MAX_TIERS
) -> dict[str, int]:
    """Lanes for an import map: entry points first, the foundation last, the rest spread
    between by how far along the longest chain through them they sit (at most ``limit``)."""
    depth = longest_path_layers(ids, edges)
    height = longest_path_layers(ids, [(b, a) for a, b in edges])
    count = min(limit, max(depth.values(), default=0) + 1)
    if count <= 1:
        return dict.fromkeys(ids, 0)
    placed = {}
    for n in ids:
        span = depth[n] + height[n]
        placed[n] = round((depth[n] / span if span else 0.5) * (count - 1))
    used = sorted(set(placed.values()))
    return {n: used.index(t) for n, t in placed.items()}


def _slug(module: str, taken: set[str]) -> str:
    base = "m_" + (re.sub(r"[^A-Za-z0-9]+", "_", module).strip("_") or "root")
    slug, k = base, 2
    while slug in taken:
        slug, k = f"{base}_{k}", k + 1
    taken.add(slug)
    return slug


def starter_spec(
    repo: Path, *, max_nodes: int = 9, focus: str | None = None, depth: int | None = None
) -> dict[str, Any]:
    """A spec drawn from the import graph: modules in lanes by layer (entry points first,
    the shared foundation last), arrows labelled with what is imported. Titles are the real
    module names, so it is honest as it stands; rename, merge and relabel it for a reader."""
    graph = build_graph(repo)
    mg = module_graph(graph, depth or auto_depth(graph))
    chosen, centre, hidden = select_nodes(mg, max_nodes, focus)
    kept = set(chosen)
    edges = [
        e
        for e in mg.edges
        if e.source in kept
        and e.target in kept
        and (not centre or e.source in centre or e.target in centre)
    ]
    layers = tiers(sorted(kept), [(e.source, e.target) for e in edges])
    count = max(layers.values(), default=0) + 1
    fan_in, _fan_out = fan(mg)
    imported = {e.target for e in edges}
    taken: set[str] = set()
    ids = {m: _slug(m, taken) for m in sorted(kept)}
    lanes = []
    for i in range(count):
        members = [m for m in kept if layers[m] == i]
        if i == 0 and not any(m in imported for m in members):
            title, note = "Entry points", "nothing here imports them"
        elif i == count - 1 and count > 1:
            title, note = "Foundation", "used by the lanes before it"
        else:
            title, note = ("Top layer" if i == 0 else f"Layer {i + 1}"), "uses the lanes after it"
        lanes.append({"id": f"layer{i + 1}", "title": title, "note": note})
    nodes = []
    for m in sorted(kept, key=lambda m: (layers[m], -fan_in[m], m)):
        folder = (repo / m).is_dir()
        facts = (
            [m]
            + ([f"{mg.sizes[m]} files"] if mg.sizes.get(m, 0) > 1 else [])
            + ([f"used by {fan_in[m]}"] if fan_in[m] else [])
        )
        nodes.append(
            {
                "id": ids[m],
                "title": PurePosixPath(m).name + ("/" if folder else ""),
                "text": " · ".join(facts),
                "lane": f"layer{layers[m] + 1}",
                "path": m,
            }
        )
    commit = snapshot(repo)
    hidden_note = (
        [f"{hidden} less-connected modules left out (raise --max-nodes)"] if hidden else []
    )
    return {
        "title": f"{repo.name}: modules and what they import",
        "caption": "Drawn from the imports"
        + (f" at {commit[:7]}" if commit else "")
        + "; arrows point from importer to imported.",
        "direction": "auto",
        "labels": "always" if len(edges) <= MAX_ALWAYS_LABELS else "hover",
        "arrows": "calls",
        "lanes": lanes,
        "nodes": nodes,
        "edges": [
            {"from": ids[e.source], "to": ids[e.target], "label": edge_label(e)} for e in edges
        ],
        "notes": hidden_note,
    }


# ── Checking specs against the code ──────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Finding:
    severity: Severity
    spec: Path
    kind: str
    detail: str


def split_path(path: str) -> tuple[str, int | None]:
    match = re.match(r"^(.*?)(?::(\d+)(?:-\d+)?)?$", path)
    assert match is not None  # the pattern matches any text
    return match.group(1).rstrip("/"), int(match.group(2)) if match.group(2) else None


def check_spec(
    spec: Spec, source: Path, repo: Path, files: Sequence[str], imports_of: Any
) -> list[Finding]:
    """Box paths exist (with their lines); arrows between code match imports unless runtime."""
    findings: list[Finding] = []
    paths: dict[str, str] = {}
    for n in spec.nodes:
        if not n.path:
            continue
        path, line = split_path(n.path)
        if not (repo / path).exists():
            findings.append(Finding(Severity.ERROR, source, "missing-path", f"{n.id}: {n.path}"))
            continue
        if line is not None and not line_in_file(repo / path, line):
            findings.append(
                Finding(Severity.ERROR, source, "bad-line", f"{n.id}: {path} has no line {line}")
            )
            continue
        paths[n.id] = path
    for e in spec.edges:
        a, b = paths.get(e.source), paths.get(e.target)
        if e.runtime or e.via or not a or not b or a == b:
            continue
        if not any(covers(a, f) for f in files) or not any(covers(b, f) for f in files):
            continue
        if imports_of(a, b) or (spec.arrows == "data" and imports_of(b, a)):
            continue
        if imports_of(b, a):
            detail = f"{e.source} → {e.target}: the import goes the other way ({b} imports {a})"
            findings.append(Finding(Severity.WARNING, source, "reversed-edge", detail))
        else:
            detail = (
                f"{e.source} → {e.target}: no import connects {a} and {b}. If something else "
                'hands it over, name it with "via"; if it is a runtime link (HTTP, queue, event, '
                'injection), add "runtime": true'
            )
            findings.append(Finding(Severity.WARNING, source, "unverified-edge", detail))
    return findings


def spec_files(targets: Sequence[Path]) -> list[Path]:
    found: list[Path] = []
    for t in targets:
        found += sorted(t.rglob(f"*{SPEC_SUFFIX}")) if t.is_dir() else [t]
    return found


# ── Command line ─────────────────────────────────────────────────────────────────────────────


def _run_init(args: argparse.Namespace) -> int:
    repo: Path = args.repo.resolve()
    if not repo.is_dir():
        sys.stderr.write(f"error: not a directory: {repo}\n")
        return 2
    spec = starter_spec(repo, max_nodes=args.max_nodes, focus=args.focus, depth=args.depth)
    text = json.dumps(spec, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        sys.stdout.write(f"wrote {args.out}\n")
    else:
        sys.stdout.write(text)
    return 0


def _run_render(args: argparse.Namespace) -> int:
    status = 0
    for path in args.specs:
        try:
            spec = load_spec(path)
        except (SpecError, OSError) as exc:
            sys.stderr.write(f"error: {path}: {exc}\n")
            status = 1
            continue
        written = write_outputs(spec, path.with_name(spec.name), args.style, args.formats)
        sys.stdout.write(f"{path}: wrote {', '.join(p.name for p in written)}\n")
    return status


def _run_check(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    graph = build_graph(repo)
    findings: list[Finding] = []
    specs = spec_files(args.targets)
    for path in specs:
        try:
            spec = load_spec(path)
        except (SpecError, OSError) as exc:
            findings.append(Finding(Severity.ERROR, path, "bad-spec", str(exc)))
            continue
        findings += check_spec(spec, path, repo, graph.files, lambda a, b: depends(graph, a, b))
    for f in sorted(findings, key=lambda f: (f.severity is not Severity.ERROR, str(f.spec))):
        sys.stdout.write(f"{f.severity:<8} {f.spec.as_posix()}  {f.kind}: {f.detail}\n")
    errors = sum(f.severity is Severity.ERROR for f in findings)
    warnings = len(findings) - errors
    sys.stdout.write(f"diagram specs: {len(specs)} checked, {errors} errors, {warnings} warnings\n")
    return 1 if errors or (args.strict and findings) else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Draw readable architecture and flow diagrams.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_init = sub.add_parser("init", help="a starter spec from the imports")
    p_init.add_argument("repo", type=Path)
    p_init.add_argument("-o", "--out", type=Path, help="spec file to write (default: print it)")
    p_init.add_argument("--max-nodes", type=int, default=9)
    p_init.add_argument("--focus", help="a module and its direct relations")
    p_init.add_argument("--depth", type=int, help="path parts per module (default: automatic)")
    p_render = sub.add_parser("render", help="draw specs as SVG, Excalidraw and draw.io")
    p_render.add_argument("specs", type=Path, nargs="+")
    p_render.add_argument("--style", choices=("clean", "sketch"), help="override the spec's style")
    formats = ("svg", "excalidraw", "drawio")
    p_render.add_argument("--formats", nargs="+", choices=formats, default=list(formats))
    p_check = sub.add_parser("check", help="check specs against the code")
    p_check.add_argument("targets", type=Path, nargs="+", help="spec files, or folders to search")
    p_check.add_argument("--repo", type=Path, required=True)
    p_check.add_argument("--strict", action="store_true", help="exit with 1 on warnings too")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    run = {"init": _run_init, "render": _run_render, "check": _run_check}[args.command]
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
