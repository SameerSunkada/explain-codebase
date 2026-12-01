from __future__ import annotations

import re
from collections.abc import Mapping

import pytest
from hypothesis import given
from hypothesis import strategies as st

import mdlite
from mdlite import render, safe_href


def html(text: str) -> str:
    return render(text).html


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "**bold** and *em* and ~~gone~~",
            "<p><strong>bold</strong> and <em>em</em> and <del>gone</del></p>",
        ),
        ("snake_case_name stays", "<p>snake_case_name stays</p>"),
        ("`a | b` and ``x ` y``", "<p><code>a | b</code> and <code>x ` y</code></p>"),
        ("\\*not em\\*", "<p>*not em*</p>"),
        ("see <https://a.b/c>", '<p>see <a href="https://a.b/c">https://a.b/c</a></p>'),
        (
            "go to https://a.b/c?x=1&y=2.",
            '<p>go to <a href="https://a.b/c?x=1&amp;y=2">https://a.b/c?x=1&amp;y=2</a>.</p>',
        ),
        ('[t](u.md "T")', '<p><a href="u.md" title="T">t</a></p>'),
        ("line one  \nline two", "<p>line one<br>\nline two</p>"),
        ("a **bold\nacross** lines", "<p>a <strong>bold\nacross</strong> lines</p>"),
    ],
)
def test_inline(source: str, expected: str) -> None:
    assert html(source) == expected


def test_raw_html_is_shown_as_text() -> None:
    out = html('<script>alert(1)</script> <img src=x onerror="y">')
    assert "<script>" not in out
    assert "&lt;script&gt;" in out
    assert "<img" not in out


@pytest.mark.parametrize(
    "href", ["javascript:alert(1)", "JaVaScRiPt:x", "data:text/html,x", "vbscript:x"]
)
def test_unsafe_links_lose_their_href(href: str) -> None:
    out = html(f"[click]({href})")
    assert "href" not in out
    assert "click" in out


@pytest.mark.parametrize(
    ("href", "safe"),
    [
        ("https://x", True),
        ("mailto:a@b", True),
        ("../a.md#x", True),
        ("#top", True),
        ("javascript:x", False),
    ],
)
def test_safe_href(href: str, safe: bool) -> None:
    assert (safe_href(href) is not None) is safe


def test_headings_get_github_ids_with_prefix_and_duplicates() -> None:
    result = render("# Title\n## 1. Setup: `run()`\n## 1. Setup: `run()`", id_prefix="doc--")
    assert [(h.level, h.text, h.id) for h in result.headings] == [
        (1, "Title", "doc--title"),
        (2, "1. Setup: run()", "doc--1-setup-run"),
        (2, "1. Setup: run()", "doc--1-setup-run-1"),
    ]
    assert '<h2 id="doc--1-setup-run">1. Setup: <code>run()</code></h2>' in result.html


def test_fenced_code_and_mermaid() -> None:
    out = html("```python\nx = '<a>'\n```\n\n~~~mermaid\nflowchart LR\n  a --> b\n~~~")
    assert "<pre><code class=\"language-python\">x = '&lt;a&gt;'</code></pre>" in out
    assert '<div class="diagram"><pre class="mermaid">flowchart LR\n  a --&gt; b</pre></div>' in out


def test_fence_content_is_not_parsed_as_markdown() -> None:
    out = html("```\n# not a heading\n- not a list\n[x]: not-a-ref\n```")
    assert "<h1" not in out
    assert "<li>" not in out
    assert "[x]: not-a-ref" in out


def test_tight_and_loose_lists_and_tasks() -> None:
    tight = html("- one\n- two\n  - nested\n- [x] done\n\n1. a\n2. b")
    assert "<li>one</li>" in tight
    assert '<li class="task"><input type="checkbox" disabled checked> done</li>' in tight
    assert "<ul>\n<li>nested</li>\n</ul>" in tight
    assert "<ol>\n<li>a</li>" in tight
    loose = html("- one\n\n- two")
    assert loose == "<ul>\n<li><p>one</p></li>\n<li><p>two</p></li>\n</ul>"


def test_ordered_list_start_and_lazy_continuation() -> None:
    out = html("3. three\nwrapped text\n4. four")
    assert out.startswith('<ol start="3">')
    assert "three\nwrapped text" in out


def test_table_alignment_and_escaped_pipes() -> None:
    out = html("| A | B |\n|:--|--:|\n| `x \\| y` | 2 |")
    assert '<th style="text-align:left">A</th><th style="text-align:right">B</th>' in out
    assert "<code>x | y</code>" in out


def test_text_then_dashes_is_not_a_table() -> None:
    out = html("a | b\n---")
    assert "<table" not in out


def test_blockquote_and_rule() -> None:
    out = html("> quoted *text*\n> more\n\n***")
    assert out == "<blockquote>\n<p>quoted <em>text</em>\nmore</p>\n</blockquote>\n<hr>"


def test_reference_links_and_images() -> None:
    out = html('See [the docs][d] and ![alt "q"](i.png).\n\n[d]: https://d.example "Docs"')
    assert '<a href="https://d.example" title="Docs">the docs</a>' in out
    assert '<img src="i.png" alt="alt &quot;q&quot;" loading="lazy">' in out
    assert "[d]:" not in out


def test_hooks_rewrite_links_and_code() -> None:
    def link(href: str) -> tuple[str, Mapping[str, str]]:
        return ("#rewritten", {"data-x": href})

    def code(text: str) -> Mapping[str, str] | None:
        return {"class": "ref"} if text.endswith(":3") else None

    out = render("[a](b.md) `x.py:3` `y`", link=link, code=code).html
    assert '<a href="#rewritten" data-x="b.md">a</a>' in out
    assert '<code class="ref">x.py:3</code>' in out
    assert "<code>y</code>" in out


def test_table_helpers() -> None:
    lines = ["| a | b |", "|---|---|", "| 1 | 2 |"]
    assert mdlite.table_starts(lines, 0)
    assert not mdlite.table_starts(lines, 1)
    assert mdlite.table_cells("| `a \\| b` | c |") == ["`a | b`", "c"]


@given(st.text(max_size=400))
def test_any_input_renders_without_live_markup(text: str) -> None:
    out = render(text).html
    # Every tag in the output is one the renderer itself produces.
    tags = set(re.findall(r"<\s*/?\s*([a-zA-Z][\w-]*)", out))
    assert tags <= {
        "p",
        "a",
        "em",
        "strong",
        "del",
        "code",
        "pre",
        "div",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "ul",
        "ol",
        "li",
        "input",
        "blockquote",
        "hr",
        "br",
        "table",
        "thead",
        "tbody",
        "tr",
        "th",
        "td",
        "img",
        "span",
    }
    assert 'href="javascript:' not in out.lower()
