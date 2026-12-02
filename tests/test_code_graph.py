from __future__ import annotations

import re
import textwrap
from pathlib import Path

import pytest

import code_graph
from check_refs import Severity
from code_graph import (
    Edge,
    Graph,
    Import,
    ModuleGraph,
    build_graph,
    common_folder,
    cycles,
    edge_label,
    js_names,
    module_graph,
    parse_flowchart,
)


def write(root: Path, relative: str, text: str = "") -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text), encoding="utf-8")


@pytest.fixture
def py_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "app"
    write(
        repo, "pyproject.toml", '[project]\nname = "app"\n[project.scripts]\napp = "app.cli:main"\n'
    )
    write(repo, "src/app/__init__.py")
    write(
        repo, "src/app/cli.py", "from app.core import engine\nfrom app import config\nimport json\n"
    )
    write(repo, "src/app/config.py", "SETTING = 1\n")
    write(repo, "src/app/core/__init__.py", "from .engine import run\n")
    write(repo, "src/app/core/engine.py", "from ..config import SETTING\nfrom . import helpers\n")
    write(repo, "src/app/core/helpers.py", "import os\n")
    write(repo, "tests/test_engine.py", "from app.core.engine import run\n")
    write(repo, "scripts/tool.py", "from sibling import thing\n")
    write(repo, "scripts/sibling.py", "thing = 1\n")
    write(repo, "src/app/broken.py", "def (:\n")
    return repo


def edges(graph: Graph) -> set[tuple[str, str, tuple[str, ...]]]:
    return {(i.source, i.target, i.names) for i in graph.imports}


def test_python_imports_resolve_absolute_relative_and_submodules(py_repo: Path) -> None:
    graph = build_graph(py_repo)
    found = edges(graph)
    assert ("src/app/cli.py", "src/app/core/engine.py", ("engine",)) in found  # submodule import
    assert ("src/app/cli.py", "src/app/config.py", ("config",)) in found
    assert ("src/app/core/__init__.py", "src/app/core/engine.py", ("run",)) in found
    assert ("src/app/core/engine.py", "src/app/config.py", ("SETTING",)) in found
    assert ("src/app/core/engine.py", "src/app/core/helpers.py", ("helpers",)) in found
    assert ("scripts/tool.py", "scripts/sibling.py", ("thing",)) in found  # script-style neighbour
    assert not any(t.endswith("json.py") or t.endswith("os.py") for _s, t, _n in found)  # stdlib


def test_tests_are_left_out_unless_asked(py_repo: Path) -> None:
    assert not any(f.startswith("tests/") for f in build_graph(py_repo).files)
    assert any(f.startswith("tests/") for f in build_graph(py_repo, include_tests=True).files)


def test_exclude_and_unparsable_files(py_repo: Path) -> None:
    graph = build_graph(py_repo, exclude=["scripts"])
    assert not any(f.startswith("scripts/") for f in graph.files)
    assert graph.skipped == {"Python (could not parse)": 1}


def test_declared_entry_points(py_repo: Path) -> None:
    assert build_graph(py_repo).entries == frozenset({"src/app/cli.py"})


def test_js_imports_with_aliases_and_index_files(tmp_path: Path) -> None:
    repo = tmp_path / "web"
    write(
        repo,
        "tsconfig.json",
        '{ // comment\n "compilerOptions": { "baseUrl": ".", "paths": { "~/*": ["src/*"], }, }, }',
    )
    write(repo, "package.json", '{"name": "web", "main": "src/main.ts"}')
    write(
        repo,
        "src/main.ts",
        'import { App, type Props } from "./ui/App";\nimport api from "~/api";\nimport "react";\n',
    )
    write(
        repo, "src/ui/App.tsx", 'export * from "../api/index.js";\nconst x = require("./util");\n'
    )
    write(repo, "src/ui/util.js", "")
    write(repo, "src/api/index.ts", "")
    found = edges(build_graph(repo))
    assert ("src/main.ts", "src/ui/App.tsx", ("App", "Props")) in found
    assert ("src/main.ts", "src/api/index.ts", ("api",)) in found
    assert ("src/ui/App.tsx", "src/api/index.ts", ()) in found
    assert ("src/ui/App.tsx", "src/ui/util.js", ()) in found
    assert build_graph(repo).entries == frozenset({"src/main.ts"})


@pytest.mark.parametrize(
    ("clause", "names"),
    [
        ("Default", ("Default",)),
        ("{ a, b as c }", ("a", "b")),
        ("* as ns", ("ns",)),
        ("Default, { type T, x }", ("T", "x", "Default")),
        (None, ()),
    ],
)
def test_js_names(clause: str | None, names: tuple[str, ...]) -> None:
    assert js_names(clause) == names


