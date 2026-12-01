"""Check an explanation's links, anchors, code references and quoted code against a repository.

Read-only. Scans Markdown files and reports:

* errors: links to missing files, missing heading anchors, ``path:line`` references or
  permalinks that point at missing files or past the end of a file;
* warnings: code excerpts that don't match the file they cite, and excerpts found far from
  the line they claim.

Usage: python check_refs.py <docs-folder-or-file> [--repo <repository>] [--strict]
Exit code 1 when there are errors (or warnings, with --strict).
"""

from __future__ import annotations

import argparse
import io
import logging
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache
from pathlib import Path
from urllib.parse import unquote

logger = logging.getLogger(__name__)

# A quote passes when at least this share of its checkable lines appear in the cited file.
QUOTE_MATCH_THRESHOLD = 0.8
# A quote found further than this from the line it claims is reported as drifted.
DRIFT_TOLERANCE_LINES = 30
# Lines shorter than this are too generic ("}", "return x") to locate a quote by.
MIN_ANCHOR_LINE_CHARS = 12
# A signature head shorter than this ("if x", "def f") is too generic to locate a quote by.
MIN_HEAD_CHARS = 8
# How many lines above a code fence may hold the excerpt's source link.
SOURCE_LOOKBACK_LINES = 3
# Enough of a file to spot a NUL byte, which marks it as binary.
BINARY_SNIFF_BYTES = 8_192

FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w+#.-]*)")
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
HTML_ANCHOR = re.compile(r"""<a\s+(?:id|name)=["']([^"']+)["']""", re.IGNORECASE)
INLINE_CODE = re.compile(r"`([^`\n]+)`")
MD_LINK = re.compile(r"!?\[((?:[^\[\]]|\[[^\]]*\])*)\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'(][^)]*)?\)")
REF_DEFINITION = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s+.*)?$")
# The extension must start with a letter, so "127.0.0.1:8080" is not taken for a file.
CODE_REF = re.compile(
    r"^(?P<path>[\w.@+/-]*\w\.[A-Za-z][A-Za-z0-9]*):(?P<start>\d+)(?:-(?P<end>\d+))?$"
)
LINE_ANCHOR = re.compile(r"^L(?P<start>\d+)(?:-L?(?P<end>\d+))?$")
PERMALINK = re.compile(
    r"^https?://(?:www\.)?(?:github\.com|gitlab\.com)/.+?/(?:-/)?blob/(?P<rest>[^#?]+)"
    r"(?:\?[^#]*)?(?:#(?P<anchor>L\d+(?:-L?\d+)?))?$"
)
LINE_WORDS = re.compile(r"\blines?\s+(\d+)", re.IGNORECASE)
TRAILING_COMMENT = re.compile(r"\s+(?:#|//)\s.*$")
COMMENT_ONLY = re.compile(r"^(?:#|//|/\*|\*|--|;)")
ELLIPSIS = ("...", "…")
SKIPPED_SCHEMES = ("mailto:", "tel:", "data:", "javascript:", "ftp:")
MARKDOWN_SUFFIXES = frozenset({".md", ".markdown"})


class Severity(StrEnum):
    """How serious a finding is."""

    ERROR = "ERROR"
    WARNING = "WARNING"


@dataclass(frozen=True, slots=True)
class Finding:
    """One problem found in one document."""

    severity: Severity
    doc: Path
    line: int
    kind: str
    detail: str


@dataclass(frozen=True, slots=True)
class CodeBlock:
    """A fenced code block. ``start`` is the 1-based line of its opening fence."""

    start: int
    language: str
    lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Document:
    """A Markdown file split into prose lines (outside fences) and fenced blocks."""

    path: Path
    prose: tuple[tuple[int, str], ...]
    blocks: tuple[CodeBlock, ...]


@dataclass(frozen=True, slots=True)
class Target:
    """Where a reference points: a file, and optionally a line range in it."""

    file: Path
    start: int | None = None
    end: int | None = None


