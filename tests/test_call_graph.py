from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path

import pytest

import call_graph
from call_graph import (
    MODULE_CODE,
    CallGraph,
    build_call_graph,
    find_function,
    flow_spec,
    listing,
    sequence,
    trace,
    tree,
)
from code_graph import parse_flowchart
from diagram import parse_spec

MODELS = "pkg/models.py"
SERVICE = "pkg/service.py"


def write(root: Path, relative: str, text: str = "") -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text), encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    write(root, "pkg/__init__.py", "from .models import Model\n")
    write(
        root,
        MODELS,
        """\
        class Base:
            def save(self):
                return self._write()

            def _write(self):
                return 1


        class Model(Base):
            def __init__(self, store: "Store | None" = None):
                self.store = store or Store()
                self.cache = Cache()

            def run(self):
                self.prepare()
                self.cache.get()
                return super().save()

            def prepare(self):
                helper()


        class Store:
            pass


        class Cache:
            def get(self):
                return 1


        def helper():
            return 2
        """,
    )
    write(
        root,
        SERVICE,
        """\
        from pkg import Model
        import pkg.models as m
        from pkg.models import helper as h


        def serve():
            model = Model()
            model.run()
            m.helper()
            h()
            with Model() as ctx:
                ctx.prepare()
            return unknown()


        class Other:
            def run(self):
                return 0


        if __name__ == "__main__":
            serve()
        """,
    )
    write(
        root, "tests/test_service.py", "from pkg.service import serve\n\ndef test():\n    serve()\n"
    )
    return root


def callees(cg: CallGraph, path: str, name: str) -> list[tuple[str, str]]:
    return [callee for callee, _line in cg.calls[(path, name)]]


def test_calls_resolve_through_imports_self_super_and_types(repo: Path) -> None:
    cg = build_call_graph(repo)
    assert callees(cg, SERVICE, "serve") == [
        (MODELS, "Model.__init__"),  # a constructor, found through the package's re-export
        (MODELS, "Model.run"),  # model = Model(): the variable's class is known
        (MODELS, "helper"),  # m.helper() and h() are one function, listed once
        (MODELS, "Model.prepare"),  # with Model() as ctx
    ]
    assert callees(cg, MODELS, "Model.run") == [
        (MODELS, "Model.prepare"),
        (MODELS, "Cache.get"),  # self.cache = Cache() in __init__
        (MODELS, "Base.save"),  # super().save()
    ]
    assert callees(cg, MODELS, "Base.save") == [(MODELS, "Base._write")]
    assert callees(cg, MODELS, "Model.__init__") == [(MODELS, "Store"), (MODELS, "Cache")]
    assert callees(cg, SERVICE, MODULE_CODE) == [(SERVICE, "serve")]
    assert cg.unresolved >= 1  # unknown()
    assert (("tests/test_service.py", "test")) not in cg.calls
    assert ("tests/test_service.py", "test") in build_call_graph(repo, include_tests=True).calls


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("service.py:serve", (SERVICE, "serve")),
        ("pkg/service.py::serve", (SERVICE, "serve")),
        ("./pkg/models.py:Model.run", (MODELS, "Model.run")),
        ("pkg/models.py:15", (MODELS, "Model.run")),  # the method around line 15
        ("Model.prepare", (MODELS, "Model.prepare")),
        ("save", (MODELS, "Base.save")),
        ("Model", (MODELS, "Model.__init__")),
        ("pkg/service.py", (SERVICE, MODULE_CODE)),
    ],
)
def test_find_function(repo: Path, spec: str, expected: tuple[str, str]) -> None:
    assert find_function(build_call_graph(repo), spec) == expected


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ("run", "ambiguous"),
        ("nothing_here", "no function named"),
        ("pkg/missing.py:serve", "no Python code found"),
        ("pkg/models.py", "no calls at the top level"),
        ("pkg/models.py:200", "no function around"),
    ],
)
def test_find_function_explains_failures(repo: Path, spec: str, message: str) -> None:
    with pytest.raises(LookupError, match=message):
        find_function(build_call_graph(repo), spec)