def test_go_and_java_imports(tmp_path: Path) -> None:
    repo = tmp_path / "svc"
    write(repo, "go.mod", "module example.com/svc\n\ngo 1.22\n")
    write(
        repo,
        "cmd/api/main.go",
        'package main\nimport (\n  "fmt"\n  store "example.com/svc/internal/store"\n)\n',
    )
    write(
        repo, "internal/store/store.go", 'package store\nimport "example.com/svc/internal/model"\n'
    )
    write(repo, "internal/model/model.go", "package model\n")
    write(
        repo,
        "src/main/java/com/ex/App.java",
        "package com.ex;\nimport com.ex.util.Strings;\nimport java.util.List;\n",
    )
    write(repo, "src/main/java/com/ex/util/Strings.java", "package com.ex.util;\n")
    found = {(s, t) for s, t, _n in edges(build_graph(repo))}
    assert ("cmd/api/main.go", "internal/store") in found
    assert ("internal/store/store.go", "internal/model") in found
    assert ("src/main/java/com/ex/App.java", "src/main/java/com/ex/util/Strings.java") in found


def make_graph(pairs: list[tuple[str, str]], files: list[str] | None = None) -> Graph:
    imports = tuple(Import(a, b, ("x",)) for a, b in pairs)
    all_files = files or sorted({p for pair in pairs for p in pair})
    return Graph(tuple(all_files), imports)


def test_module_graph_groups_and_counts() -> None:
    graph = make_graph(
        [("a/x/1.py", "b/y/2.py"), ("a/x/3.py", "b/y/2.py"), ("a/x/1.py", "a/z/4.py")]
    )
    mg = module_graph(graph, 1)
    assert mg.edges == (Edge("a", "b", 2, ("x",)),)
    mg2 = module_graph(graph, 2)
    assert {(e.source, e.target, e.count) for e in mg2.edges} == {
        ("a/x", "b/y", 2),
        ("a/x", "a/z", 1),
    }


def test_auto_depth_skips_a_folder_holding_everything() -> None:
    files = [f"src/m{i}/f.py" for i in range(5)]
    graph = make_graph([(files[i], files[i + 1]) for i in range(4)], files)
    assert code_graph.auto_depth(graph) == 2


def test_cycles_are_found() -> None:
    mg = ModuleGraph(
        1,
        {"a": 1, "b": 1, "c": 1, "d": 1},
        (
            Edge("a", "b", 1, ()),
            Edge("b", "c", 1, ()),
            Edge("c", "a", 1, ()),
            Edge("c", "d", 1, ()),
        ),
    )
    assert cycles(mg) == [["a", "b", "c"]]


@pytest.mark.parametrize(
    ("names", "label"),
    [
        ((), "3 imports"),
        (("_private", "Public"), "Public, _private"),
        (
            ("a_rather_long_function_name", "another_long_one", "x"),
            "a_rather_long_function_name +2",
        ),
        (('quo"te',), "quote"),
    ],
)
def test_edge_label(names: tuple[str, ...], label: str) -> None:
    assert edge_label(Edge("a", "b", 3, names)) == label


@pytest.mark.parametrize(
    ("paths", "prefix"),
    [
        (["a/b/c.py", "a/b/d.py"], "a/b"),
        (["a/b/c.py", "a/x.py"], "a"),
        (["a/b", "a/b/c"], "a"),
        (["x.py", "y.py"], ""),
        (["only/one.py"], ""),
    ],
)
def test_common_folder(paths: list[str], prefix: str) -> None:
    assert common_folder(paths) == prefix


def test_mermaid_output_is_mapped_and_labelled(py_repo: Path) -> None:
    graph = build_graph(py_repo, exclude=["scripts"])
    text = code_graph.mermaid(module_graph(graph, 4), commit="abc123def456")
    assert text.startswith("```mermaid\nflowchart LR")
    assert "from imports at abc123def456" in text
    assert "%% n0: src/app/" in text  # paths mapped because labels are shortened
    assert '-- "SETTING" -->' in text
    chart = parse_flowchart(text.splitlines()[1:-1], 0)
    assert chart is not None
    assert set(chart.paths) == set(chart.nodes)


def test_parse_flowchart_shapes_labels_and_chains() -> None:
    lines = [
        "flowchart LR",
        "    %% api: src/api",
        '    ui(["Web UI<br/>web/"]) -- "JSON" --> api["API"]',
        "    api -->|SQL| db[(Postgres)]",
        "    a & b --> c --> d",
        "    subgraph g [Group]",
        "    end",
        "    classDef x stroke-width:2px",
    ]
    chart = parse_flowchart(lines, 10)
    assert chart is not None
    assert chart.nodes["ui"] == "Web UI<br/>web/"
    assert chart.nodes["db"] == "Postgres"
    assert chart.paths == {"api": "src/api"}
    assert {(a, b) for a, b, _line in chart.edges} == {
        ("ui", "api"),
        ("api", "db"),
        ("a", "c"),
        ("b", "c"),
        ("c", "d"),
    }
    assert parse_flowchart(["sequenceDiagram", "a->>b: x"], 0) is None


