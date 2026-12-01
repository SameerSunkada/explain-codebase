from __future__ import annotations

import copy
import json
import textwrap
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest

import diagram
from check_refs import Severity
from code_graph import build_graph, depends
from diagram import (
    SpecError,
    check_spec,
    layout,
    longest_path_layers,
    parse_spec,
    render_drawio,
    render_excalidraw,
    render_svg,
    starter_spec,
    tiers,
    wrap,
)

SVG = "{http://www.w3.org/2000/svg}"

SPEC: dict[str, Any] = {
    "title": "How a request is handled",
    "caption": "From the command line to the database.",
    "lanes": [
        {"id": "in", "title": "Inputs", "note": "what arrives"},
        {"id": "work", "title": "Work"},
        {"id": "out", "title": "Outputs"},
    ],
    "nodes": [
        {"id": "cli", "title": "Command line", "text": "parses flags", "lane": "in",
         "kind": "actor", "path": "src/app/cli.py:1"},
        {"id": "cfg", "title": "Config", "lane": "in", "kind": "document",
         "path": "src/app/config.py"},
        {"id": "engine", "title": "Engine", "text": "runs every step in order", "lane": "work",
         "path": "src/app/core/engine.py"},
        {"id": "helpers", "title": "Helpers", "lane": "work", "kind": "ui",
         "path": "src/app/core/helpers.py"},
        {"id": "db", "title": "Database", "lane": "out", "kind": "store"},
        {"id": "api", "title": "Payments API", "lane": "out", "kind": "external"},
    ],
    "edges": [
        {"from": "cli", "to": "engine", "label": "options", "step": 1},
        {"from": "cfg", "to": "engine", "label": "settings"},
        {"from": "engine", "to": "helpers", "step": 2},
        {"from": "engine", "to": "db", "label": "rows", "runtime": True},
        {"from": "engine", "to": "api", "label": "charge the card", "runtime": True, "step": 3},
    ],
    "notes": ["Paths are relative to the repository root."],
}  # fmt: skip


def write(root: Path, relative: str, text: str = "") -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text), encoding="utf-8")


@pytest.fixture
def py_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "app"
    write(repo, "src/app/__init__.py")
    write(repo, "src/app/cli.py", "from app.core import engine\nfrom app import config\n")
    write(repo, "src/app/config.py", "SETTING = 1\n")
    write(repo, "src/app/core/__init__.py", "from .engine import run\n")
    write(repo, "src/app/core/engine.py", "from ..config import SETTING\nfrom . import helpers\n")
    write(repo, "src/app/core/helpers.py", "import os\n")
    return repo


def spec_with(**changes: Any) -> dict[str, Any]:
    data = copy.deepcopy(SPEC)
    data.update(changes)
    return data


# ── reading specs ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"nodes": []}, "non-empty"),
        ({"nodes": [{"id": "1bad"}]}, "must start with a letter"),
        ({"nodes": [{"id": "a", "lane": "nowhere"}]}, "not one of"),
        ({"nodes": [{"id": "a"}]}, "every box needs a lane"),
        ({"nodes": [{"id": "a", "lane": "in", "kind": "blob"}]}, "kind"),
        ({"nodes": [{"id": "a", "lane": "in", "color": "teal"}]}, "color"),
        ({"nodes": [{"id": "a", "lane": "in"}, {"id": "a", "lane": "in"}]}, "share an id"),
        ({"edges": [{"from": "cli", "to": "ghost"}]}, "no box with id 'ghost'"),
        ({"edges": [{"from": "cli", "to": "db", "step": 0}]}, "step"),
        ({"edges": [{"from": "cli", "to": "db", "step": True}]}, "step"),
        ({"edges": [{"from": "cli", "to": "db", "runtime": "yes"}]}, "runtime"),
        ({"direction": "sideways"}, "direction"),
        ({"notes": "one note"}, "notes"),
        ({"lanes": [{"id": "in"}, {"id": "in"}]}, "two lanes"),
    ],
)
def test_bad_specs_name_the_problem(change: dict[str, Any], message: str) -> None:
    with pytest.raises(SpecError, match=message):
        parse_spec(spec_with(**change))


def test_parse_spec_reads_everything() -> None:
    spec = parse_spec(SPEC, "request")
    assert spec.name == "request"
    assert [n.kind for n in spec.nodes] == [
        "actor",
        "document",
        "component",
        "ui",
        "store",
        "external",
    ]
    assert spec.edges[4].runtime and spec.edges[4].step == 3
    assert spec.direction == "auto" and spec.labels == "always" and spec.arrows == "data"
    with pytest.raises(SpecError, match="JSON object"):
        parse_spec([1, 2])


def test_wrap_breaks_long_paths_after_separators() -> None:
    lines = wrap("server/services/search_index_builder.py", 12.5, "clean", 120)
    assert len(lines) > 1
    assert "".join(lines) == "server/services/search_index_builder.py"
    assert all(line for line in lines)
    assert wrap("", 12, "clean", 100) == [""]


