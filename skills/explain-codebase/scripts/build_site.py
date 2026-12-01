"""Build one interactive HTML page from the explanation's Markdown documents.

usage: python build_site.py <docs-folder> [--repo <repo>] [-o FILE] [--title TITLE] [--video FILE]

The page is a single file that opens straight from disk. It has:
* every document (README first), with a sidebar of sections and full-text search;
* code references that open the real lines in a side panel (the cited code is embedded, so
  the panel works without the repository), with a commit-pinned GitHub/GitLab link when known;
* rendered Mermaid diagrams you can expand, zoom and pan; boxes naming a file open its code;
* glossary terms explained on hover, reading progress per section, light and dark themes;
* the narrated video with clickable chapters, when one exists beside the documents.

Content is rendered here, in Python, so it works offline. Two enhancements load from a CDN
when online: Mermaid (draws diagrams) and highlight.js (colours code); offline, diagrams show
their source and code stays plain. Standard library only.
"""

from __future__ import annotations

import argparse
import html
import io
import json
import logging
import os
import re
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

import mdlite
from check_refs import (
    CODE_REF,
    LINE_ANCHOR,
    PERMALINK,
    collect_documents,
    file_lines,
    parse_markdown,
    resolve_in_repo,
    resolve_permalink,
)
from code_graph import label_paths, parse_flowchart
from repo_map import run_git, strip_credentials

logger = logging.getLogger(__name__)

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets" / "site"
DOC_ORDER = ("README.md", "DETAILED_EXPLANATION.md", "STUDY_GUIDE.md")
CONTEXT_LINES = 12  # lines shown above and below a cited range in the code panel
WHOLE_FILE_LINES = 400  # files up to this long are embedded whole
LINK_ONLY_LINES = 80  # a file linked without line numbers shows its first lines
MAX_EMBED_CHARS = 6_000_000  # stop embedding code beyond this, so the page stays light
MEDIA_SEARCH_DEPTH = 3
MAX_FOLDER_FILES = 12  # files embedded for a diagram box that stands for a folder
LANGUAGES = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".hpp": "cpp",
    ".swift": "swift",
    ".scala": "scala",
    ".sh": "bash",
    ".bash": "bash",
    ".ps1": "powershell",
    ".sql": "sql",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "ini",
    ".ini": "ini",
    ".json": "json",
    ".md": "markdown",
    ".html": "xml",
    ".xml": "xml",
    ".vue": "xml",
    ".svelte": "xml",
    ".css": "css",
    ".scss": "scss",
    ".lua": "lua",
    ".r": "r",
    ".dart": "dart",
    ".ex": "elixir",
    ".exs": "elixir",
}
CHAPTER_LINE = re.compile(r"^\s*[-*]\s*`?(\d+(?::\d{2}){1,2})`?\s+(.+?)\s*$")
GLOSSARY_HEADING = re.compile(r"^ {0,3}(#{1,6})\s+.*\b(glossary|terms)\b", re.IGNORECASE)
ANY_HEADING = re.compile(r"^ {0,3}(#{1,6})\s")
# A link without an anchor, then within a few characters "line 12" or "lines 12–18".
LINE_MENTION = re.compile(
    r"\]\((?P<target>[^)\s#]+)\)(?=[^\n\[]{0,12}?\blines?\s+(?P<start>\d+)(?:\s*[–-]\s*(?P<end>\d+))?)"
)
REMOTE_SSH = re.compile(r"^[\w.-]+@([^:/]+):(.+?)(?:\.git)?/?$")
REMOTE_URL = re.compile(r"^(?:https?|ssh|git)://(?:[^@/]+@)?([^/:]+)(?::\d+)?/(.+?)(?:\.git)?/?$")


@dataclass
class Citations:
    """Every repository file the documents cite, with the line ranges they point at."""

    ranges: dict[str, list[tuple[int, int] | None]] = field(
        default_factory=lambda: defaultdict(list)
    )

    def add(self, path: str, start: int | None = None, end: int | None = None) -> str:
        """Record a citation and return its reference string (``path`` or ``path:a-b``)."""
        if start is None:
            self.ranges[path].append(None)
            return path
        last = end if end and end >= start else start
        self.ranges[path].append((start, last))
        return f"{path}:{start}-{last}"


