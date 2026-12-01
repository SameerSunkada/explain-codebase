from __future__ import annotations

import json
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

import build_site
from build_site import Citations, glossary, merge_windows, parse_chapters, web_base


def write(root: Path, relative: str, text: str = "") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path: Path) -> tuple[Path, Path]:
    """A repository and an explanation folder beside it."""
    repo = tmp_path / "repo"
    write(repo, "src/engine.py", "".join(f"line_{i} = {i}\n" for i in range(1, 501)))
    write(repo, "src/small.py", "def run():\n    return 1\n")
    write(repo, "src/pkg/a.py", "A = 1\n")
    docs = tmp_path / "repo-explained"
    write(
        docs,
        "README.md",
        """\
        # Repo, explained
        Start with [the explanation](DETAILED_EXPLANATION.md) or [its data section](DETAILED_EXPLANATION.md#2-data).
        """,
    )
    write(
        docs,
        "DETAILED_EXPLANATION.md",
        """\
        # Repo: the detailed explanation
        ## 1. Engine
        See `src/engine.py:200-202`, [the small file](../repo/src/small.py#L1), the
        [package](../repo/src/pkg) and [the top](#1-engine).

        ```mermaid
        flowchart LR
            %% s: src/small.py
            s["Small"] --> p["src/pkg"]
        ```

        ## 2. Data
        Text about the spine.

        ## Glossary
        | Term | Meaning |
        |---|---|
        | **Spine** | The one function that is the system in miniature |
        | `CLI` | Command-line interface |
        """,
    )
    write(docs, "STUDY_GUIDE.md", "# Study guide\nBack to [README](README.md).\n")
    write(docs, "video/demo.mp4", "not really a video")
    write(docs, "video/CHAPTERS.md", "# Chapters\n\n- `0:00` Cold open\n- `1:05` 1 · **Engine**\n")
    return repo, docs


def site_data(page: str) -> dict[str, object]:
    match = re.search(r'id="site-data">(.*?)</script>', page, re.S)
    assert match is not None
    loaded: dict[str, object] = json.loads(match.group(1).replace("<\\/", "</"))
    return loaded


def test_build_produces_one_linked_page(project: tuple[Path, Path]) -> None:
    repo, docs = project
    out = docs / "index.html"
    counts = build_site.build(docs, repo, out, None, None)
    page = out.read_text(encoding="utf-8")
    assert counts["documents"] == 3
    assert re.findall(r'<article class="doc" id="(doc-[^"]+)"', page) == [
        "doc-readme",
        "doc-detailed-explanation",
        "doc-study-guide",
        "doc-watch",
    ]
    # cross-document links become in-page anchors
    assert 'href="#doc-detailed-explanation"' in page
    assert 'href="#detailed-explanation--2-data"' in page
    assert 'href="#detailed-explanation--1-engine"' in page
    assert 'href="#doc-readme"' in page
    # code references become clickable, with the cited lines embedded
    assert 'data-ref="src/engine.py:200-202"' in page
    assert 'data-ref="src/small.py:1-1"' in page
    assert 'data-ref="src/pkg/"' in page
    assert 'data-ref="src/small.py:1-1"' in page  # "line N" after a link becomes an anchor too
    data = site_data(page)
    snippets = data["snippets"]
    assert isinstance(snippets, dict)
    assert snippets["src/engine.py"]["chunks"][0][0] == 188  # 200 minus the context
    assert snippets["src/engine.py"]["total"] == 500
    assert snippets["src/small.py"]["chunks"] == [[1, ["def run():", "    return 1"]]]
    assert "src/pkg/a.py" in snippets  # embedded because a diagram box stands for its folder
    assert data["glossary"] == [
        ["Spine", "The one function that is the system in miniature"],
        ["CLI", "Command-line interface"],
    ]
    assert data["video"] == {
        "src": "video/demo.mp4",
        "chapters": [[0.0, "Cold open"], [65.0, "1 · Engine"]],
    }
    assert '<pre class="mermaid">' in page
    assert "{{" not in page  # every template slot was filled


def test_without_repo_links_stay_plain(project: tuple[Path, Path]) -> None:
    _repo, docs = project
    out = docs / "site.html"
    counts = build_site.build(docs, None, out, "Custom title", None)
    page = out.read_text(encoding="utf-8")
    assert counts["files"] == 0
    assert 'data-ref="' not in page  # (the page's CSS and JS mention the attribute, never set it)
    assert "<title>Custom title</title>" in page
    assert 'href="../repo/src/small.py#L1"' in page


def test_output_elsewhere_rewrites_relative_links(
    project: tuple[Path, Path], tmp_path: Path
) -> None:
    repo, docs = project
    out = tmp_path / "public" / "index.html"
    build_site.build(docs, repo, out, None, None)
    page = out.read_text(encoding="utf-8")
    assert 'href="../repo/src/small.py#L1"' in page
    assert '"src": "../repo-explained/video/demo.mp4"' in page