def test_verify_finds_reversed_unverified_and_missing(py_repo: Path, tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    write(
        docs,
        "DOC.md",
        """\
        # Doc
        ```mermaid
        flowchart LR
            %% cfg: src/app/config.py
            cli["src/app/cli.py"] --> core["src/app/core"]
            core --> cfg["Config"]
            cfg --> cli
            core --> helpers["src/app/core/helpers.py"]
            cli --> ghost["src/app/ghost.py"]
            cli --> db[(Database)]
        ```
        """,
    )
    findings, notes = code_graph.verify(docs, py_repo, build_graph(py_repo))
    kinds = sorted((f.severity, f.kind) for f in findings)
    assert kinds == [
        (Severity.ERROR, "missing-node-path"),
        (Severity.WARNING, "reversed-edge"),  # cfg --> cli: cli imports config, not the reverse
    ]
    assert isinstance(notes, list)


def test_main_commands(py_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert code_graph.main(["summary", str(py_repo)]) == 0
    out = capsys.readouterr().out
    assert "# Module map: app" in out
    assert "## Import cycles" in out
    assert (
        code_graph.main(["mermaid", str(py_repo), "--focus", "src/app/core", "--depth", "4"]) == 0
    )
    assert "flowchart LR" in capsys.readouterr().out


def module_edges(*items: tuple[str, str, int]) -> ModuleGraph:
    sizes = {m: 2 for a, b, _ in items for m in (a, b)}
    edges = tuple(Edge(a, b, n, (f"name_{a.replace('/', '_')}",)) for a, b, n in items)
    return ModuleGraph(1, sizes, edges)


def test_mermaid_weights_colours_and_counts() -> None:
    mg = module_edges(("src/a", "src/b", 1), ("src/a", "lib/c", 4), ("lib/c", "src/b", 12))
    text = code_graph.mermaid(mg)
    assert "subgraph" not in text  # folder frames double a drawing's height; colours instead
    assert "linkStyle 1 stroke-width:3.5px" in text
    assert "linkStyle 2 stroke-width:5px" in text
    assert "classDef c0 stroke:#3b82f6" in text and "classDef c1 stroke:#f59e0b" in text
    assert "used by 2" in text  # src/b is imported by two modules
    assert "%% n0: lib/c" in text  # every box is mapped, even without a shared folder


def test_mermaid_drops_labels_when_crowded_and_focus_keeps_own_arrows() -> None:
    many = [(f"m{i}", f"m{j}", 1) for i in range(7) for j in range(7) if i < j]
    crowded = code_graph.mermaid(module_edges(*many), max_nodes=7)
    assert '-- "' not in crowded and "so they are not labelled" in crowded
    assert '-- "' in code_graph.mermaid(module_edges(*many), max_nodes=7, labels=True)
    focused = code_graph.mermaid(module_edges(*many), focus="m3", max_nodes=7)
    drawn = re.findall(r"(n\d+) (?:-- \"[^\"]*\" )?--> (n\d+)", focused)
    ids = dict(re.findall(r"%% (n\d+): (\S+)", focused))
    assert drawn and all("m3" in (ids[a], ids[b]) for a, b in drawn)


def test_node_comments_may_carry_a_line(py_repo: Path, tmp_path: Path) -> None:
    chart = parse_flowchart(["flowchart TD", "    %% f0: src/app/cli.py:2", "    f0 --> f1"], 0)
    assert chart is not None
    assert chart.paths == {"f0": "src/app/cli.py"} and chart.lines == {"f0": 2}
    docs = tmp_path / "docs"
    write(
        docs,
        "DOC.md",
        """\
        ```mermaid
        flowchart TD
            %% a: src/app/cli.py:400
            a["CLI"] --> b["src/app/config.py"]
        ```
        """,
    )
    findings, _notes = code_graph.verify(docs, py_repo, build_graph(py_repo))
    assert [f.kind for f in findings] == ["bad-node-line"]


def test_depends_follows_package_reexports() -> None:
    graph = Graph(
        ("a.py", "pkg/__init__.py", "pkg/mod.py"),
        (Import("a.py", "pkg/__init__.py", ("thing",)), Import("pkg/__init__.py", "pkg/mod.py")),
    )
    assert code_graph.depends(graph, "a.py", "pkg/mod.py")
    assert not code_graph.depends(graph, "pkg/mod.py", "a.py")
