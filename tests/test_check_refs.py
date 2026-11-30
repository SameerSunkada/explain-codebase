from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import check_refs
from check_refs import Severity, anchors_for, parse_markdown, quote_match, slugify

ENGINE = textwrap.dedent(
    """\
    import math


    def run_lap(state, laps, profile="rich"):
        laps = scope(laps, state)
        if profile == "rich":
            return rich(state, laps)
        if profile == "no-llm":
            return deterministic(state, laps)
        raise ValueError(f"unknown profile {profile!r}")
    """
)


@pytest.fixture(autouse=True)
def _clear_caches() -> None:
    check_refs.file_lines.cache_clear()
    check_refs.load_document.cache_clear()
    check_refs.resolve_in_repo.cache_clear()


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    """A repository and a docs folder beside it."""
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "engine.py").write_text(ENGINE, encoding="utf-8")
    long_file = "\n".join(f"line_{i} = {i}" for i in range(1, 121)) + "\n"
    (repo / "src" / "long.py").write_text(long_file, encoding="utf-8")
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "GUIDE.md").write_text("# Guide\n\n## The spine\n\n## The spine\n", encoding="utf-8")
    return repo, docs


def check(docs: Path, repo: Path | None, body: str) -> list[tuple[Severity, str]]:
    (docs / "DOC.md").write_text(textwrap.dedent(body), encoding="utf-8")
    stats = check_refs.run(docs / "DOC.md", repo)
    return [(f.severity, f.kind) for f in stats.findings]


# ── slugs and anchors ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("heading", "expected"),
    [
        ("0. The whole project in two minutes", "0-the-whole-project-in-two-minutes"),
        ("1. The problem: pit now, or stay out?", "1-the-problem-pit-now-or-stay-out"),
        ("README.md", "readmemd"),
        ("DETAILED_EXPLANATION.md", "detailed_explanationmd"),
        ("1 · Why strategy is hard", "1--why-strategy-is-hard"),
        ("Using `run_lap()` safely", "using-run_lap-safely"),
        ("See [the docs](https://example.com) now", "see-the-docs-now"),
        ("Diátaxis", "diátaxis"),
    ],
)
def test_slugify_matches_github(heading: str, expected: str) -> None:
    assert slugify(heading) == expected


def test_duplicate_headings_get_numbered_anchors() -> None:
    assert anchors_for(["Setup", "Setup", "Setup"]) == {"setup", "setup-1", "setup-2"}


@given(st.text())
def test_slugify_is_idempotent_and_url_safe(heading: str) -> None:
    slug = slugify(heading)
    assert slugify(slug) == slug
    assert " " not in slug
    assert all(ch in {"-", "_"} or ch.isalnum() for ch in slug)


# ── markdown parsing ──────────────────────────────────────────────────────────


def test_parse_markdown_separates_prose_and_fences() -> None:
    text = "intro\n```python\n# not a heading\nx = 1\n```\n~~~\nraw\n~~~\noutro\n"
    doc = parse_markdown(Path("x.md"), text)
    assert [line for _, line in doc.prose] == ["intro", "outro"]
    assert [(b.start, b.language, b.lines) for b in doc.blocks] == [
        (2, "python", ("# not a heading", "x = 1")),
        (6, "", ("raw",)),
    ]


def test_unclosed_fence_still_yields_a_block() -> None:
    doc = parse_markdown(Path("x.md"), "```\ncode\n")
    assert doc.blocks[0].lines == ("code",)


# ── links and anchors ─────────────────────────────────────────────────────────


def test_valid_links_and_anchors_pass(layout: tuple[Path, Path]) -> None:
    repo, docs = layout
    body = """\
        # Title
        [guide](GUIDE.md), [second spine](GUIDE.md#the-spine-1), [top](#title),
        [engine](../repo/src/engine.py#L4-L10), [site](https://example.com), [mail](mailto:a@b.c)
        """
    assert check(docs, repo, body) == []