@dataclass(slots=True)
class Stats:
    """Counts for the summary line, and the findings."""

    documents: int = 0
    links: int = 0
    code_refs: int = 0
    quotes: int = 0
    findings: list[Finding] = field(default_factory=list)


# ── Pure helpers ──────────────────────────────────────────────────────────────


def slugify(heading: str) -> str:
    """GitHub's anchor for a heading: lowercase, punctuation dropped, spaces to hyphens."""
    text = MD_LINK.sub(r"\1", heading)
    text = re.sub(r"<[^>]+>", "", text).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors_for(headings: Iterable[str]) -> set[str]:
    """Anchors for headings in document order, with GitHub's ``-1``, ``-2`` for duplicates."""
    seen: Counter[str] = Counter()
    anchors: set[str] = set()
    for heading in headings:
        slug = slugify(heading)
        anchors.add(slug if seen[slug] == 0 else f"{slug}-{seen[slug]}")
        seen[slug] += 1
    return anchors


def parse_markdown(path: Path, text: str) -> Document:
    """Split Markdown into prose lines and fenced code blocks."""
    prose: list[tuple[int, str]] = []
    blocks: list[CodeBlock] = []
    fence: str | None = None
    language = ""
    start = 0
    body: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        match = FENCE.match(line)
        if fence is None:
            if match:
                fence, language, start, body = match.group(1), match.group(2), number, []
            else:
                prose.append((number, line))
            continue
        closes = (
            match is not None
            and match.group(1)[0] == fence[0]
            and len(match.group(1)) >= len(fence)
            and not line.strip().strip(fence[0])
        )
        if closes:
            blocks.append(CodeBlock(start=start, language=language.lower(), lines=tuple(body)))
            fence = None
        else:
            body.append(line)
    if fence is not None:
        blocks.append(CodeBlock(start=start, language=language.lower(), lines=tuple(body)))
    return Document(path=path, prose=tuple(prose), blocks=tuple(blocks))


def document_anchors(doc: Document) -> set[str]:
    """Every anchor a link into ``doc`` may use."""
    headings = [m.group(2) for _, line in doc.prose if (m := HEADING.match(line))]
    explicit = {a for _, line in doc.prose for a in HTML_ANCHOR.findall(line)}
    return anchors_for(headings) | explicit


def links_in(line: str) -> list[str]:
    """Link and image targets on a prose line, ignoring anything inside inline code."""
    plain = INLINE_CODE.sub("", line)
    targets = [m.group(2) for m in MD_LINK.finditer(plain)]
    if definition := REF_DEFINITION.match(plain):
        targets.append(definition.group(1))
    return targets


def code_refs_in(line: str) -> list[re.Match[str]]:
    """``path:line`` references written as inline code."""
    return [m for span in INLINE_CODE.findall(line) if (m := CODE_REF.match(span.strip()))]


def normalize(line: str) -> str:
    """A line with its whitespace collapsed, for comparing quotes with source."""
    return " ".join(line.split())


def line_range(start: str | None, end: str | None) -> tuple[int | None, int | None]:
    """A parsed ``start``/``end`` pair; ``end`` defaults to ``start``."""
    first = int(start) if start else None
    return first, int(end) if end else first


def quote_match(
    quote: Sequence[str], source: Sequence[str]
) -> tuple[int, int, str | None, str | None]:
    """Compare an excerpt with its source file.

    Returns ``(matched, checked, first_missing_line, anchor_line)``. Elided lines and added
    comment-only lines are not checked; a short trailing comment on a code line is tolerated.
    ``anchor_line`` is the first distinctive line found verbatim, used to locate the excerpt.
    """
    normalized_source = [normalize(s) for s in source]
    source_set = set(normalized_source)
    checked = matched = 0
    first_missing: str | None = None
    anchor_line: str | None = None
    for raw in quote:
        text = normalize(raw)
        if not text or any(e in text for e in ELLIPSIS):
            continue
        if text in source_set:
            checked += 1
            matched += 1
            if anchor_line is None and len(text) >= MIN_ANCHOR_LINE_CHARS:
                anchor_line = text
            continue
        if COMMENT_ONLY.match(text):
            continue
        checked += 1
        code = normalize(TRAILING_COMMENT.sub("", text))
        if code and any(code in s for s in normalized_source):
            matched += 1
        elif first_missing is None:
            first_missing = raw.strip()
    return matched, checked, first_missing, anchor_line


