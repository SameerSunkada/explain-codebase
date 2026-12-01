"""Print a compact Markdown inventory of a repository, to decide where to start reading.

Read-only: lists files (through ``git ls-files`` when the folder is a git repository),
counts lines, parses a few manifests and reads git history. Nothing from the repository
is executed.

Usage: python repo_map.py <repo> [--hotspots N] [--max-commits N]
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import os
import re
import subprocess
import sys
import tomllib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

logger = logging.getLogger(__name__)

# Folders that hold dependencies, build output or caches rather than the project's own code.
SKIP_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        "bower_components",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        "dist",
        "build",
        "target",
        ".next",
        ".nuxt",
        ".svelte-kit",
        "vendor",
        "Pods",
        ".gradle",
        ".idea",
        ".terraform",
        "coverage",
        "htmlcov",
        ".cache",
    }
)
# Files above this size are almost always data or generated output, not code to read.
MAX_FILE_BYTES = 2_000_000
# Enough of a file to spot a NUL byte, which marks it as binary.
BINARY_SNIFF_BYTES = 8_192
GIT_TIMEOUT_S = 120

LANGUAGES: Mapping[str, str] = {
    ".py": "Python",
    ".pyi": "Python",
    ".ipynb": "Jupyter notebook",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".mts": "TypeScript",
    ".tsx": "TypeScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".scala": "Scala",
    ".groovy": "Groovy",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".fs": "F#",
    ".vb": "Visual Basic",
    ".c": "C",
    ".h": "C/C++ header",
    ".cc": "C++",
    ".cpp": "C++",
    ".cxx": "C++",
    ".hpp": "C/C++ header",
    ".hh": "C/C++ header",
    ".m": "Objective-C",
    ".mm": "Objective-C",
    ".swift": "Swift",
    ".dart": "Dart",
    ".lua": "Lua",
    ".r": "R",
    ".jl": "Julia",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".erl": "Erlang",
    ".clj": "Clojure",
    ".hs": "Haskell",
    ".ml": "OCaml",
    ".zig": "Zig",
    ".nim": "Nim",
    ".sol": "Solidity",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
    ".ps1": "PowerShell",
    ".bat": "Batch",
    ".sql": "SQL",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".astro": "Astro",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".less": "Less",
    ".proto": "Protocol Buffers",
    ".graphql": "GraphQL",
    ".tf": "Terraform",
    ".nix": "Nix",
    ".md": "Markdown",
    ".mdx": "Markdown",
    ".rst": "reStructuredText",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".toml": "TOML",
    ".json": "JSON",
    ".xml": "XML",
}
SPECIAL_NAMES: Mapping[str, str] = {
    "Dockerfile": "Dockerfile",
    "Makefile": "Makefile",
    "Justfile": "Justfile",
    "Rakefile": "Ruby",
    "Gemfile": "Ruby",
    "CMakeLists.txt": "CMake",
}
# Notebook line counts measure JSON, not code, so they are left out of "largest files".
NOT_COMPARABLE_FOR_SIZE = frozenset({"Jupyter notebook"})
# Languages that describe or configure code rather than implement it.
NON_SOURCE = frozenset(
    {"Markdown", "reStructuredText", "YAML", "TOML", "JSON", "XML", "HTML", "CSS", "SCSS", "Less"}
)

MANIFEST_NAMES = frozenset(
    {
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
        "requirements.txt",
        "Pipfile",
        "environment.yml",
        "package.json",
        "deno.json",
        "Cargo.toml",
        "go.mod",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "settings.gradle",
        "Gemfile",
        "composer.json",
        "mix.exs",
        "pubspec.yaml",
        "Package.swift",
        "CMakeLists.txt",
        "meson.build",
        "Makefile",
        "Justfile",
        "Taskfile.yml",
        "Dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "compose.yaml",
        "compose.yml",
        "flake.nix",
        "project.clj",
    }
)
MANIFEST_SUFFIXES = frozenset({".csproj", ".fsproj", ".sln", ".cabal", ".gemspec"})
MANIFEST_MAX_DEPTH = 3

ENTRY_NAME = re.compile(
    r"^(main\.\w+|__main__\.py|cli\.\w+|app\.(py|js|ts|tsx|jsx|rb|go)|server\.\w+|"
    r"manage\.py|wsgi\.py|asgi\.py|index\.(js|mjs|ts|tsx|jsx)|Program\.cs|main\.rs|lib\.rs)$"
)
ENTRY_MAX_DEPTH = 4
MAX_ENTRY_POINTS = 25

DOC_NAME = re.compile(
    r"^(README|ARCHITECTURE|CONTRIBUTING|DESIGN|HACKING|DEVELOPMENT|CHANGELOG|HISTORY|"
    r"SECURITY|GOVERNANCE|ROADMAP|INSTALL)([._-].*)?$",
    re.IGNORECASE,
)
DOC_DIRS = frozenset({"docs", "doc", "documentation", "wiki"})
ADR_DIR = re.compile(r"^(adr|adrs|decisions|architecture-decisions|rfcs?)$", re.IGNORECASE)

TEST_NAME = re.compile(
    r"^(test_.+\.py|.+_test\.(py|go|rb|exs?|dart)|.+\.(test|spec)\.[cm]?[jt]sx?|"
    r".+Tests?\.(java|kt|cs|swift|scala)|.+_spec\.rb|test.+\.(java|kt))$"
)
TEST_DIRS = frozenset({"test", "tests", "__tests__", "spec", "specs", "testing", "e2e"})

MAKE_TARGET = re.compile(r"^([A-Za-z0-9][\w.-]*)\s*:(?!=)", re.MULTILINE)
CREDENTIALS_IN_URL = re.compile(r"(?<=://)[^/@\s]+@")


@dataclass(frozen=True, slots=True)
class FileInfo:
    """One tracked file. ``lines`` is ``None`` when the file was skipped as binary or large."""

    path: PurePosixPath
    language: str | None
    lines: int | None


@dataclass(frozen=True, slots=True)
class GitInfo:
    """What git history says about the snapshot."""

    head: str
    date: str
    branch: str
    remote: str | None
    commits: int
    first_date: str | None
    shallow: bool
    recent: tuple[str, ...]
    hotspots: tuple[tuple[str, int], ...]
    hotspot_window: int


@dataclass(frozen=True, slots=True)
class Inventory:
    """Everything ``render`` needs."""

    root: Path
    files: tuple[FileInfo, ...]
    git: GitInfo | None
    manifests: tuple[str, ...]
    entry_points: tuple[str, ...]
    docs: tuple[str, ...]


# ── Pure helpers ──────────────────────────────────────────────────────────────


def language_of(path: PurePosixPath) -> str | None:
    """Language of a file from its name, or ``None`` if unrecognised."""
    return SPECIAL_NAMES.get(path.name) or LANGUAGES.get(path.suffix.lower())


def is_skipped(path: PurePosixPath) -> bool:
    """True when the file lives in a dependency, build or cache folder."""
    return any(part in SKIP_DIRS for part in path.parts[:-1])


def is_test_file(path: PurePosixPath) -> bool:
    """True for test code: a test-like file name, or source code inside a test folder."""
    if TEST_NAME.match(path.name):
        return True
    in_test_dir = any(part.lower() in TEST_DIRS for part in path.parts[:-1])
    language = language_of(path)
    return in_test_dir and language is not None and language not in NON_SOURCE


def strip_credentials(url: str) -> str:
    """Remove ``user:token@`` from a remote URL so secrets never reach the output."""
    return CREDENTIALS_IN_URL.sub("", url)


def count_newlines(data: bytes) -> int | None:
    """Line count of a file's bytes, or ``None`` if they look binary."""
    if b"\0" in data[:BINARY_SNIFF_BYTES]:
        return None
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def pyproject_entry_points(text: str) -> dict[str, str]:
    """Console and GUI scripts declared in a ``pyproject.toml``."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        logger.warning("could not parse pyproject.toml: %s", exc)
        return {}
    project = data.get("project", {})
    poetry = data.get("tool", {}).get("poetry", {})
    found: dict[str, str] = {}
    for table in (project.get("scripts"), project.get("gui-scripts"), poetry.get("scripts")):
        if isinstance(table, dict):
            found.update({str(k): str(v) for k, v in table.items()})
    return found


def package_json_entry_points(text: str) -> dict[str, str]:
    """``bin``, ``main`` and ``scripts`` entries declared in a ``package.json``."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        logger.warning("could not parse package.json: %s", exc)
        return {}
    if not isinstance(data, dict):
        return {}
    found: dict[str, str] = {}
    bin_field = data.get("bin")
    if isinstance(bin_field, str):
        found[str(data.get("name", "bin"))] = bin_field
    elif isinstance(bin_field, dict):
        found.update({str(k): str(v) for k, v in bin_field.items()})
    if isinstance(data.get("main"), str):
        found["main"] = data["main"]
    scripts = data.get("scripts")
    if isinstance(scripts, dict):
        found.update({f"npm run {k}": _shorten(str(v)) for k, v in scripts.items()})
    return found