@pytest.mark.parametrize(
    ("link", "kind"),
    [
        ("[x](MISSING.md)", "missing-file"),
        ("[x](GUIDE.md#no-such-heading)", "missing-anchor"),
        ("[x](#nowhere)", "missing-anchor"),
        ("[x](../repo/src/engine.py#L400)", "bad-line"),
    ],
)
def test_broken_links_are_errors(layout: tuple[Path, Path], link: str, kind: str) -> None:
    repo, docs = layout
    assert check(docs, repo, f"# Title\n{link}\n") == [(Severity.ERROR, kind)]


def test_links_inside_code_are_ignored(layout: tuple[Path, Path]) -> None:
    repo, docs = layout
    body = "# T\nUse `[x](MISSING.md)` literally.\n\n```md\n[y](ALSO_MISSING.md)\n```\n"
    assert check(docs, repo, body) == []


def test_without_repo_only_links_are_checked(layout: tuple[Path, Path]) -> None:
    _, docs = layout
    assert check(docs, None, "# T\n`src/engine.py:999` and [x](MISSING.md)\n") == [
        (Severity.ERROR, "missing-file")
    ]


# ── code references and permalinks ────────────────────────────────────────────


@pytest.mark.parametrize(
    ("ref", "expected"),
    [
        ("`src/engine.py:4`", []),
        ("`src/engine.py:4-10`", []),
        ("`engine.py:5`", []),  # found by unique suffix
        ("`src/engine.py:99`", [(Severity.ERROR, "bad-line")]),
        ("`src/nope.py:1`", [(Severity.ERROR, "missing-ref")]),
        (
            "[x](https://github.com/o/r/blob/abc123/src/engine.py#L4-L10)",
            [],
        ),
        (
            "[x](https://github.com/o/r/blob/feature/branch/src/engine.py#L5)",
            [],
        ),
        (
            "[x](https://github.com/o/r/blob/abc123/src/engine.py#L500)",
            [(Severity.ERROR, "bad-line")],
        ),
        (
            "[x](https://github.com/o/r/blob/abc123/src/gone.py)",
            [(Severity.ERROR, "missing-ref")],
        ),
    ],
)
def test_code_references(
    layout: tuple[Path, Path], ref: str, expected: list[tuple[Severity, str]]
) -> None:
    repo, docs = layout
    assert check(docs, repo, f"# T\nSee {ref}.\n") == expected


# ── quoted code ───────────────────────────────────────────────────────────────


def test_verbatim_quote_with_elision_and_trailing_comment_passes(
    layout: tuple[Path, Path],
) -> None:
    repo, docs = layout
    body = """\
        # T
        [`engine.py`](../repo/src/engine.py), line 4:

        ```python
        def run_lap(state, laps, profile="rich"):
            laps = scope(laps, state)   # narrow to one race
            ...
            raise ValueError(f"unknown profile {profile!r}")
        ```
        """
    assert check(docs, repo, body) == []


def test_paraphrased_quote_is_a_warning(layout: tuple[Path, Path]) -> None:
    repo, docs = layout
    body = """\
        # T
        From `src/engine.py:4`:

        ```python
        def run_lap(state, laps, mode="fast"):
            return compute_everything(state)
        ```
        """
    assert check(docs, repo, body) == [(Severity.WARNING, "quote-mismatch")]


def test_quote_far_from_stated_line_is_drift(layout: tuple[Path, Path]) -> None:
    repo, docs = layout
    body = """\
        # T
        [`long.py`](../repo/src/long.py), line 2:

        ```python
        line_100 = 100
        line_101 = 101
        ```
        """
    assert check(docs, repo, body) == [(Severity.WARNING, "line-drift")]