# ── layout ──────────────────────────────────────────────────────────────────────────────────


def overlaps(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def test_layout_keeps_boxes_apart_inside_their_lanes() -> None:
    lay = layout(parse_spec(SPEC))
    assert lay.horizontal
    rects = {k: (b.x, b.y, b.w, b.h) for k, b in lay.boxes.items()}
    keys = list(rects)
    for i, first in enumerate(keys):
        for second in keys[i + 1 :]:
            assert not overlaps(rects[first], rects[second]), (first, second)
    lanes = {ln.lane.id: ln for ln in lay.lanes}
    assert lanes["in"].x < lanes["work"].x < lanes["out"].x
    for box in lay.boxes.values():
        ln = lanes[box.node.lane]
        assert ln.x <= box.x and box.x + box.w <= ln.x + ln.w
        assert ln.y <= box.y and box.y + box.h <= ln.y + ln.h
        assert box.x + box.w <= lay.width and box.y + box.h <= lay.height


def test_arrows_start_and_end_on_their_boxes() -> None:
    lay = layout(parse_spec(SPEC))
    for w in lay.wires:
        start, end = w.segments[0][0], w.segments[-1][3]
        for point, node in ((start, w.edge.source), (end, w.edge.target)):
            b = lay.boxes[node]
            on_x = b.x - 0.5 <= point[0] <= b.x + b.w + 0.5
            on_y = b.y - 0.5 <= point[1] <= b.y + b.h + 0.5
            assert on_x and on_y, (w.edge, point)


def test_labels_in_one_gap_do_not_overlap() -> None:
    lay = layout(parse_spec(SPEC))
    boxes = [
        (w.label_at[0] - w.label_w / 2, w.label_at[1] - w.label_h / 2, w.label_w, w.label_h)
        for w in lay.wires
        if w.label_w
    ]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            assert not overlaps(a, b)


def test_many_lanes_run_top_to_bottom() -> None:
    lanes = [{"id": f"l{i}", "title": f"Stage {i}"} for i in range(6)]
    nodes = [{"id": f"n{i}", "title": f"Step {i}", "lane": f"l{i}"} for i in range(6)]
    edges = [{"from": f"n{i}", "to": f"n{i + 1}"} for i in range(5)]
    lay = layout(parse_spec({"lanes": lanes, "nodes": nodes, "edges": edges}))
    assert not lay.horizontal
    ys = [ln.y for ln in lay.lanes]
    assert ys == sorted(ys)
    forced = layout(
        parse_spec({"lanes": lanes, "nodes": nodes, "edges": edges, "direction": "right"})
    )
    assert forced.horizontal


def test_lanes_are_optional_and_follow_the_arrows() -> None:
    spec = parse_spec(
        {
            "nodes": [{"id": "a"}, {"id": "b"}, {"id": "c"}],
            "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}, {"from": "a", "to": "a"}],
        }
    )
    lay = layout(spec)
    assert not lay.lanes
    assert lay.boxes["a"].x < lay.boxes["b"].x < lay.boxes["c"].x


def test_longest_path_layers_ignore_the_edge_closing_a_cycle() -> None:
    layers = longest_path_layers(["a", "b", "c"], [("a", "b"), ("b", "c"), ("c", "a")])
    assert layers == {"a": 0, "b": 1, "c": 2}


def test_tiers_squeeze_a_long_chain_into_four_lanes() -> None:
    ids = [f"m{i}" for i in range(8)]
    found = tiers(ids, [(ids[i], ids[i + 1]) for i in range(7)])
    values = [found[i] for i in ids]
    assert values == sorted(values)
    assert values[0] == 0 and values[-1] == 3
    assert tiers(["x"], []) == {"x": 0}


# ── drawing ─────────────────────────────────────────────────────────────────────────────────


def test_svg_is_standalone_and_marks_boxes_and_arrows() -> None:
    svg = render_svg(layout(parse_spec(SPEC, "request")))
    root = ET.fromstring(svg)
    assert root.get("data-generator") == diagram.GENERATOR
    groups = root.iter(f"{SVG}g")
    classes = [g.get("class") for g in groups]
    assert classes.count("xd-node") == 6
    assert classes.count("xd-edge") == 5
    assert classes.count("xd-label") == 5  # three labelled, plus two bare step badges
    assert 'data-path="src/app/cli.py:1"' in svg
    assert "<script" not in svg
    assert "stroke-dasharray" in svg  # runtime arrows and the external box are dashed
    assert "order of the steps" in svg  # legend


def test_sketch_style_is_hand_drawn_and_repeatable() -> None:
    spec = parse_spec(spec_with(style="sketch"))
    first, second = render_svg(layout(spec)), render_svg(layout(spec))
    assert first == second
    assert "xd-sketch" in first and "Segoe Print" in first
    assert render_svg(layout(spec, "clean")) != first


def test_hover_labels_are_hidden_until_lit() -> None:
    svg = render_svg(layout(parse_spec(spec_with(labels="hover"), "busy")))
    assert "xd-hover-labels" in svg
    assert "#busy-labels .xd-label:not(.hi){opacity:0}" in svg


def test_excalidraw_scene_binds_text_and_arrows() -> None:
    scene = render_excalidraw(layout(parse_spec(SPEC)))
    assert scene["type"] == "excalidraw"
    elements = scene["elements"]
    ids = [e["id"] for e in elements]
    assert len(ids) == len(set(ids))
    known = set(ids)
    for e in elements:
        assert e.get("containerId") in (None, *known)
        for bound in e.get("boundElements") or []:
            assert bound["id"] in known
        if e["type"] == "arrow":
            assert e["startBinding"]["elementId"] in known
            assert e["endBinding"]["elementId"] in known
            assert e["points"][0] == [0.0, 0.0]
    assert sum(e["type"] == "arrow" for e in elements) == 5
    assert any(e["type"] == "ellipse" for e in elements)  # the store


def test_drawio_file_has_lanes_boxes_and_connected_edges() -> None:
    root = ET.fromstring(render_drawio(layout(parse_spec(SPEC))))
    cells = root.findall(".//mxCell")
    vertices = {c.get("id") for c in cells if c.get("vertex") == "1"}
    assert {"node-cli", "node-db", "lane-in", "title"} <= vertices
    edges = [c for c in cells if c.get("edge") == "1"]
    assert len(edges) == 5
    assert all(e.get("source") in vertices and e.get("target") in vertices for e in edges)
    store = next(c for c in cells if c.get("id") == "node-db")
    assert "cylinder3" in (store.get("style") or "")
    sketchy = ET.fromstring(render_drawio(layout(parse_spec(SPEC), "sketch")))
    assert "sketch=1" in (sketchy.findall(".//mxCell")[2].get("style") or "")


# ── starting from the code, checking against it ──────────────────────────────────────────────


def test_starter_spec_draws_the_imports(py_repo: Path) -> None:
    data = starter_spec(py_repo, depth=4)
    spec = parse_spec(data)
    assert spec.arrows == "calls"
    paths = {n.path for n in spec.nodes}
    assert "src/app/cli.py" in paths
    assert all((py_repo / p).exists() for p in paths)
    assert spec.lanes[0].title == "Entry points"
    assert spec.edges
    render_svg(layout(spec))  # draws without error


def test_check_spec_against_the_imports(py_repo: Path, tmp_path: Path) -> None:
    graph = build_graph(py_repo)

    def imports(a: str, b: str) -> bool:
        return depends(graph, a, b)

    source = tmp_path / "x.diagram.json"
    assert check_spec(parse_spec(SPEC), source, py_repo, graph.files, imports) == []

    data = spec_with()
    data["nodes"][2]["path"] = "src/app/core/engine.py:99"  # the file has two lines
    data["nodes"][1]["path"] = "src/app/nowhere.py"
    data["edges"].append({"from": "helpers", "to": "cli"})  # no import either way
    found = check_spec(parse_spec(data), source, py_repo, graph.files, imports)
    assert sorted((f.severity, f.kind) for f in found) == [
        (Severity.ERROR, "bad-line"),
        (Severity.ERROR, "missing-path"),
        (Severity.WARNING, "unverified-edge"),
    ]

    data["edges"][-1]["via"] = "the command line passes it"
    data["nodes"][2]["path"] = "src/app/core/engine.py:2"
    data["nodes"][1]["path"] = "src/app/config.py"
    assert check_spec(parse_spec(data), source, py_repo, graph.files, imports) == []

    calls = spec_with(arrows="calls")  # cfg -> engine: engine imports config, not the reverse
    found = check_spec(parse_spec(calls), source, py_repo, graph.files, imports)
    assert [f.kind for f in found] == ["reversed-edge"]


def test_command_line_round_trip(
    py_repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "diagrams"
    folder.mkdir()
    spec_file = folder / "modules.diagram.json"
    assert diagram.main(["init", str(py_repo), "-o", str(spec_file), "--depth", "4"]) == 0
    assert diagram.main(["render", str(spec_file), "--style", "sketch"]) == 0
    assert {p.name for p in folder.iterdir()} == {
        "modules.diagram.json",
        "modules.svg",
        "modules.excalidraw",
        "modules.drawio",
    }
    json.loads((folder / "modules.excalidraw").read_text(encoding="utf-8"))
    assert diagram.main(["check", str(folder), "--repo", str(py_repo)]) == 0
    assert "1 checked, 0 errors" in capsys.readouterr().out
    (folder / "broken.diagram.json").write_text("{nope", encoding="utf-8")
    assert diagram.main(["render", str(folder / "broken.diagram.json")]) == 1
    assert diagram.main(["check", str(folder), "--repo", str(py_repo)]) == 1
    assert "bad-spec" in capsys.readouterr().out