def test_snapshot_and_permalinks(project: tuple[Path, Path]) -> None:
    repo, docs = project
    git = [
        "git",
        "-C",
        str(repo),
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "-c",
        "commit.gpgsign=false",
    ]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "init"], check=True)
    subprocess.run(
        [*git, "remote", "add", "origin", "git@github.com:owner/project.git"], check=True
    )
    build_site.build(docs, repo, docs / "index.html", None, None)
    data = site_data((docs / "index.html").read_text(encoding="utf-8"))
    commit = str(data["commit"])
    assert len(commit) == 40
    assert data["permalinkBase"] == f"https://github.com/owner/project/blob/{commit}"
    assert data["repoName"] == "project"


@pytest.mark.parametrize(
    ("remote", "base"),
    [
        ("git@github.com:owner/repo.git", "https://github.com/owner/repo"),
        ("https://token@github.com/owner/repo.git", "https://github.com/owner/repo"),
        ("ssh://git@gitlab.com/group/sub/repo.git", "https://gitlab.com/group/sub/repo"),
        ("https://example.com/owner/repo.git", None),
    ],
)
def test_web_base(remote: str, base: str | None) -> None:
    assert web_base(remote) == base


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("[`e.py`](../r/e.py), line 121:", "[`e.py`](../r/e.py#L121), line 121:"),
        ("[e](../r/e.py) (lines 810–811)", "[e](../r/e.py#L810-L811) (lines 810–811)"),
        ("[e](../r/e.py#L5), line 9", "[e](../r/e.py#L5), line 9"),  # an anchor wins
        ("[doc](GUIDE.md), line 3", "[doc](GUIDE.md), line 3"),  # documents are left alone
        (
            "[e](../r/e.py) is long enough that line 4 is far",
            "[e](../r/e.py) is long enough that line 4 is far",
        ),
    ],
)
def test_anchor_line_mentions(source: str, expected: str) -> None:
    assert build_site.anchor_line_mentions(source) == expected


def test_citations_and_windows() -> None:
    citations = Citations()
    assert citations.add("a.py") == "a.py"
    assert citations.add("a.py", 5) == "a.py:5-5"
    assert citations.add("a.py", 9, 3) == "a.py:9-9"  # an end before the start is ignored
    assert merge_windows([(10, 20), (1, 5), (18, 30), (31, 40)]) == [(1, 5), (10, 40)]


def test_chapters_and_glossary_parsing() -> None:
    assert parse_chapters("- `0:00` Intro\n* `1:02:03` Long\nnot a chapter") == (
        (0.0, "Intro"),
        (3723.0, "Long"),
    )
    text = "# Doc\n## Terms used\n| Term | Meaning |\n|---|---|\n| A | first |\n\n## Next\n| X | Y |\n|---|---|\n| B | no |\n"
    assert glossary([text]) == [("A", "first")]
    assert glossary(["# Nothing here\n"]) == []


def test_main_reports_and_validates(
    project: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    repo, docs = project
    assert build_site.main([str(docs), "--repo", str(repo)]) == 0
    assert "3 documents" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        build_site.main([str(docs / "missing")])


def test_drawn_diagrams_are_inlined_with_edit_links(project: tuple[Path, Path]) -> None:
    import diagram

    repo, docs = project
    spec = diagram.parse_spec(
        {
            "title": "Flow",
            "nodes": [
                {"id": "small", "title": "Small", "path": "src/small.py:2"},
                {"id": "pkg", "title": "Package", "path": "src/pkg"},
            ],
            "edges": [{"from": "small", "to": "pkg", "label": "calls"}],
        },
        "flow",
    )
    diagram.write_outputs(spec, docs / "diagrams" / "flow", None, ["svg", "excalidraw", "drawio"])
    guide = docs / "STUDY_GUIDE.md"
    guide.write_text(
        guide.read_text(encoding="utf-8") + "\n![The flow](diagrams/flow.svg)\n", encoding="utf-8"
    )
    out = docs / "index.html"
    counts = build_site.build(docs, repo, out, None, None)
    page = out.read_text(encoding="utf-8")
    assert counts["drawn"] == 1
    assert '<figure class="xdiagram">' in page
    assert 'href="diagrams/flow.excalidraw" download>Excalidraw</a>' in page
    assert 'href="diagrams/flow.drawio" download>draw.io</a>' in page
    assert 'aria-labelledby="study-guide-d1-t study-guide-d1-d"' in page  # ids made unique
    assert "min-width:" in page  # wide drawings scroll instead of shrinking
    snippets = site_data(page)["snippets"]
    assert isinstance(snippets, dict)
    assert "src/small.py" in snippets and "src/pkg/a.py" in snippets


def test_architecture_map_is_drawn_from_imports(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    write(repo, "app/main.py", "from app import service\n")
    write(repo, "app/service.py", "from app import store, util\n")
    write(repo, "app/store.py", "from app import util\n")
    write(repo, "app/util.py", "X = 1\n")
    docs = tmp_path / "docs"
    write(docs, "README.md", "# Repo, explained\n")
    out = docs / "index.html"
    counts = build_site.build(docs, repo, out, None, None)
    page = out.read_text(encoding="utf-8")
    assert counts["map"] == 1
    assert 'id="doc-architecture-map"' in page
    assert 'class="xd xd-clean' in page
    assert build_site.MAP_PLACEHOLDER not in page
    assert "| [`app/util.py`]" not in page  # the table was rendered
    assert build_site.build(docs, repo, out, None, None, include_map=False)["map"] == 0