def test_quote_citing_a_def_above_a_long_docstring_is_not_drift(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    source = [
        "def build_state(",
        "    lap, weather=None",
        "):",
        '    """',
        *(f"    doc line {i}" for i in range(60)),
        '    """',
        "    rivals = get_rivals(lap)",
        "    leader = rivals[0]",
        "    gap = leader.gap",
        "    return rivals, gap",
    ]
    (repo / "state.py").write_text("\n".join(source) + "\n", encoding="utf-8")
    docs = tmp_path / "docs"
    docs.mkdir()
    # The signature is reflowed onto one line and the docstring skipped, as excerpts often do.
    body = """\
        # T
        [`state.py`](../repo/state.py), line 1:

        ```python
        def build_state(lap, weather=None):
            rivals = get_rivals(lap)
            leader = rivals[0]
            gap = leader.gap
            return rivals, gap
        ```
        """
    assert check(docs, repo, body) == []


def test_ip_addresses_are_not_code_references(layout: tuple[Path, Path]) -> None:
    repo, docs = layout
    assert check(docs, repo, "# T\nIt listens on `127.0.0.1:9998` and `0.0.0.0:80`.\n") == []


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        (["", "def run_lap(state, laps,", "    x"], "def run_lap"),
        (["...", "class TireOutput:"], "class TireOutput:"),
        (["if x(y):"], None),
        ([], None),
    ],
)
def test_excerpt_head(quote: list[str], expected: str | None) -> None:
    assert check_refs.excerpt_head(quote) == expected


def test_blocks_without_a_source_line_are_not_quotes(layout: tuple[Path, Path]) -> None:
    repo, docs = layout
    body = "# T\nAn illustrative sketch:\n\n```python\nanything = goes()\n```\n"
    stats_before = check(docs, repo, body)
    assert stats_before == []


def test_mermaid_blocks_are_skipped(layout: tuple[Path, Path]) -> None:
    repo, docs = layout
    body = "# T\n[`engine.py`](../repo/src/engine.py):\n\n```mermaid\nflowchart LR\n a --> b\n```\n"
    assert check(docs, repo, body) == []


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        (["x = 1", "y = 2"], (2, 2, None, None)),
        (["x = 1", "z = 3"], (1, 2, "z = 3", None)),
        (["# added note", "x = 1"], (1, 1, None, None)),
        (["...", "", "x = 1  # explained"], (1, 1, None, None)),
        (["   y   =   2  "], (1, 1, None, None)),
    ],
)
def test_quote_match(quote: list[str], expected: tuple[int, int, str | None, str | None]) -> None:
    assert quote_match(quote, ["x = 1", "y = 2"]) == expected


# ── document collection and exit codes ───────────────────────────────────────


def test_nested_repository_markdown_is_not_scanned(tmp_path: Path) -> None:
    docs = tmp_path / "explained"
    repo = docs / "project"
    repo.mkdir(parents=True)
    (repo / "README.md").write_text("[broken](nowhere.md)\n", encoding="utf-8")
    (docs / "README.md").write_text("# Ok\n[project](project/README.md)\n", encoding="utf-8")
    assert check_refs.collect_documents(docs, repo) == [docs / "README.md"]


@pytest.mark.parametrize(
    ("body", "strict", "code"),
    [
        ("# Fine\n", False, 0),
        ("[x](MISSING.md)\n", False, 1),
        ("From `src/engine.py:4`:\n\n```python\nnot_in_file()\n```\n", False, 0),
        ("From `src/engine.py:4`:\n\n```python\nnot_in_file()\n```\n", True, 1),
    ],
)
def test_main_exit_codes(
    layout: tuple[Path, Path],
    body: str,
    strict: bool,
    code: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo, docs = layout
    (docs / "DOC.md").write_text(body, encoding="utf-8")
    argv = [str(docs / "DOC.md"), "--repo", str(repo)] + (["--strict"] if strict else [])
    assert check_refs.main(argv) == code
    assert "checked 1 documents" in capsys.readouterr().out


def test_main_rejects_missing_paths(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        check_refs.main([str(tmp_path / "nope")])