def test_trace_numbers_calls_depth_first(repo: Path) -> None:
    cg = build_call_graph(repo)
    tr = trace(cg, (SERVICE, "serve"), depth=2)
    steps = [(s.caller[1], s.callee[1], s.first) for s in tr.steps]
    assert steps == [
        ("serve", "Model.__init__", True),
        ("serve", "Model.run", True),
        ("Model.run", "Model.prepare", True),
        ("Model.run", "Cache.get", True),
        ("Model.run", "Base.save", True),
        ("serve", "helper", True),
        ("serve", "Model.prepare", False),
    ]
    assert (MODELS, "Store") not in tr.nodes  # data classes are left out by default
    assert (MODELS, "Model.prepare") in tr.unexpanded  # it calls helper, past the depth
    assert tr.beyond >= 1
    with_classes = trace(cg, (SERVICE, "serve"), depth=2, classes=True)
    assert (MODELS, "Store") in with_classes.nodes
    hidden = trace(cg, (SERVICE, "serve"), depth=2, hide=["helper", "save"])
    assert all(k[1] not in {"helper", "Base.save"} for k in hidden.nodes)
    small = trace(cg, (SERVICE, "serve"), depth=3, max_nodes=3)
    assert len(small.nodes) == 3 and small.hidden > 0


def test_callers(repo: Path) -> None:
    cg = build_call_graph(repo)
    tr = trace(cg, (MODELS, "helper"), callers=True, depth=2)
    pairs = {(s.caller[1], s.callee[1]) for s in tr.steps}
    assert ("serve", "helper") in pairs
    assert ("Model.prepare", "helper") in pairs
    assert ("Model.run", "Model.prepare") in pairs


def test_tree_is_a_mapped_numbered_flowchart(repo: Path) -> None:
    cg = build_call_graph(repo)
    text = tree(cg, trace(cg, (SERVICE, "serve"), depth=2), commit="0123456789abcdef")
    assert text.startswith("```mermaid\nflowchart TD")
    assert "at 0123456789ab" in text
    assert '-- "1" -->' in text
    assert "classDef start stroke-width:4px" in text
    chart = parse_flowchart(text.splitlines()[1:-1], 0)
    assert chart is not None
    assert chart.paths["f0"] == SERVICE
    assert chart.lines["f0"] == 6  # serve() is defined on line 6
    assert len(chart.edges) == 7


def test_sequence_nests_activations(repo: Path) -> None:
    cg = build_call_graph(repo)
    text = sequence(cg, trace(cg, (SERVICE, "serve"), depth=2))
    assert "sequenceDiagram\n    autonumber" in text
    assert text.count("activate ") == text.count("deactivate ") * 2  # "deactivate" holds both
    assert "p0->>p1: Model.run()" in text
    assert re.search(r"participant p0 as .*service\.py", text)


def test_flow_spec_draws_with_diagram_py(repo: Path) -> None:
    cg = build_call_graph(repo)
    data = flow_spec(cg, trace(cg, (SERVICE, "serve"), depth=2))
    spec = parse_spec(data)
    assert spec.order == "given"
    assert [lane.title for lane in spec.lanes] == [
        "Starts here",
        "Calls directly",
        "Two calls deep",
    ]
    assert [e.step for e in spec.edges] == list(range(1, 8))
    callers = parse_spec(flow_spec(cg, trace(cg, (MODELS, "helper"), callers=True)))
    assert callers.lanes[-1].title == "The function"
    assert all(e.step is None for e in callers.edges)


def test_listing_puts_busy_functions_first(repo: Path) -> None:
    text = listing(build_call_graph(repo), limit=2)
    rows = text.splitlines()
    assert rows[0].startswith("calls")
    assert "serve" in rows[1]
    assert "more" in rows[-1]


def test_main(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert call_graph.main([str(repo), "--list", "model"]) == 0
    assert "Model.run" in capsys.readouterr().out
    assert call_graph.main([str(repo), "--from", "serve", "--style", "sequence"]) == 0
    assert "sequenceDiagram" in capsys.readouterr().out
    assert call_graph.main([str(repo), "--from", "serve", "--style", "spec"]) == 0
    assert json.loads(capsys.readouterr().out)["nodes"]
    assert call_graph.main([str(repo), "--from", "run"]) == 2
    assert "ambiguous" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        call_graph.main([str(repo), "--from", "serve", "--callers", "--style", "sequence"])