def makefile_targets(text: str) -> list[str]:
    """Target names defined in a Makefile, in order, without special targets like .PHONY."""
    return [t for t in MAKE_TARGET.findall(text) if not t.startswith(".")]


def _shorten(text: str, limit: int = 60) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _fmt(number: int) -> str:
    return f"{number:,}"


# ── I/O at the edges ──────────────────────────────────────────────────────────


def run_git(repo: Path, *args: str) -> str | None:
    """Output of a git command in ``repo``, or ``None`` if git is missing or the command fails."""
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        logger.debug("git %s failed: %s", " ".join(args), exc)
        return None
    return completed.stdout if completed.returncode == 0 else None


def list_files(repo: Path) -> list[PurePosixPath]:
    """Tracked files plus new files not ignored by .gitignore (work in progress counts), or a
    filtered walk when git is unavailable."""
    listed = run_git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listed is not None:
        candidates = [PurePosixPath(p) for p in dict.fromkeys(listed.split("\0")) if p]
    else:
        candidates = list(_walk(repo))
    return [p for p in candidates if not is_skipped(p) and (repo / p).is_file()]


def _walk(repo: Path) -> Iterable[PurePosixPath]:
    for dirpath, dirnames, filenames in os.walk(repo):
        dirnames[:] = [
            d for d in dirnames if d not in SKIP_DIRS and (not d.startswith(".") or d == ".github")
        ]
        base = Path(dirpath).relative_to(repo)
        for name in filenames:
            yield PurePosixPath(base.as_posix()) / name