@dataclass(frozen=True, slots=True)
class Page:
    """One rendered document."""

    key: str
    title: str
    html: str
    headings: tuple[mdlite.Heading, ...]


@dataclass(frozen=True, slots=True)
class Video:
    """The narrated video and its chapters (start second, title)."""

    src: str
    chapters: tuple[tuple[float, str], ...]


def doc_key(path: Path) -> str:
    """A short, id-safe key for a document."""
    return re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-") or "doc"


def ordered_documents(root: Path, repo: Path | None) -> list[Path]:
    """The documents in reading order: README, the explanation, the study guide, then others."""
    found = [p for p in collect_documents(root, repo) if p.parent == root]
    rank = {name.lower(): i for i, name in enumerate(DOC_ORDER)}
    return sorted(found, key=lambda p: (rank.get(p.name.lower(), len(DOC_ORDER)), p.name.lower()))


def posix_relpath(target: Path, start: Path) -> str:
    return PurePosixPath(Path(os.path.relpath(target, start))).as_posix()


def is_within(path: Path, folder: Path) -> bool:
    return path == folder or path.is_relative_to(folder)


class Linker:
    """Rewrites one document's links and code references for the single-page site."""

    def __init__(
        self,
        doc: Path,
        keys: Mapping[Path, str],
        repo: Path | None,
        out_dir: Path,
        citations: Citations,
    ) -> None:
        self.doc = doc
        self.key = keys[doc]
        self.keys = keys
        self.repo = repo
        self.out_dir = out_dir
        self.citations = citations

    def link(self, href: str) -> tuple[str, Mapping[str, str]]:
        external = {"target": "_blank", "rel": "noopener"}
        if href.startswith("#"):
            return (f"#{self.key}--{href[1:]}" if len(href) > 1 else "#", {})
        if href.startswith(("http://", "https://")):
            if self.repo is not None and (permalink := PERMALINK.match(href)):
                resolved = resolve_permalink(self.repo, permalink.group("rest"))
                if resolved is not None:
                    ref = self.cite(resolved, permalink.group("anchor") or "")
                    return href, {**external, "data-ref": ref}
            return href, external
        if href.startswith(("mailto:", "tel:")) or re.match(r"^[a-zA-Z][\w+.-]*:", href):
            return href, {}
        raw, _, fragment = href.partition("#")
        target = (self.doc.parent / unquote(raw)).resolve() if raw else self.doc
        if target in self.keys:
            other = self.keys[target]
            return (f"#{other}--{fragment}" if fragment else f"#doc-{other}"), {}
        relative = posix_relpath(target, self.out_dir) + (f"#{fragment}" if fragment else "")
        if self.repo is not None and is_within(target, self.repo) and target.exists():
            if target.is_dir():
                return relative, {"data-ref": target.relative_to(self.repo).as_posix() + "/"}
            return relative, {"data-ref": self.cite(target, fragment)}
        return relative, {}

    def cite(self, target: Path, fragment: str) -> str:
        assert self.repo is not None  # callers check
        rel = target.relative_to(self.repo).as_posix()
        anchor = LINE_ANCHOR.match(fragment)
        if not anchor:
            return self.citations.add(rel)
        end = anchor.group("end")
        return self.citations.add(rel, int(anchor.group("start")), int(end) if end else None)

    def code(self, text: str) -> Mapping[str, str] | None:
        """Makes ``path:line`` inline code clickable when it names a repository file."""
        match = CODE_REF.match(text.strip())
        if self.repo is None or match is None:
            return None
        resolved = resolve_in_repo(self.repo, match.group("path"))
        if resolved is None:
            return None
        end = match.group("end")
        rel = resolved.relative_to(self.repo).as_posix()
        ref = self.citations.add(rel, int(match.group("start")), int(end) if end else None)
        return {"class": "ref", "data-ref": ref, "tabindex": "0", "role": "button"}