def excerpt_head(quote: Sequence[str]) -> str | None:
    """The start of an excerpt's first line up to ``(``, e.g. ``def save_note``.

    Excerpts often cite the line a function starts on but reflow its signature or skip a
    long docstring, so the signature's head is the best way to place them.
    """
    for raw in quote:
        text = normalize(raw)
        if text and not any(e in text for e in ELLIPSIS):
            head = text.split("(", 1)[0].strip()
            return head if len(head) >= MIN_HEAD_CHARS else None
    return None


def locate(
    source: Sequence[str], anchor_line: str | None, head: str | None, near: int
) -> int | None:
    """Where an excerpt sits in ``source``: the 1-based candidate line closest to ``near``.

    Candidates are lines equal to ``anchor_line`` and lines starting with ``head``.
    """
    positions = [
        i
        for i, s in enumerate(source, start=1)
        if (text := normalize(s)) == anchor_line or (head is not None and text.startswith(head))
    ]
    return min(positions, key=lambda p: abs(p - near)) if positions else None


# ── File access (cached: the same files are cited many times) ─────────────────


@cache
def file_lines(path: Path) -> tuple[str, ...] | None:
    """The file's lines, or ``None`` if it is unreadable or binary."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        logger.debug("cannot read %s: %s", path, exc)
        return None
    if b"\0" in data[:BINARY_SNIFF_BYTES]:
        return None
    return tuple(data.decode("utf-8", errors="replace").splitlines())


@cache
def load_document(path: Path) -> Document:
    """A parsed Markdown file."""
    return parse_markdown(path, path.read_text(encoding="utf-8", errors="replace"))


@cache
def resolve_in_repo(repo: Path, relative: str) -> Path | None:
    """A repository file from a root-relative path, or else by a unique path suffix."""
    candidate = repo / relative
    if candidate.is_file():
        return candidate
    suffix = "/" + relative.removeprefix("./")
    matches = [p for p in repo.rglob(Path(relative).name) if p.as_posix().endswith(suffix)]
    return matches[0] if len(matches) == 1 else None


def resolve_permalink(repo: Path, rest: str) -> Path | None:
    """The local file behind ``<ref>/<path>``; the ref may itself contain slashes."""
    parts = unquote(rest).split("/")
    for i in range(1, len(parts)):
        candidate = repo.joinpath(*parts[i:])
        if candidate.is_file():
            return candidate
    return None


# ── Checks ────────────────────────────────────────────────────────────────────


class Checker:
    """Runs every check over a set of documents and collects findings."""

    def __init__(self, docs_root: Path, repo: Path | None) -> None:
        self.docs_root = docs_root
        self.repo = repo
        self.stats = Stats()

    def report(self, severity: Severity, doc: Path, line: int, kind: str, detail: str) -> None:
        self.stats.findings.append(Finding(severity, doc, line, kind, detail))

    def check_document(self, doc: Document) -> None:
        self.stats.documents += 1
        for number, line in doc.prose:
            for target in links_in(line):
                self.check_link(doc, number, target)
            if self.repo is not None:
                for ref in code_refs_in(line):
                    self.check_code_ref(doc, number, ref, self.repo)
        if self.repo is not None:
            for block in doc.blocks:
                self.check_quote(doc, block, self.repo)

    def check_link(self, doc: Document, number: int, target: str) -> None:
        self.stats.links += 1
        if target.startswith(("http://", "https://")):
            if self.repo is not None and (permalink := PERMALINK.match(target)):
                self.check_permalink(doc, number, target, permalink, self.repo)
            return
        if target.lower().startswith(SKIPPED_SCHEMES):
            return
        raw_path, _, fragment = target.partition("#")
        anchor = unquote(fragment)
        if not raw_path:
            if anchor and anchor not in document_anchors(doc):
                self.report(Severity.ERROR, doc.path, number, "missing-anchor", f"#{anchor}")
            return
        base = self.docs_root if raw_path.startswith("/") else doc.path.parent
        resolved = (base / unquote(raw_path).lstrip("/")).resolve()
        if not resolved.exists():
            self.report(Severity.ERROR, doc.path, number, "missing-file", target)
            return
        if not anchor or not resolved.is_file():
            return
        if resolved.suffix.lower() in MARKDOWN_SUFFIXES:
            if anchor not in document_anchors(load_document(resolved)):
                self.report(Severity.ERROR, doc.path, number, "missing-anchor", target)
        elif line_anchor := LINE_ANCHOR.match(anchor):
            start, end = line_range(line_anchor.group("start"), line_anchor.group("end"))
            self.check_lines(doc, number, Target(resolved, start, end), target)

    def check_permalink(
        self, doc: Document, number: int, target: str, match: re.Match[str], repo: Path
    ) -> None:
        resolved = resolve_permalink(repo, match.group("rest"))
        if resolved is None:
            self.report(Severity.ERROR, doc.path, number, "missing-ref", target)
            return
        line_anchor = LINE_ANCHOR.match(match.group("anchor") or "")
        if line_anchor:
            start, end = line_range(line_anchor.group("start"), line_anchor.group("end"))
            self.check_lines(doc, number, Target(resolved, start, end), target)

    def check_code_ref(self, doc: Document, number: int, ref: re.Match[str], repo: Path) -> None:
        self.stats.code_refs += 1
        resolved = resolve_in_repo(repo, ref.group("path"))
        if resolved is None:
            self.report(Severity.ERROR, doc.path, number, "missing-ref", ref.group(0))
            return
        start, end = line_range(ref.group("start"), ref.group("end"))
        self.check_lines(doc, number, Target(resolved, start, end), ref.group(0))

    def check_lines(self, doc: Document, number: int, target: Target, shown: str) -> None:
        lines = file_lines(target.file)
        if lines is None or target.start is None:
            return
        last = max(target.start, target.end or target.start)
        if target.start < 1 or last > len(lines):
            detail = f"{shown} (the file has {len(lines)} lines)"
            self.report(Severity.ERROR, doc.path, number, "bad-line", detail)

    def source_for(self, doc: Document, block: CodeBlock, repo: Path) -> tuple[Target, int] | None:
        """The repository file an excerpt cites, from the nearest text line above its fence."""
        above = [
            (n, text)
            for n, text in doc.prose
            if block.start - SOURCE_LOOKBACK_LINES <= n < block.start and text.strip()
        ]
        if not above:
            return None
        number, text = above[-1]
        stated = LINE_WORDS.search(text)
        stated_line = int(stated.group(1)) if stated else None
        for target in links_in(text):
            if permalink := PERMALINK.match(target):
                resolved = resolve_permalink(repo, permalink.group("rest"))
                fragment = permalink.group("anchor") or ""
            elif target.startswith(("http://", "https://")):
                continue
            else:
                raw_path, _, fragment = target.partition("#")
                path = (doc.path.parent / unquote(raw_path)).resolve() if raw_path else None
                resolved = path if path is not None and path.is_file() else None
            if resolved is None or resolved.suffix.lower() in MARKDOWN_SUFFIXES:
                continue
            anchor = LINE_ANCHOR.match(fragment)
            return Target(resolved, int(anchor.group("start")) if anchor else stated_line), number
        for ref in code_refs_in(text):
            if resolved := resolve_in_repo(repo, ref.group("path")):
                return Target(resolved, int(ref.group("start"))), number
        return None

    def check_quote(self, doc: Document, block: CodeBlock, repo: Path) -> None:
        if block.language == "mermaid" or not block.lines:
            return
        found = self.source_for(doc, block, repo)
        if found is None:
            return
        target, number = found
        source = file_lines(target.file)
        if source is None:
            return
        self.stats.quotes += 1
        matched, checked, first_missing, anchor_line = quote_match(block.lines, source)
        where = self.display(target.file)
        if checked and matched / checked < QUOTE_MATCH_THRESHOLD:
            detail = f"{matched}/{checked} lines found in {where}; first missing: {first_missing!r}"
            self.report(Severity.WARNING, doc.path, block.start, "quote-mismatch", detail)
            return
        if target.start is None:
            return
        position = locate(source, anchor_line, excerpt_head(block.lines), target.start)
        if position is not None and abs(position - target.start) > DRIFT_TOLERANCE_LINES:
            detail = f"excerpt from {where} is near line {position}, not line {target.start}"
            self.report(Severity.WARNING, doc.path, number, "line-drift", detail)

    def display(self, path: Path) -> str:
        """A path relative to the repository (or the docs folder), for messages."""
        for base in (self.repo, self.docs_root):
            if base is not None and path.is_relative_to(base):
                return path.relative_to(base).as_posix()
        return path.as_posix()


def collect_documents(root: Path, repo: Path | None) -> list[Path]:
    """Markdown files under ``root``, skipping hidden folders and a repository nested inside."""
    if root.is_file():
        return [root]
    found: list[Path] = []
    for path in sorted(root.rglob("*.md")):
        relative = path.relative_to(root)
        if any(part.startswith(".") or part == "node_modules" for part in relative.parts[:-1]):
            continue
        if repo is not None and repo != root and path.is_relative_to(repo):
            continue
        found.append(path)
    return found


def run(root: Path, repo: Path | None) -> Stats:
    """Check every document under ``root`` and return the findings and counts."""
    checker = Checker(root if root.is_dir() else root.parent, repo)
    for path in collect_documents(root, repo):
        checker.check_document(load_document(path))
    return checker.stats


def format_findings(stats: Stats, base: Path) -> Iterator[str]:
    """One line per finding (errors first), then a summary line."""
    order = sorted(
        stats.findings, key=lambda f: (f.severity is not Severity.ERROR, str(f.doc), f.line)
    )
    for f in order:
        where = (
            f.doc.relative_to(base).as_posix() if f.doc.is_relative_to(base) else f.doc.as_posix()
        )
        yield f"{f.severity:<8} {where}:{f.line}  {f.kind}: {f.detail}"
    errors = sum(f.severity is Severity.ERROR for f in stats.findings)
    warnings = len(stats.findings) - errors
    yield (
        f"checked {stats.documents} documents: {stats.links} links, {stats.code_refs} code "
        f"references, {stats.quotes} quoted excerpts; {errors} errors, {warnings} warnings"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(
        description="Check Markdown links, anchors, code references and quotes against a repo."
    )
    parser.add_argument("docs", type=Path, help="a Markdown file or a folder of them")
    parser.add_argument("--repo", type=Path, help="the repository the documents describe")
    parser.add_argument("--strict", action="store_true", help="exit with 1 on warnings too")
    args = parser.parse_args(argv)
    root: Path = args.docs.resolve()
    repo: Path | None = args.repo.resolve() if args.repo else None
    if not root.exists():
        parser.error(f"not found: {root}")
    if repo is not None and not repo.is_dir():
        parser.error(f"not a directory: {repo}")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if repo is None:
        sys.stdout.write("note: no --repo given, so only links and anchors are checked\n")
    stats = run(root, repo)
    for line in format_findings(stats, root if root.is_dir() else root.parent):
        sys.stdout.write(line + "\n")
    has_errors = any(f.severity is Severity.ERROR for f in stats.findings)
    return 1 if has_errors or (args.strict and stats.findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