def read_lines_count(path: Path) -> int | None:
    """Line count, or ``None`` for binary, oversized or unreadable files."""
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return count_newlines(path.read_bytes())
    except OSError as exc:
        logger.debug("cannot read %s: %s", path, exc)
        return None


def git_info(
    repo: Path, tracked: frozenset[str], *, hotspots: int, max_commits: int
) -> GitInfo | None:
    """Snapshot and history facts, or ``None`` when ``repo`` is not a git repository.

    ``tracked`` limits hotspots to files that still exist.
    """
    head_line = run_git(repo, "log", "-1", "--format=%H%x00%cd", "--date=short")
    if not head_line:
        return None
    head, _, date = head_line.strip().partition("\0")
    branch = (run_git(repo, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    remote = run_git(repo, "remote", "get-url", "origin")
    count = (run_git(repo, "rev-list", "--count", "HEAD") or "0").strip()
    roots = run_git(repo, "log", "--max-parents=0", "--format=%cd", "--date=short", "HEAD")
    shallow = (run_git(repo, "rev-parse", "--is-shallow-repository") or "").strip() == "true"
    recent = run_git(repo, "log", "-8", "--format=%h %cd %s", "--date=short") or ""
    touched = (
        run_git(repo, "log", f"-n{max_commits}", "--no-merges", "--format=", "--name-only") or ""
    )
    counts = Counter(line for line in touched.splitlines() if line in tracked)
    root_dates = sorted(d for d in (roots or "").split() if d)
    return GitInfo(
        head=head,
        date=date,
        branch=branch,
        remote=strip_credentials(remote.strip()) if remote else None,
        commits=int(count) if count.isdigit() else 0,
        first_date=root_dates[0] if root_dates else None,
        shallow=shallow,
        recent=tuple(line for line in recent.splitlines() if line),
        hotspots=tuple(counts.most_common(hotspots)),
        hotspot_window=max_commits,
    )


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        logger.debug("cannot read %s: %s", path, exc)
        return ""


def find_manifests(paths: Sequence[PurePosixPath]) -> list[str]:
    """Build and dependency manifests near the top of the tree."""
    return sorted(
        str(p)
        for p in paths
        if len(p.parts) <= MANIFEST_MAX_DEPTH
        and (p.name in MANIFEST_NAMES or p.suffix in MANIFEST_SUFFIXES)
    )


def find_entry_points(repo: Path, paths: Sequence[PurePosixPath]) -> list[str]:
    """Declared entry points from manifests, then conventionally named files."""
    found: list[str] = []
    for manifest in (p for p in paths if len(p.parts) <= MANIFEST_MAX_DEPTH):
        if manifest.name == "pyproject.toml":
            scripts = pyproject_entry_points(_read_text(repo / manifest))
            found += [f"`{k}` → `{v}` ({manifest} scripts)" for k, v in scripts.items()]
        elif manifest.name == "package.json":
            entries = package_json_entry_points(_read_text(repo / manifest))
            found += [f"`{k}` → `{v}` ({manifest})" for k, v in entries.items()]
        elif manifest.name == "Makefile":
            targets = makefile_targets(_read_text(repo / manifest))
            if targets:
                found.append(f"make targets in `{manifest}`: {', '.join(targets[:12])}")
    conventional = sorted(
        (p for p in paths if len(p.parts) <= ENTRY_MAX_DEPTH and ENTRY_NAME.match(p.name)),
        key=lambda p: (len(p.parts), str(p)),
    )
    found += [f"`{p}`" for p in conventional if not is_test_file(p)]
    go_cmds = sorted(p for p in paths if p.name == "main.go" and "cmd" in p.parts)
    found += [f"`{p}` (Go command)" for p in go_cmds if f"`{p}`" not in found]
    return found[:MAX_ENTRY_POINTS]


def find_docs(paths: Sequence[PurePosixPath]) -> list[str]:
    """Top-level docs, documentation folders, ADR folders and CI workflows."""
    docs = [str(p) for p in paths if len(p.parts) <= 2 and DOC_NAME.match(p.name)]
    folders: Counter[str] = Counter()
    for p in paths:
        for depth, part in enumerate(p.parts[:-1]):
            if part.lower() in DOC_DIRS or ADR_DIR.match(part):
                folders["/".join(p.parts[: depth + 1])] += 1
                break
    docs += [f"{folder}/ ({_fmt(n)} files)" for folder, n in sorted(folders.items())]
    docs += [str(p) for p in paths if p.parts[:2] == (".github", "workflows")]
    return docs


def build_inventory(repo: Path, *, hotspots: int = 15, max_commits: int = 2000) -> Inventory:
    """Collect everything about ``repo`` that ``render`` prints."""
    paths = list_files(repo)
    files = tuple(
        FileInfo(path=p, language=language_of(p), lines=read_lines_count(repo / p)) for p in paths
    )
    return Inventory(
        root=repo,
        files=files,
        git=git_info(
            repo, frozenset(str(p) for p in paths), hotspots=hotspots, max_commits=max_commits
        ),
        manifests=tuple(find_manifests(paths)),
        entry_points=tuple(find_entry_points(repo, paths)),
        docs=tuple(find_docs(paths)),
    )


# ── Rendering ─────────────────────────────────────────────────────────────────


def _table(headers: Sequence[str], rows: Iterable[Sequence[str]]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return out


def _dominant_language(files: Iterable[FileInfo]) -> str:
    counts = Counter(f.language for f in files if f.language and f.language not in NON_SOURCE)
    return counts.most_common(1)[0][0] if counts else "-"


def render(inv: Inventory) -> str:
    """The inventory as Markdown."""
    lines = [f"# Repository map: {inv.root.name}", "", "## Snapshot", ""]
    lines.append(f"- Path: `{inv.root}`")
    if inv.git:
        g = inv.git
        if g.remote:
            lines.append(f"- Remote: {g.remote}")
        lines.append(f"- Commit: `{g.head[:12]}` ({g.date}) on `{g.branch}`")
        since = f" since {g.first_date}" if g.first_date else ""
        note = " (shallow clone: history is truncated)" if g.shallow else ""
        lines.append(f"- History: {_fmt(g.commits)} commits{since}{note}")
    else:
        lines.append("- Not a git repository: no snapshot or history available")
    counted = [f for f in inv.files if f.lines is not None]
    lines.append(
        f"- Files: {_fmt(len(inv.files))} ({_fmt(len(inv.files) - len(counted))} skipped as "
        "binary or larger than 2 MB)"
    )

    by_language: dict[str, list[int]] = {}
    for f in counted:
        if f.language:
            entry = by_language.setdefault(f.language, [0, 0])
            entry[0] += 1
            entry[1] += f.lines or 0
    ranked = sorted(by_language.items(), key=lambda kv: kv[1][1], reverse=True)[:14]
    lines += ["", "## Languages", ""]
    lines += _table(
        ["Language", "Files", "Lines"], ((k, _fmt(v[0]), _fmt(v[1])) for k, v in ranked)
    )

    groups: dict[str, list[FileInfo]] = {}
    for f in inv.files:
        key = f.path.parts[0] + "/" if len(f.path.parts) > 1 else "(files at the root)"
        groups.setdefault(key, []).append(f)
    lines += ["", "## Layout (top level)", ""]
    rows = sorted(groups.items(), key=lambda kv: len(kv[1]), reverse=True)
    lines += _table(
        ["Path", "Files", "Main language"],
        ((k, _fmt(len(v)), _dominant_language(v)) for k, v in rows),
    )

    lines += ["", "## Manifests", ""]
    lines += [f"- `{m}`" for m in inv.manifests] or ["- none found"]
    lines += ["", "## Entry points (candidates)", ""]
    lines += [f"- {e}" for e in inv.entry_points] or ["- none found"]
    lines += ["", "## Documentation", ""]
    lines += [f"- {d}" for d in inv.docs] or ["- none found"]

    tests = [f for f in inv.files if is_test_file(f.path)]
    test_dirs = Counter(str(f.path.parent) for f in tests)
    lines += ["", "## Tests", "", f"- {_fmt(len(tests))} test files"]
    lines += [f"- `{d}/`: {_fmt(n)}" for d, n in test_dirs.most_common(8)]

    source = [
        f
        for f in counted
        if f.language
        and f.language not in NON_SOURCE | NOT_COMPARABLE_FOR_SIZE
        and not is_test_file(f.path)
    ]
    largest = sorted(source, key=lambda f: f.lines or 0, reverse=True)[:12]
    lines += ["", "## Largest source files", ""]
    lines += _table(["File", "Lines"], ((f"`{f.path}`", _fmt(f.lines or 0)) for f in largest))

    if inv.git and inv.git.hotspots:
        lines += [
            "",
            f"## Hotspots (most-changed files, last {_fmt(inv.git.hotspot_window)} commits)",
            "",
        ]
        lines += _table(["File", "Commits"], ((f"`{p}`", _fmt(n)) for p, n in inv.git.hotspots))
    if inv.git and inv.git.recent:
        lines += ["", "## Recent commits", ""]
        lines += [f"- {c}" for c in inv.git.recent]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description="Print a Markdown inventory of a repository.")
    parser.add_argument("repo", type=Path, help="path to the repository")
    parser.add_argument(
        "--hotspots", type=int, default=15, help="hotspot files to list (default 15)"
    )
    parser.add_argument(
        "--max-commits", type=int, default=2000, help="commits scanned for hotspots (default 2000)"
    )
    args = parser.parse_args(argv)
    repo: Path = args.repo.resolve()
    if not repo.is_dir():
        parser.error(f"not a directory: {repo}")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.write(
        render(build_inventory(repo, hotspots=args.hotspots, max_commits=args.max_commits))
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