def cite_diagram_nodes(text: str, repo: Path, citations: Citations) -> None:
    """Embed the files that flowchart boxes stand for, so clicking a box opens its code.

    A box maps to code through a ``%% id: path`` comment or a path in its label. A folder box
    embeds the start of each file directly inside it (up to ``MAX_FOLDER_FILES``).
    """
    for block in parse_markdown(Path("doc.md"), text).blocks:
        if block.language != "mermaid":
            continue
        chart = parse_flowchart(block.lines, block.start)
        if chart is None:
            continue
        for node_id, label in chart.nodes.items():
            path = chart.paths.get(node_id) or label_paths(label, repo)[0]
            target = repo / path if path else None
            if target is None or not target.exists():
                continue
            if target.is_file():
                citations.add(target.relative_to(repo).as_posix())
            else:
                inside = sorted(
                    p for p in target.iterdir() if p.is_file() and not p.name.startswith(".")
                )
                for child in inside[:MAX_FOLDER_FILES]:
                    citations.add(child.relative_to(repo).as_posix())


def anchor_line_mentions(text: str) -> str:
    """Give a code link followed by "line N" (or "lines N-M") a ``#LN`` anchor.

    The templates introduce excerpts as ``[`engine.py`](../repo/src/engine.py), line 121:``.
    With the anchor, the page opens the code panel at those lines, not at the top of the file.
    Links to Markdown documents and web addresses are left alone.
    """

    def add(m: re.Match[str]) -> str:
        target = m.group("target")
        if target.lower().endswith((".md", ".markdown")) or "://" in target:
            return m.group(0)
        end = f"-L{m.group('end')}" if m.group("end") else ""
        return f"]({target}#L{m.group('start')}{end})"

    return LINE_MENTION.sub(add, text)


