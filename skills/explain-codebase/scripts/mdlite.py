"""A small, safe Markdown-to-HTML renderer for the documents this skill writes (GitHub flavour).

Standard library only. It covers what the templates use: ATX headings (with GitHub's anchor
ids), paragraphs, emphasis, strong, strikethrough, inline code, inline and reference links,
images, autolinks, fenced code (Mermaid blocks are left for the browser to draw), block
quotes, nested bulleted, numbered and task lists, tables with alignment, rules and hard breaks.

Safety: raw HTML in the source is shown as text, never passed through, and link targets with
schemes other than http, https, mailto and tel are dropped.
"""

from __future__ import annotations

import html
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from check_refs import slugify

FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})\s*([\w+#.-]*)[^`]*$")
HEADING = re.compile(r"^ {0,3}(#{1,6})(?:\s+(.*?))?\s*#*\s*$")
RULE = re.compile(r"^ {0,3}([-*_])(?:\s*\1){2,}\s*$")
QUOTE = re.compile(r"^ {0,3}> ?(.*)$")
LIST_ITEM = re.compile(r"^( *)([-+*]|\d{1,9}[.)])(\s+|$)(.*)$")
TABLE_DELIMITER = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
REF_DEFINITION = re.compile(r'^ {0,3}\[([^\]]+)\]:\s*<?(\S+?)>?(?:\s+"([^"]*)")?\s*$')
TASK = re.compile(r"^\[([ xX])\]\s+")

CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.DOTALL)
ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|~<>\"'])")
AUTOLINK = re.compile(r"<(https?://[^\s<>]+|mailto:[^\s<>]+)>")
IMAGE = re.compile(r'!\[([^\]]*)\]\(\s*<?([^\s)>]+)>?(?:\s+"([^"]*)")?\s*\)')
LINK = re.compile(r'\[((?:[^\[\]]|\[[^\]]*\])*)\]\(\s*<?([^\s)>]+)>?(?:\s+"([^"]*)")?\s*\)')
REF_LINK = re.compile(r"\[((?:[^\[\]]|\[[^\]]*\])+)\]\[([^\]]*)\]")
BARE_URL = re.compile(r"(?<![\w\"'=/>])(https?://[^\s<>()]+[^\s<>().,;:!?'\"])")
# DOTALL: emphasis may wrap across the lines of one paragraph (inline runs per paragraph).
STRONG = re.compile(
    r"(?<![*\w])\*\*(?=\S)(.+?)(?<=\S)\*\*(?![*\w])|(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)", re.DOTALL
)
EM = re.compile(
    r"(?<![*\w])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![*\w])|(?<!\w)_(?=[^\s_])(.+?)(?<=[^\s_])_(?!\w)",
    re.DOTALL,
)
STRIKE = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~", re.DOTALL)
PLACEHOLDER = re.compile("\x00(\\d+)\x00")
HARD_BREAK = "\x01"  # marks a hard line break until inline rendering is done
TAG = re.compile(r"<[^>]+>")
SAFE_SCHEMES = ("http:", "https:", "mailto:", "tel:")

# A link hook gets a link target as written and returns (href to use, extra attributes).
LinkHook = Callable[[str], tuple[str, Mapping[str, str]]]
# A code hook gets inline code text and returns extra attributes (e.g. to make it clickable).
CodeHook = Callable[[str], Mapping[str, str] | None]


@dataclass(frozen=True, slots=True)
class Heading:
    """A heading: level, plain text, and its anchor id."""

    level: int
    text: str
    id: str


@dataclass(frozen=True, slots=True)
class Rendered:
    """A rendered document."""

    html: str
    headings: tuple[Heading, ...]


def _identity_link(href: str) -> tuple[str, Mapping[str, str]]:
    return href, {}


def _no_code_attrs(_text: str) -> Mapping[str, str] | None:
    return None


def safe_href(href: str) -> str | None:
    """The href if it is relative or uses a safe scheme; None otherwise."""
    scheme = re.match(r"^\s*([a-zA-Z][a-zA-Z0-9+.-]*):", href)
    if scheme and not href.strip().lower().startswith(SAFE_SCHEMES):
        return None
    return href


def attrs(values: Mapping[str, str]) -> str:
    """HTML attributes from a mapping, escaped."""
    return "".join(f' {k}="{html.escape(v, quote=True)}"' for k, v in values.items())


def plain(fragment: str) -> str:
    """Visible text of an HTML fragment."""
    return html.unescape(TAG.sub("", fragment)).strip()