def merge_windows(windows: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """Merge overlapping or touching line windows."""
    merged: list[tuple[int, int]] = []
    for start, end in sorted(windows):
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def embed_code(repo: Path, citations: Citations) -> dict[str, dict[str, object]]:
    """The cited parts of each file (whole files when short), for the code panel."""
    snippets: dict[str, dict[str, object]] = {}
    budget = MAX_EMBED_CHARS
    for path in sorted(citations.ranges):
        lines = file_lines(repo / path)
        if lines is None:
            continue
        total = len(lines)
        if total <= WHOLE_FILE_LINES:
            windows = [(1, total)] if total else []
        else:
            wanted = [
                (1, min(total, LINK_ONLY_LINES))
                if r is None
                else (max(1, r[0] - CONTEXT_LINES), min(total, r[1] + CONTEXT_LINES))
                for r in citations.ranges[path]
            ]
            windows = merge_windows(wanted)
        # (first line number, lines) pairs; JSON turns each pair into a two-item array.
        chunks: list[tuple[int, list[str]]] = [
            (start, list(lines[start - 1 : end])) for start, end in windows
        ]
        size = sum(len(line) for _start, body in chunks for line in body)
        if size > budget:
            logger.warning("not embedding %s: the page's code budget is used up", path)
            continue
        budget -= size
        snippets[path] = {
            "lang": LANGUAGES.get(PurePosixPath(path).suffix.lower(), "plaintext"),
            "total": total,
            "chunks": chunks,
        }
    return snippets


def markdown_text(fragment: str) -> str:
    """Plain text of a Markdown fragment."""
    return mdlite.plain(mdlite.render(fragment).html)


def glossary(sources: Sequence[str]) -> list[tuple[str, str]]:
    """Terms and definitions from the first table under a heading containing "Glossary"/"Terms"."""
    for text in sources:
        lines = text.splitlines()
        for i, line in enumerate(lines):
            heading = GLOSSARY_HEADING.match(line)
            if not heading:
                continue
            level = len(heading.group(1))
            for j in range(i + 1, len(lines) - 1):
                other = ANY_HEADING.match(lines[j])
                if other and len(other.group(1)) <= level:
                    break
                if mdlite.table_starts(lines, j):
                    terms = []
                    for row in lines[j + 2 :]:
                        if not row.strip() or "|" not in row:
                            break
                        cells = mdlite.table_cells(row)
                        if len(cells) >= 2 and cells[0]:
                            terms.append((markdown_text(cells[0]), markdown_text(cells[1])))
                    if terms:
                        return terms
    return []


def parse_chapters(text: str) -> tuple[tuple[float, str], ...]:
    """Chapters from lines like ``- `1:12` 1 · Why strategy is hard``."""
    chapters = []
    for line in text.splitlines():
        match = CHAPTER_LINE.match(line)
        if match:
            seconds = 0.0
            for part in match.group(1).split(":"):
                seconds = seconds * 60 + int(part)
            chapters.append((seconds, markdown_text(match.group(2))))
    return tuple(chapters)


def find_video(root: Path, repo: Path | None, out_dir: Path, explicit: Path | None) -> Video | None:
    """The video beside the documents (the largest MP4 if there are several) and its chapters."""

    def shallow(pattern: str) -> list[Path]:
        return [
            p
            for p in root.rglob(pattern)
            if len(p.relative_to(root).parts) <= MEDIA_SEARCH_DEPTH
            and not (repo and is_within(p, repo))
        ]

    video = (
        explicit.resolve()
        if explicit
        else max(shallow("*.mp4"), key=lambda p: p.stat().st_size, default=None)
    )
    if video is None or not video.is_file():
        return None
    chapter_files = sorted(
        shallow("CHAPTERS.md"), key=lambda p: (p.parent != video.parent, len(p.parts))
    )
    chapters = parse_chapters(chapter_files[0].read_text(encoding="utf-8")) if chapter_files else ()
    return Video(posix_relpath(video, out_dir), chapters)


def web_base(remote: str) -> str | None:
    """https://host/owner/repo for a GitHub or GitLab remote; None for other hosts."""
    url = strip_credentials(remote.strip())
    match = REMOTE_SSH.match(url) or REMOTE_URL.match(url)
    if match is None or match.group(1).lower() not in {
        "github.com",
        "gitlab.com",
        "www.github.com",
    }:
        return None
    return f"https://{match.group(1).lower().removeprefix('www.')}/{match.group(2)}"


def snapshot(repo: Path | None) -> dict[str, str]:
    """Commit, date and a permalink base for the code panel's "view online" link."""
    if repo is None:
        return {}
    head = (run_git(repo, "log", "-1", "--format=%H%x00%cd", "--date=short") or "").strip()
    if not head:
        return {}
    commit, _, date = head.partition("\x00")
    info = {"commit": commit, "date": date, "repoName": repo.name}
    remote = run_git(repo, "remote", "get-url", "origin")
    base = web_base(remote) if remote else None
    if base:
        info["repoName"] = base.rsplit("/", 1)[-1]  # the real name, even in a renamed checkout
        info["permalinkBase"] = (
            f"{base}/-/blob/{commit}" if "gitlab.com" in base else f"{base}/blob/{commit}"
        )
        info["permalinkStyle"] = "gitlab" if "gitlab.com" in base else "github"
    return info


def navigation(pages: Sequence[Page], video: Video | None) -> str:
    """The sidebar: one entry per document with its sections."""
    parts = []
    for page in pages:
        toc = []
        for h in page.headings:
            if h.level in (2, 3):
                anchor, text = html.escape(h.id, quote=True), html.escape(h.text)
                toc.append(f'<li class="toc-h{h.level}"><a href="#{anchor}">{text}</a></li>')
        parts.append(
            f'<div class="nav-doc" data-doc="{page.key}">'
            f'<a class="nav-doc-link" href="#doc-{page.key}">{html.escape(page.title)}</a>'
            f'<ol class="toc">{"".join(toc)}</ol></div>'
        )
    if video:
        parts.append(
            '<div class="nav-doc" data-doc="watch">'
            '<a class="nav-doc-link" href="#doc-watch">Watch the video</a></div>'
        )
    return "\n".join(parts)


def video_section(video: Video) -> str:
    items = []
    for t, name in video.chapters:
        stamp = f"{int(t // 60)}:{int(t % 60):02d}"
        items.append(
            f'<li><button type="button" class="chapter" data-time="{t:g}">'
            f'<span class="time">{stamp}</span> {html.escape(name)}</button></li>'
        )
    listing = (
        f'<h2 id="watch--chapters">Chapters</h2><ol class="chapters">{"".join(items)}</ol>'
        if items
        else ""
    )
    source = html.escape(video.src, quote=True)
    return (
        '<article class="doc" id="doc-watch" data-doc="watch" data-title="Watch the video">'
        '<h1 id="watch--top">Watch the video</h1>'
        f'<video id="video" controls preload="metadata" src="{source}"></video>'
        f"{listing}</article>"
    )


def build(
    root: Path, repo: Path | None, out: Path, title: str | None, video_path: Path | None
) -> dict[str, int]:
    """Render the documents into one page; returns counts for the summary line."""
    documents = ordered_documents(root, repo)
    if not documents:
        raise FileNotFoundError(f"no Markdown documents in {root}")
    keys = {p.resolve(): doc_key(p) for p in documents}
    citations = Citations()
    sources = [p.read_text(encoding="utf-8", errors="replace") for p in documents]
    pages = []
    for path, text in zip(documents, sources, strict=True):
        linker = Linker(path.resolve(), keys, repo, out.parent, citations)
        rendered = mdlite.render(
            anchor_line_mentions(text),
            id_prefix=f"{linker.key}--",
            link=linker.link,
            code=linker.code,
        )
        first = next(
            (h.text for h in rendered.headings if h.level == 1), path.stem.replace("_", " ").title()
        )
        pages.append(Page(linker.key, first, rendered.html, rendered.headings))
        if repo is not None:
            cite_diagram_nodes(text, repo, citations)
    video = find_video(root, repo, out.parent, video_path)
    snippets = embed_code(repo, citations) if repo else {}
    terms = glossary(sources)
    info = snapshot(repo)
    site_title = title or pages[0].title
    data = {
        "title": site_title,
        "storageKey": f"explain:{site_title}:{info.get('commit', '')[:12]}",
        "snippets": snippets,
        "glossary": terms,
        "video": {"src": video.src, "chapters": video.chapters} if video else None,
        **info,
    }
    articles = "\n".join(
        f'<article class="doc" id="doc-{p.key}" data-doc="{p.key}" '
        f'data-title="{html.escape(p.title, quote=True)}">{p.html}</article>'
        for p in pages
    )
    if video:
        articles += "\n" + video_section(video)
    meta = (
        f"{html.escape(info['repoName'])} @ <code>{info['commit'][:7]}</code> ({info['date']})"
        if info
        else ""
    )
    page = (
        (ASSETS / "template.html")
        .read_text(encoding="utf-8")
        .replace("{{TITLE}}", html.escape(site_title))
        .replace("{{SNAPSHOT}}", meta)
        .replace("{{NAV}}", navigation(pages, video))
        .replace("{{DOCS}}", articles)
        .replace("{{DATA}}", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
        .replace("{{CSS}}", (ASSETS / "site.css").read_text(encoding="utf-8"))
        .replace("{{JS}}", (ASSETS / "site.js").read_text(encoding="utf-8"))
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return {
        "documents": len(pages),
        "sections": sum(1 for p in pages for h in p.headings if h.level == 2),
        "files": len(snippets),
        "citations": sum(len(v) for v in citations.ranges.values()),
        "terms": len(terms),
        "chapters": len(video.chapters) if video else 0,
        "bytes": len(page.encode("utf-8")),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build one interactive HTML page from the explanation."
    )
    parser.add_argument(
        "docs", type=Path, help="the folder holding README.md and the other documents"
    )
    parser.add_argument(
        "--repo", type=Path, help="the repository, to embed cited code (recommended)"
    )
    parser.add_argument("-o", "--out", type=Path, help="output file (default: <docs>/index.html)")
    parser.add_argument("--title", help="page title (default: the README's first heading)")
    parser.add_argument(
        "--video", type=Path, help="the video to embed (default: the largest .mp4 found)"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root: Path = args.docs.resolve()
    if not root.is_dir():
        parser.error(f"not a folder: {root}")
    repo: Path | None = args.repo.resolve() if args.repo else None
    if repo is not None and not repo.is_dir():
        parser.error(f"not a folder: {repo}")
    out: Path = (args.out or root / "index.html").resolve()
    counts = build(root, repo, out, args.title, args.video)
    sys.stdout.write(
        f"wrote {out} ({counts['bytes'] / 1e6:.1f} MB): {counts['documents']} documents, "
        f"{counts['sections']} sections, {counts['citations']} code citations across "
        f"{counts['files']} embedded files, {counts['terms']} glossary terms, "
        f"{counts['chapters']} video chapters\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