@dataclass
class _Renderer:
    refs: Mapping[str, tuple[str, str]]
    id_prefix: str
    link: LinkHook
    code: CodeHook
    headings: list[Heading] = field(default_factory=list)
    slugs: Counter[str] = field(default_factory=Counter)

    # ── inline ──────────────────────────────────────────────────────────────────────────────

    def inline(self, text: str) -> str:
        stash: list[str] = []

        def keep(fragment: str) -> str:
            stash.append(fragment)
            return f"\x00{len(stash) - 1}\x00"

        def code_span(m: re.Match[str]) -> str:
            body = m.group(2).replace("\n", " ")
            if body.startswith(" ") and body.endswith(" ") and body.strip():
                body = body[1:-1]
            extra = self.code(body) or {}
            return keep(f"<code{attrs(extra)}>{html.escape(body, quote=False)}</code>")

        text = CODE_SPAN.sub(code_span, text)
        text = ESCAPED.sub(lambda m: keep(html.escape(m.group(1), quote=False)), text)
        text = AUTOLINK.sub(
            lambda m: keep(self.anchor(m.group(1), html.escape(m.group(1)), "")), text
        )
        text = html.escape(text, quote=False)
        text = IMAGE.sub(lambda m: keep(self.image(m)), text)
        text = LINK.sub(
            lambda m: keep(
                self.anchor(html.unescape(m.group(2)), self.emphasis(m.group(1)), m.group(3))
            ),
            text,
        )
        text = REF_LINK.sub(lambda m: self.reference(m, keep), text)
        text = BARE_URL.sub(
            lambda m: keep(self.anchor(html.unescape(m.group(1)), m.group(1), "")), text
        )
        text = self.emphasis(text)
        while PLACEHOLDER.search(text):
            text = PLACEHOLDER.sub(lambda m: stash[int(m.group(1))], text)
        return text

    def emphasis(self, text: str) -> str:
        text = STRONG.sub(lambda m: f"<strong>{m.group(1) or m.group(2)}</strong>", text)
        text = EM.sub(lambda m: f"<em>{m.group(1) or m.group(2)}</em>", text)
        return STRIKE.sub(r"<del>\1</del>", text)

    def anchor(self, href: str, label: str, title: str | None) -> str:
        target, extra = self.link(href)
        safe = safe_href(target)
        extra = dict(extra)
        if title:
            extra["title"] = html.unescape(title)
        if safe is None:
            return f"<span{attrs(extra)}>{label}</span>"
        return f'<a href="{html.escape(safe, quote=True)}"{attrs(extra)}>{label}</a>'

    def image(self, m: re.Match[str]) -> str:
        src, _extra = self.link(html.unescape(m.group(2)))
        safe = safe_href(src)
        if safe is None or safe.lower().startswith(("mailto:", "tel:")):
            return m.group(0)
        alt = html.escape(html.unescape(m.group(1)), quote=True)
        title = (
            f' title="{html.escape(html.unescape(m.group(3)), quote=True)}"' if m.group(3) else ""
        )
        return f'<img src="{html.escape(safe, quote=True)}" alt="{alt}"{title} loading="lazy">'

    def reference(self, m: re.Match[str], keep: Callable[[str], str]) -> str:
        label = m.group(2) or m.group(1)
        found = self.refs.get(plain(label).lower())
        if not found:
            return m.group(0)
        href, title = found
        return keep(self.anchor(href, self.emphasis(m.group(1)), title))

    # ── blocks ──────────────────────────────────────────────────────────────────────────────

    def blocks(self, lines: Sequence[str], *, tight: bool = False) -> str:
        out: list[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                i += 1
                continue
            if fence := FENCE.match(line):
                i = self.fenced(lines, i, fence, out)
            elif heading := HEADING.match(line):
                self.heading(heading, out)
                i += 1
            elif RULE.match(line):
                out.append("<hr>")
                i += 1
            elif QUOTE.match(line):
                i = self.quote(lines, i, out)
            elif self.table_starts(lines, i):
                i = self.table(lines, i, out)
            elif LIST_ITEM.match(line):
                i = self.list_block(lines, i, out)
            else:
                i = self.paragraph(lines, i, out, tight=tight)
        return "\n".join(out)

    def starts_block(self, lines: Sequence[str], i: int) -> bool:
        line = lines[i]
        bullet = LIST_ITEM.match(line)
        return bool(
            FENCE.match(line)
            or HEADING.match(line)
            or RULE.match(line)
            or QUOTE.match(line)
            or self.table_starts(lines, i)
            or (
                bullet
                and bullet.group(4).strip()
                and (not bullet.group(2)[0].isdigit() or bullet.group(2)[:-1] == "1")
            )
        )

    def fenced(self, lines: Sequence[str], i: int, fence: re.Match[str], out: list[str]) -> int:
        indent, marker, language = len(fence.group(1)), fence.group(2), fence.group(3).lower()
        body: list[str] = []
        i += 1
        while i < len(lines):
            closing = re.match(rf"^ {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}\s*$", lines[i])
            if closing:
                i += 1
                break
            body.append(lines[i][indent:] if lines[i][:indent].strip() == "" else lines[i])
            i += 1
        code = html.escape("\n".join(body), quote=False)
        if language == "mermaid":
            out.append(f'<div class="diagram"><pre class="mermaid">{code}</pre></div>')
        else:
            cls = f' class="language-{html.escape(language)}"' if language else ""
            out.append(f"<pre><code{cls}>{code}</code></pre>")
        return i

    def heading(self, m: re.Match[str], out: list[str]) -> None:
        level, source = len(m.group(1)), (m.group(2) or "").strip()
        slug = slugify(source)
        count = self.slugs[slug]
        self.slugs[slug] += 1
        anchor = f"{self.id_prefix}{slug if count == 0 else f'{slug}-{count}'}"
        rendered = self.inline(source)
        self.headings.append(Heading(level, plain(rendered), anchor))
        out.append(f'<h{level} id="{html.escape(anchor, quote=True)}">{rendered}</h{level}>')

    def quote(self, lines: Sequence[str], i: int, out: list[str]) -> int:
        body: list[str] = []
        while i < len(lines) and (m := QUOTE.match(lines[i])):
            body.append(m.group(1))
            i += 1
        out.append(f"<blockquote>\n{self.blocks(body)}\n</blockquote>")
        return i

    @classmethod
    def table_starts(cls, lines: Sequence[str], i: int) -> bool:
        """A header row followed by a delimiter row with the same number of cells."""
        if "|" not in lines[i] or i + 1 >= len(lines) or not TABLE_DELIMITER.match(lines[i + 1]):
            return False
        return len(cls.cells(lines[i])) == len(cls.cells(lines[i + 1]))

    @staticmethod
    def cells(row: str) -> list[str]:
        row = row.strip()
        row = row.removeprefix("|")
        if row.endswith("|") and not row.endswith("\\|"):
            row = row[:-1]
        parts = re.split(r"(?<!\\)\|", row)
        return [p.strip().replace("\\|", "|") for p in parts]

    def table(self, lines: Sequence[str], i: int, out: list[str]) -> int:
        header = self.cells(lines[i])
        aligns = []
        for cell in self.cells(lines[i + 1]):
            left, right = cell.startswith(":"), cell.endswith(":")
            aligns.append(
                "center" if left and right else "right" if right else "left" if left else ""
            )
        i += 2
        rows: list[list[str]] = []
        while i < len(lines) and lines[i].strip() and "|" in lines[i]:
            rows.append(self.cells(lines[i]))
            i += 1

        def cell_html(tag: str, text: str, column: int) -> str:
            align = aligns[column] if column < len(aligns) else ""
            style = f' style="text-align:{align}"' if align else ""
            return f"<{tag}{style}>{self.inline(text)}</{tag}>"

        head = "".join(cell_html("th", c, k) for k, c in enumerate(header))
        body = "".join(
            "<tr>"
            + "".join(cell_html("td", r[k] if k < len(r) else "", k) for k in range(len(header)))
            + "</tr>"
            for r in rows
        )
        table = f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
        out.append(f'<div class="table-wrap">{table}</div>')
        return i

    @staticmethod
    def _next_text(lines: Sequence[str], start: int) -> int | None:
        return next((k for k in range(start, len(lines)) if lines[k].strip()), None)

    @staticmethod
    def _same_list(line: str, base: int, ordered: bool) -> bool:
        m = LIST_ITEM.match(line)
        return m is not None and len(m.group(1)) == base and m.group(2)[0].isdigit() == ordered

    def _collect_item(
        self, lines: Sequence[str], i: int, base: int, ordered: bool
    ) -> tuple[list[str], int, bool]:
        """One list item's lines (dedented), the next line index, and whether it was loose."""
        m = LIST_ITEM.match(lines[i])
        assert m is not None  # checked by the caller
        spaces = len(m.group(3))
        content = base + len(m.group(2)) + (spaces if 0 < spaces <= 4 and m.group(4) else 1)
        item = [m.group(4)]
        loose = False
        i += 1
        while i < len(lines):
            line = lines[i]
            indent = len(line) - len(line.lstrip(" "))
            if not line.strip():
                nxt = self._next_text(lines, i + 1)
                if nxt is not None and len(lines[nxt]) - len(lines[nxt].lstrip(" ")) >= content:
                    item.append("")
                    loose = True
                    i += 1
                    continue
                # A blank line before the next item of this same list makes the list loose.
                loose = loose or (nxt is not None and self._same_list(lines[nxt], base, ordered))
                break
            if indent >= content:
                item.append(line[content:])
            elif indent > base and LIST_ITEM.match(line):
                item.append(line[indent:])
            elif LIST_ITEM.match(line) or self.starts_block(lines, i):
                break
            else:
                item.append(line.strip())  # lazy continuation of the item's paragraph
            i += 1
        return item, i, loose

    def _list_item_html(self, item: list[str], *, tight: bool) -> str:
        task = TASK.match(item[0]) if item else None
        if not task:
            return f"<li>{self.blocks(item, tight=tight)}</li>"
        checked = " checked" if task.group(1) in "xX" else ""
        body = self.blocks([item[0][task.end() :], *item[1:]], tight=tight)
        return f'<li class="task"><input type="checkbox" disabled{checked}> {body}</li>'

    def list_block(self, lines: Sequence[str], i: int, out: list[str]) -> int:
        first = LIST_ITEM.match(lines[i])
        assert first is not None  # checked by the caller
        base = len(first.group(1))
        ordered = first.group(2)[0].isdigit()
        start = int(first.group(2)[:-1]) if ordered else 1
        items: list[list[str]] = []
        loose = False
        while i < len(lines) and self._same_list(lines[i], base, ordered):
            item, i, item_loose = self._collect_item(lines, i, base, ordered)
            items.append(item)
            loose = loose or item_loose
            if i < len(lines) and not lines[i].strip():
                nxt = self._next_text(lines, i)
                if nxt is None or not self._same_list(lines[nxt], base, ordered):
                    break
                loose = True
                i = nxt
        rendered = [self._list_item_html(item, tight=not loose) for item in items]
        tag = "ol" if ordered else "ul"
        start_attr = f' start="{start}"' if ordered and start != 1 else ""
        out.append(f"<{tag}{start_attr}>\n" + "\n".join(rendered) + f"\n</{tag}>")
        return i

    def paragraph(self, lines: Sequence[str], i: int, out: list[str], *, tight: bool) -> int:
        body = [lines[i]]
        i += 1
        while i < len(lines) and lines[i].strip() and not self.starts_block(lines, i):
            body.append(lines[i])
            i += 1
        joined = []
        for k, line in enumerate(body):
            hard_break = k < len(body) - 1 and (line.endswith("  ") or line.rstrip().endswith("\\"))
            stripped = line.strip()
            joined.append(stripped.removesuffix("\\") + HARD_BREAK if hard_break else stripped)
        # Inline markup is rendered over the whole paragraph, so code or emphasis may span lines.
        text = self.inline("\n".join(joined)).replace(HARD_BREAK, "<br>")
        out.append(text if tight else f"<p>{text}</p>")
        return i


def table_cells(row: str) -> list[str]:
    """The cells of a Markdown table row (escaped pipes ``\\|`` kept as text)."""
    return _Renderer.cells(row)


def table_starts(lines: Sequence[str], i: int) -> bool:
    """True when line i starts a table (a header row, then a matching delimiter row)."""
    return _Renderer.table_starts(lines, i)


def render(
    text: str, *, id_prefix: str = "", link: LinkHook | None = None, code: CodeHook | None = None
) -> Rendered:
    """Render Markdown to HTML. ``id_prefix`` is prepended to every heading id."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ").split("\n")
    refs: dict[str, tuple[str, str]] = {}
    kept: list[str] = []
    in_fence = False
    for line in lines:
        if FENCE.match(line):
            in_fence = not in_fence
        definition = None if in_fence else REF_DEFINITION.match(line)
        if definition:
            refs[definition.group(1).lower()] = (definition.group(2), definition.group(3) or "")
        else:
            kept.append(line)
    renderer = _Renderer(refs, id_prefix, link or _identity_link, code or _no_code_attrs)
    return Rendered(renderer.blocks(kept), tuple(renderer.headings))
