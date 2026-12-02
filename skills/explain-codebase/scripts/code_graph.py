"""Map how a repository's modules depend on each other, draw it, and check drawn diagrams.

Read-only, standard library only. It reads import statements and never runs code:
Python (through ``ast``), JavaScript and TypeScript, Go, and Java and Kotlin (through patterns).

usage:
  python code_graph.py summary <repo> [--depth N]
      modules, what depends on what, the core and the orchestrators, import cycles
  python code_graph.py mermaid <repo> [--depth N] [--focus PATH] [--max-nodes N]
                       [--labels auto|all|none]
      a Mermaid diagram drawn from real imports; arrows name what flows (imported symbols)
  python code_graph.py verify <docs> --repo <repo> [--strict]
      check that the boxes and arrows in the documents' flowcharts match real paths and imports

``--depth`` sets the granularity: a node is the first N parts of a path, so 1 is top-level
folders, 2 is their subfolders, and a large number gives single files. The default picks the
shallowest depth that shows at least four connected modules.
"""

from __future__ import annotations

import argparse
import ast
import io
import itertools
import json
import logging
import re
import sys
import warnings
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from check_refs import Severity, collect_documents, load_document
from repo_map import (
    is_test_file,
    list_files,
    package_json_entry_points,
    pyproject_entry_points,
    run_git,
)

logger = logging.getLogger(__name__)

PY_SUFFIXES = frozenset({".py", ".pyi"})
JS_SUFFIXES = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte")
JVM_SUFFIXES = frozenset({".java", ".kt", ".kts"})
# Absolute Python imports are tried from these folders, as well as from the importer's own
# folder (the way scripts import their neighbours) and any folder holding a project manifest.
PY_ROOT_NAMES = ("", "src", "lib", "python")
MANIFESTS = frozenset({"pyproject.toml", "setup.py", "setup.cfg"})
MAX_DEPTH = 8
MIN_CONNECTED_MODULES = 4
# Above this share of all files, one module is too coarse to explain anything.
MAX_MODULE_SHARE = 0.5
DEFAULT_MAX_NODES = 12
MAX_ENTRY_NODES = 2  # entry points shown in an unfocused diagram; the rest is architecture
MAX_EDGE_LABEL_CHARS = 30  # two names longer than this together get shortened to one
MAX_LABELLED_EDGES = 20  # past this many arrows, labels make a drawing too wide to read
CORE_HINTS = 5
# (at least this many imports, arrow width): coupling you can see before reading labels.
EDGE_WIDTHS = ((10, "5px"), (4, "3.5px"), (2, "2.5px"))
# Border colours that read on both light and dark backgrounds (blue, amber, green, purple, red,
# cyan, pink, lime); groups beyond eight reuse them in order.
GROUP_COLORS = (
    "#3b82f6",
    "#f59e0b",
    "#10b981",
    "#a855f7",
    "#ef4444",
    "#06b6d4",
    "#ec4899",
    "#84cc16",
)

JS_IMPORT = re.compile(
    r"""(?:\bimport\s+(?:type\s+)?(?P<clause>[\w$*{}\s,]+?)\s+from\s*|\bimport\s*|"""
    r"""\bexport\s+(?:type\s+)?[\w$*{}\s,]*?\s+from\s*|\brequire\(\s*|\bimport\(\s*)"""
    r"""["'](?P<spec>[^"'\n]+)["']"""
)
GO_IMPORT_BLOCK = re.compile(r"\bimport\s*\((?P<body>.*?)\)", re.DOTALL)
GO_IMPORT_LINE = re.compile(r'\bimport\s+(?:[\w.]+\s+)?"(?P<path>[^"]+)"')
GO_QUOTED = re.compile(r'"(?P<path>[^"]+)"')
GO_MODULE = re.compile(r"^module\s+(\S+)", re.MULTILINE)
JVM_IMPORT = re.compile(
    r"^\s*import\s+(?:static\s+)?(?P<name>[\w.]+)(?:\.\*)?\s*;?\s*$", re.MULTILINE
)
JSON_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.DOTALL)
JSON_TRAILING_COMMA = re.compile(r",(\s*[}\]])")

# Mermaid flowchart parsing, enough for the shapes and arrows the templates use.
SHAPE = re.compile(
    r"(?P<id>[A-Za-z_]\w*)\s*(?:\[\[(?P<a>.*?)\]\]|\[\((?P<b>.*?)\)\]|\(\[(?P<c>.*?)\]\)|"
    r"\(\((?P<d>.*?)\)\)|\[(?P<e>.*?)\]|\((?P<f>.*?)\)|\{\{(?P<g>.*?)\}\}|\{(?P<h>.*?)\})"
)
PIPE_LABEL = re.compile(r"\|[^|]*\|")
INLINE_LABEL = re.compile(r'(?:--|==|-\.)\s*(?:"[^"]*"|[^-=.>"|][^>"|]*?)\s*(-->|==>|\.->)')
ARROW = re.compile(r"\s*(?:<?-{2,}>|<?={2,}>|<?-\.+->|-{2,}[xo]|-{3,}|-\.+-)\s*")
NON_EDGE_LINE = re.compile(
    r"^\s*(?:flowchart|graph|subgraph|end\b|classDef|class\s|style\s|linkStyle|click\s|direction\s)"
)
LABEL_SPLIT = re.compile(r"<br\s*/?>|[\s,·()\[\]{}\"'`]+")
# "%% n0: src/engine.py" maps box n0 to a path; "%% f2: src/engine.py:120" also to a line.
NODE_PATH_COMMENT = re.compile(r"^\s*%%\s*([A-Za-z_]\w*)\s*:\s*(\S+?)(?::(\d+)(?:-\d+)?)?/?\s*$")


@dataclass(frozen=True, slots=True)
class Import:
    """One import: ``source`` file imports ``target`` (a file, or a folder for Go packages)."""

    source: str
    target: str
    names: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Graph:
    """Every resolved import between the repository's own files.

    ``entries`` are files the project's manifests declare as commands or entry points.
    """

    files: tuple[str, ...]
    imports: tuple[Import, ...]
    skipped: Mapping[str, int] = field(default_factory=dict)
    entries: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Edge:
    """A dependency between two modules, with how often and what is imported."""

    source: str
    target: str
    count: int
    names: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ModuleGraph:
    """The file graph grouped into modules at one depth."""

    depth: int
    sizes: Mapping[str, int]
    edges: tuple[Edge, ...]
    entries: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class DiagramFinding:
    """A problem in a drawn diagram."""

    severity: Severity
    doc: Path
    line: int
    kind: str
    detail: str


# ── Reading imports ────────────────────────────────────────────────────────────────────────


def _read(repo: Path, path: str) -> str:
    try:
        return (repo / path).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        logger.debug("cannot read %s: %s", path, exc)
        return ""


def python_roots(files: Iterable[str]) -> list[str]:
    """Folders absolute Python imports may start from."""
    present = {str(PurePosixPath(f).parent) for f in files}
    roots = [
        r
        for r in PY_ROOT_NAMES
        if r == "" or r in present or any(p.startswith(r + "/") for p in present)
    ]
    for f in files:
        p = PurePosixPath(f)
        if p.name in MANIFESTS and str(p.parent) != ".":
            roots += [str(p.parent), f"{p.parent}/src"]
    return list(dict.fromkeys(roots))


def python_candidates(base: str, dotted: str) -> list[str]:
    stem = "/".join(part for part in (base, dotted.replace(".", "/")) if part)
    return [f"{stem}.py", f"{stem}.pyi", f"{stem}/__init__.py"]


@dataclass(frozen=True, slots=True)
class PythonIndex:
    """What Python import resolution needs to know about the repository."""

    roots: tuple[str, ...]
    files: frozenset[str]
    dirs: frozenset[str]


def python_index(files: Sequence[str]) -> PythonIndex:
    dirs = {str(p) for f in files for p in PurePosixPath(f).parents if str(p) != "."}
    return PythonIndex(tuple(python_roots(files)), frozenset(files), frozenset(dirs))


def _bases(importer: str, index: PythonIndex) -> list[str]:
    own_dir = str(PurePosixPath(importer).parent)
    return list(dict.fromkeys((own_dir if own_dir != "." else "", *index.roots)))


def resolve_python(dotted: str, importer: str, index: PythonIndex) -> tuple[str | None, str | None]:
    """The module file and the package folder an absolute import names (either may be None)."""
    for base in _bases(importer, index):
        stem = "/".join(p for p in (base, dotted.replace(".", "/")) if p)
        module = next((c for c in python_candidates(base, dotted) if c in index.files), None)
        package = stem if stem in index.dirs else None
        if module or package:
            return module, package
    return None, None


def relative_base(
    importer: str, level: int, module: str | None, index: PythonIndex
) -> tuple[str | None, str | None]:
    base = PurePosixPath(importer).parent
    for _ in range(level - 1):
        base = base.parent
    base_str = "" if str(base) == "." else str(base)
    if not module:
        init = f"{base_str}/__init__.py".lstrip("/")
        return (init if init in index.files else None), base_str
    stem = "/".join(p for p in (base_str, module.replace(".", "/")) if p)
    found = next((c for c in python_candidates(base_str, module) if c in index.files), None)
    return found, (stem if stem in index.dirs else None)


def python_imports(path: str, source: str, index: PythonIndex) -> list[Import]:
    """Imports of one Python file that resolve to files in the repository.

    ``from package import name`` points at ``package/name.py`` when that submodule exists,
    otherwise at the package or module itself. Raises SyntaxError for unparsable files.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)  # e.g. old invalid escape sequences
        tree = ast.parse(source, filename=path)
    found: list[Import] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                module, _package = resolve_python(alias.name, path, index)
                if module and module != path:
                    found.append(Import(path, module, (alias.name.rsplit(".", 1)[-1],)))
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                module, package = relative_base(path, node.level, node.module, index)
            elif node.module:
                module, package = resolve_python(node.module, path, index)
            else:
                continue
            if package is None and module and module.endswith("__init__.py"):
                package = str(PurePosixPath(module).parent)
            names = [a.name for a in node.names if a.name != "*"]
            rest: list[str] = []
            for name in names:
                sub = (
                    next((c for c in python_candidates(package, name) if c in index.files), None)
                    if package is not None
                    else None
                )
                if sub and sub != path:
                    found.append(Import(path, sub, (name,)))
                else:
                    rest.append(name)
            if module and module != path and (rest or not names):
                found.append(Import(path, module, tuple(rest)))
    return found


def js_names(clause: str | None) -> tuple[str, ...]:
    """Imported names from an import clause such as ``Default, { a, b as c }``."""
    if not clause:
        return ()
    names: list[str] = []
    braces = re.search(r"\{([^}]*)\}", clause)
    if braces:
        for part in braces.group(1).split(","):
            name = part.strip().removeprefix("type ").split(" as ")[0].strip()
            if name:
                names.append(name)
    outside = re.sub(r"\{[^}]*\}", "", clause)
    for raw in outside.split(","):
        part = raw.strip()
        if part.startswith("* as "):
            names.append(part.removeprefix("* as ").strip())
        elif part and part not in {"*", "type"}:
            names.append(part)
    return tuple(names)


def load_js_aliases(repo: Path) -> list[tuple[str, str]]:
    """``paths`` aliases from tsconfig.json or jsconfig.json, as (prefix, replacement) pairs."""
    for name in ("tsconfig.json", "jsconfig.json"):
        text = _read(repo, name)
        if not text:
            continue
        try:
            data = json.loads(JSON_TRAILING_COMMA.sub(r"\1", JSON_COMMENT.sub("", text)))
        except json.JSONDecodeError as exc:
            logger.debug("cannot parse %s: %s", name, exc)
            continue
        options = data.get("compilerOptions", {}) if isinstance(data, dict) else {}
        base = str(options.get("baseUrl", ".")).strip("./")
        aliases = []
        for pattern, targets in (options.get("paths") or {}).items():
            if isinstance(targets, list) and targets:
                prefix = str(pattern).removesuffix("*")
                replacement = str(targets[0]).removesuffix("*").removeprefix("./")
                aliases.append((prefix, "/".join(p for p in (base, replacement) if p)))
        return aliases
    return []


def _normalize(path: PurePosixPath) -> str:
    parts: list[str] = []
    for part in path.parts:
        if part == "..":
            if parts:
                parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


def resolve_js(
    spec: str, importer: str, aliases: Sequence[tuple[str, str]], known: frozenset[str]
) -> str | None:
    """The repository file a JS/TS import specifier refers to, or None for packages."""
    if spec.startswith("."):
        base = _normalize(PurePosixPath(importer).parent / spec)
    else:
        mapped = next(
            (rep + spec.removeprefix(pre) for pre, rep in aliases if spec.startswith(pre)), None
        )
        if mapped is None and spec.startswith("@/"):
            mapped = "src/" + spec.removeprefix("@/")
        if mapped is None:
            return None
        base = _normalize(PurePosixPath(mapped))
    stem = re.sub(r"\.(c|m)?jsx?$", "", base)
    candidates = [
        base,
        *(stem + s for s in JS_SUFFIXES),
        *(f"{base}/index{s}" for s in JS_SUFFIXES),
        base + ".json",
    ]
    return next((c for c in candidates if c in known), None)


def js_imports(
    path: str, source: str, aliases: Sequence[tuple[str, str]], known: frozenset[str]
) -> list[Import]:
    """Imports of one JS/TS file that resolve to files in the repository."""
    found = []
    for match in JS_IMPORT.finditer(source):
        target = resolve_js(match.group("spec"), path, aliases, known)
        if target and target != path:
            found.append(Import(path, target, js_names(match.group("clause"))))
    return found


def go_imports(path: str, source: str, module: str, known_dirs: frozenset[str]) -> list[Import]:
    """Imports of one Go file that point at packages inside this module."""
    paths = [m.group("path") for m in GO_IMPORT_LINE.finditer(source)]
    for block in GO_IMPORT_BLOCK.finditer(source):
        paths += [m.group("path") for m in GO_QUOTED.finditer(block.group("body"))]
    own = str(PurePosixPath(path).parent)
    found = []
    for imported in dict.fromkeys(paths):
        if imported.startswith(module + "/"):
            target = imported.removeprefix(module + "/")
            if target in known_dirs and target != own:
                found.append(Import(path, target, (target.rsplit("/", 1)[-1],)))
    return found


def jvm_index(files: Iterable[str]) -> dict[str, str]:
    """Fully qualified class name suffixes (at least two parts) -> file."""
    index: dict[str, list[str]] = defaultdict(list)
    for f in files:
        parts = list(PurePosixPath(f).with_suffix("").parts)
        for i in range(len(parts) - 1):
            index[".".join(parts[i:])].append(f)
    return {k: v[0] for k, v in index.items() if len(v) == 1}


def jvm_imports(path: str, source: str, index: Mapping[str, str]) -> list[Import]:
    """Imports of one Java/Kotlin file that resolve to classes in the repository."""
    found = []
    for match in JVM_IMPORT.finditer(source):
        name = match.group("name")
        target = index.get(name)
        if target and target != path:
            found.append(Import(path, target, (name.rsplit(".", 1)[-1],)))
    return found


def build_graph(repo: Path, *, include_tests: bool = False, exclude: Sequence[str] = ()) -> Graph:
    """Read every supported source file and resolve its imports within the repository.

    Tests are left out by default: they import everything, which hides the architecture.
    ``exclude`` drops paths under the given prefixes (for example ``legacy``).
    """
    all_files = [str(p) for p in list_files(repo)]
    known = frozenset(all_files)
    prefixes = [e.strip("/") for e in exclude]
    files = [
        f
        for f in all_files
        if (include_tests or not is_test_file(PurePosixPath(f)))
        and not any(covers(p, f) for p in prefixes)
    ]
    py_index = python_index(all_files)
    aliases = load_js_aliases(repo)
    go_module_match = GO_MODULE.search(_read(repo, "go.mod"))
    go_module = go_module_match.group(1) if go_module_match else None
    go_dirs = frozenset(str(PurePosixPath(f).parent) for f in all_files if f.endswith(".go"))
    jvm = jvm_index(f for f in all_files if PurePosixPath(f).suffix in JVM_SUFFIXES)
    kept = frozenset(files)
    analysed: list[str] = []
    imports: list[Import] = []
    skipped: Counter[str] = Counter()
    for f in files:
        suffix = PurePosixPath(f).suffix.lower()
        if suffix in PY_SUFFIXES:
            try:
                imports += python_imports(f, _read(repo, f), py_index)
            except (SyntaxError, ValueError) as exc:
                logger.debug("skipping %s: %s", f, exc)
                skipped["Python (could not parse)"] += 1
                continue
        elif suffix in JS_SUFFIXES:
            imports += js_imports(f, _read(repo, f), aliases, known)
        elif suffix == ".go" and go_module and not f.endswith("_test.go"):
            imports += go_imports(f, _read(repo, f), go_module, go_dirs)
        elif suffix in JVM_SUFFIXES:
            imports += jvm_imports(f, _read(repo, f), jvm)
        else:
            continue
        analysed.append(f)
    # Keep only imports between kept files (Go targets are package folders, kept if any file is).
    internal = [
        i
        for i in imports
        if i.target in kept or (i.target not in known and any(covers(i.target, f) for f in kept))
    ]
    entries = declared_entries(repo, all_files, py_index, aliases, known)
    return Graph(tuple(analysed), tuple(dict.fromkeys(internal)), dict(skipped), entries)


def declared_entries(
    repo: Path,
    files: Sequence[str],
    index: PythonIndex,
    aliases: Sequence[tuple[str, str]],
    known: frozenset[str],
) -> frozenset[str]:
    """Files that pyproject.toml scripts or package.json bin/main point at."""
    found: set[str] = set()
    for manifest in (
        f for f in files if PurePosixPath(f).name in {"pyproject.toml", "package.json"}
    ):
        folder = str(PurePosixPath(manifest).parent)
        text = _read(repo, manifest)
        if manifest.endswith("pyproject.toml"):
            for target in pyproject_entry_points(text).values():
                module, _package = resolve_python(target.split(":")[0].strip(), manifest, index)
                if module:
                    found.add(module)
        else:
            for target in package_json_entry_points(text).values():
                if not target.startswith("npm run"):
                    spec = "./" + target.removeprefix("./")
                    resolved = resolve_js(
                        spec,
                        f"{folder}/package.json" if folder != "." else "package.json",
                        aliases,
                        known,
                    )
                    if resolved:
                        found.add(resolved)
    return frozenset(found)


# ── Grouping into modules ────────────────────────────────────────────────────────────────────


def node_of(path: str, depth: int) -> str:
    """The module a path belongs to at a depth: its first ``depth`` parts."""
    return "/".join(path.split("/")[:depth])


def module_graph(graph: Graph, depth: int) -> ModuleGraph:
    """Group files into modules and count the imports between them."""
    sizes = Counter(node_of(f, depth) for f in graph.files)
    counts: Counter[tuple[str, str]] = Counter()
    names: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for imp in graph.imports:
        key = (node_of(imp.source, depth), node_of(imp.target, depth))
        if key[0] == key[1]:
            continue
        counts[key] += 1
        names[key].update(imp.names)
    edges = tuple(
        Edge(a, b, n, tuple(name for name, _ in names[(a, b)].most_common()))
        for (a, b), n in sorted(counts.items())
    )
    for edge in edges:
        sizes.setdefault(edge.target, 0)
    entries = frozenset(node_of(f, depth) for f in graph.entries)
    return ModuleGraph(depth, dict(sizes), edges, entries)


def auto_depth(graph: Graph) -> int:
    """The shallowest depth where at least four modules are connected and no single module holds
    more than half the files (a "src" folder holding everything says nothing)."""
    deepest = min(max((len(f.split("/")) for f in graph.files), default=1), MAX_DEPTH)
    fallback: int | None = None
    for depth in range(1, deepest + 1):
        mg = module_graph(graph, depth)
        connected = {n for e in mg.edges for n in (e.source, e.target)}
        if len(connected) < MIN_CONNECTED_MODULES:
            continue
        fallback = fallback or depth
        if max(mg.sizes.values(), default=0) <= len(graph.files) * MAX_MODULE_SHARE:
            return depth
    return fallback or deepest


def fan(mg: ModuleGraph) -> tuple[Counter[str], Counter[str]]:
    """How many modules depend on each module (fan-in), and how many each depends on (fan-out)."""
    fan_in: Counter[str] = Counter()
    fan_out: Counter[str] = Counter()
    for e in mg.edges:
        fan_in[e.target] += 1
        fan_out[e.source] += 1
    return fan_in, fan_out


def cycles(mg: ModuleGraph) -> list[list[str]]:
    """Groups of modules that import each other in a loop (strongly connected components)."""
    adjacency: dict[str, list[str]] = defaultdict(list)
    for e in mg.edges:
        adjacency[e.source].append(e.target)
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    found: list[list[str]] = []
    counter = 0

    def visit(start: str) -> None:
        nonlocal counter
        work: list[tuple[str, Iterator[str]]] = [(start, iter(adjacency[start]))]
        index[start] = low[start] = counter
        counter += 1
        stack.append(start)
        on_stack.add(start)
        while work:
            node, children = work[-1]
            child = next(children, None)
            if child is None:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    component = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                        if member == node:
                            break
                    if len(component) > 1:
                        found.append(sorted(component))
            elif child not in index:
                index[child] = low[child] = counter
                counter += 1
                stack.append(child)
                on_stack.add(child)
                work.append((child, iter(adjacency[child])))
            elif child in on_stack:
                low[node] = min(low[node], index[child])

    for node in sorted(set(mg.sizes) | set(adjacency)):
        if node not in index:
            visit(node)
    return sorted(found)


# ── Output ───────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ModuleRow:
    """One module in the summary table."""

    module: str
    files: int
    used_by: int
    uses: int
    top_names: tuple[str, ...]


def module_rows(mg: ModuleGraph) -> list[ModuleRow]:
    """Every module, most depended-on first, with what is most imported from it."""
    fan_in, fan_out = fan(mg)
    imported: dict[str, Counter[str]] = defaultdict(Counter)
    for e in mg.edges:
        imported[e.target].update(dict.fromkeys(e.names, e.count))
    return [
        ModuleRow(
            m,
            mg.sizes[m],
            fan_in[m],
            fan_out[m],
            tuple(n for n, _ in imported[m].most_common(3)),
        )
        for m in sorted(mg.sizes, key=lambda m: (-fan_in[m], -fan_out[m], m))
    ]


def summary(repo: Path, graph: Graph, mg: ModuleGraph) -> str:
    """The dependency structure as Markdown, for the investigation notes."""
    fan_in, fan_out = fan(mg)
    lines = [
        f"# Module map: {repo.name}",
        "",
        f"- {len(graph.files)} source files analysed, {len(graph.imports)} imports between them, "
        f"grouped at depth {mg.depth} into {len(mg.sizes)} modules.",
    ]
    lines += [f"- Skipped: {n} files ({kind})" for kind, n in graph.skipped.items()]
    lines += [
        "",
        "| Module | Files | Used by | Uses | Most imported from it |",
        "|---|---|---|---|---|",
    ]
    for row in module_rows(mg):
        top = ", ".join(f"`{n}`" for n in row.top_names) or "-"
        lines.append(f"| `{row.module}` | {row.files} | {row.used_by} | {row.uses} | {top} |")
    core = [m for m, _ in fan_in.most_common(CORE_HINTS)]
    hubs = [m for m, _ in fan_out.most_common(CORE_HINTS)]
    lines += ["", "**Core** (most depended on): " + (", ".join(f"`{m}`" for m in core) or "none")]
    lines += [
        "**Orchestrators** (depend on the most): " + (", ".join(f"`{m}`" for m in hubs) or "none")
    ]
    entry = sorted(m for m in mg.sizes if fan_out[m] and not fan_in[m])
    lines += [
        "**Nothing imports these** (entry points, scripts or tests): "
        + (", ".join(f"`{m}`" for m in entry) or "none")
    ]
    loops = cycles(mg)
    lines += ["", "## Import cycles", ""]
    lines += [f"- {' ↔ '.join(f'`{m}`' for m in loop)}" for loop in loops] or [
        "- none at this depth"
    ]
    return "\n".join(lines) + "\n"


def clean_label(text: str) -> str:
    """Text safe inside a quoted Mermaid label."""
    return re.sub(r"[\"|;#<>]", "", text)


def common_folder(paths: Iterable[str]) -> str:
    """The deepest folder every path is inside ("" if none, or if it would leave a path empty)."""
    split = [p.split("/") for p in paths]
    if len(split) < 2:
        return ""
    shared: list[str] = []
    for parts in zip(*split, strict=False):
        if len(set(parts)) != 1:
            break
        shared.append(parts[0])
    while shared and any(len(s) <= len(shared) for s in split):
        shared.pop()
    return "/".join(shared)


def edge_label(edge: Edge) -> str:
    """What flows along an arrow: one or two imported names, public ones first, kept short."""
    if not edge.names:
        return f"{edge.count} import{'s' if edge.count != 1 else ''}"
    ranked = sorted(edge.names, key=lambda n: n.startswith("_"))  # stable: keeps frequency order
    shown = [clean_label(ranked[0])]
    if len(ranked) > 1 and len(shown[0]) + len(ranked[1]) <= MAX_EDGE_LABEL_CHARS:
        shown.append(clean_label(ranked[1]))
    more = len(ranked) - len(shown)
    return ", ".join(shown) + (f" +{more}" if more else "")


def select_nodes(
    mg: ModuleGraph, max_nodes: int, focus: str | None
) -> tuple[list[str], set[str], int]:
    """The modules worth drawing, the focus modules, and how many connected ones were left out.

    Without a focus: modules others depend on come first (the architecture), then at most
    ``MAX_ENTRY_NODES`` entry points (nothing imports them), preferring the ones the project's
    manifests declare as commands, then those with the most outgoing imports.
    """
    fan_in, fan_out = fan(mg)
    if focus:
        focus = focus.strip("/")
        centre = {m for m in mg.sizes if covers(focus, m)}
        neighbours = {e.target for e in mg.edges if e.source in centre} | {
            e.source for e in mg.edges if e.target in centre
        }
        pool = sorted(
            centre | neighbours, key=lambda m: (m not in centre, -fan_in[m], -fan_out[m], m)
        )
        return pool[:max_nodes], centre, max(0, len(pool) - max_nodes)
    used = sorted((m for m in mg.sizes if fan_in[m]), key=lambda m: (-fan_in[m], -fan_out[m], m))
    entries = sorted(
        (m for m in mg.sizes if fan_out[m] and not fan_in[m]),
        key=lambda m: (m not in mg.entries, -fan_out[m], m),
    )
    pool = used + entries
    chosen = used[: max_nodes - min(MAX_ENTRY_NODES, len(entries))]
    chosen += entries[: max_nodes - len(chosen)]
    return chosen, set(), len(pool) - len(chosen)


def edge_width(count: int) -> str | None:
    """Stroke width for an arrow carrying ``count`` imports; None keeps Mermaid's default."""
    for threshold, width in EDGE_WIDTHS:
        if count >= threshold:
            return width
    return None


def style_lines(groups: Mapping[str, Sequence[str]], ids: Mapping[str, str]) -> list[str]:
    """One border colour per top-level folder, so related boxes read as a family.

    Colour goes on borders only: fills would fight the reader's light or dark theme.
    """
    lines = []
    for k, (_group, members) in enumerate(sorted(g for g in groups.items() if g[0])):
        color = GROUP_COLORS[k % len(GROUP_COLORS)]
        lines.append(f"    classDef c{k} stroke:{color},stroke-width:2px")
        lines.append(f"    class {','.join(ids[m] for m in members)} c{k}")
    return lines


def weight_lines(counts: Sequence[int]) -> list[str]:
    """``linkStyle`` lines that make arrows carrying more imports visibly heavier."""
    by_width: dict[str, list[int]] = defaultdict(list)
    for index, count in enumerate(counts):
        if (width := edge_width(count)) is not None:
            by_width[width].append(index)
    return [
        f"    linkStyle {','.join(str(i) for i in indexes)} stroke-width:{width}"
        for width, indexes in sorted(by_width.items())
    ]


def mermaid(
    mg: ModuleGraph,
    *,
    focus: str | None = None,
    max_nodes: int = DEFAULT_MAX_NODES,
    commit: str | None = None,
    labels: bool | None = None,
) -> str:
    """A flowchart of the module graph.

    Arrows point from importer to imported and name what flows (the imported symbols); heavier
    coupling draws a thicker arrow. Boxes show how many files a module holds and how many modules
    use it, and boxes from the same top-level folder share a border colour. Each box's path is
    kept in a ``%% id: path`` comment, which the checker and the HTML edition read.

    ``labels`` None means automatic: arrows are labelled unless there are more than
    ``MAX_LABELLED_EDGES``, where labels would make the drawing too wide to read.
    """
    chosen, centre, hidden = select_nodes(mg, max_nodes, focus)
    kept = set(chosen)
    fan_in, _fan_out = fan(mg)
    # A focused view draws the focus's own relations, not those among its neighbours.
    edges = [
        e
        for e in mg.edges
        if e.source in kept
        and e.target in kept
        and (not centre or e.source in centre or e.target in centre)
    ]
    ids = {m: f"n{i}" for i, m in enumerate(sorted(kept))}
    prefix = common_folder(kept)
    show_labels = len(edges) <= MAX_LABELLED_EDGES if labels is None else labels
    lines = ["flowchart LR"]
    note = f" at {commit[:12]}" if commit else ""
    lines.append(
        f"    %% drawn by code_graph.py from imports{note}; arrows point from importer to imported"
    )
    if prefix:
        lines.append(f"    %% labels are relative to {prefix}/")
    if hidden:
        lines.append(f"    %% {hidden} less-connected modules left out; use --max-nodes or --focus")
    if not show_labels:
        lines.append(
            f"    %% {len(edges)} arrows, so they are not labelled; use --focus for a closer view"
        )
    lines += [f"    %% {ids[m]}: {m}" for m in sorted(kept)]

    def shown(m: str) -> str:
        return m.removeprefix(prefix + "/") if prefix else m

    groups: dict[str, list[str]] = defaultdict(list)
    for m in sorted(kept):
        name = shown(m)
        groups[name.split("/")[0] if "/" in name else ""].append(m)
        facts = [f"{mg.sizes[m]} files"] if mg.sizes.get(m, 0) > 1 else []
        if fan_in[m]:
            facts.append(f"used by {fan_in[m]}")
        detail = f"<br/>{', '.join(facts)}" if facts else ""
        # Declared entry points nothing imports get a rounded "stadium" shape.
        left, right = ('(["', '"])') if m in mg.entries and not fan_in[m] else ('["', '"]')
        lines.append(f"    {ids[m]}{left}{clean_label(name)}{detail}{right}")
    for e in edges:
        arrow = f' -- "{edge_label(e)}" --> ' if show_labels else " --> "
        lines.append(f"    {ids[e.source]}{arrow}{ids[e.target]}")
    lines += weight_lines([e.count for e in edges])
    # Colours only help when boxes come from more than one top-level folder. (Folder frames
    # were tried: with arrows crossing between folders they double the drawing's height.)
    if len([g for g in groups if g]) > 1:
        lines += style_lines(groups, ids)
    if centre & kept and kept - centre:
        lines.append("    classDef focus stroke-width:4px")
        lines.append("    class " + ",".join(ids[m] for m in sorted(centre & kept)) + " focus")
    return "```mermaid\n" + "\n".join(lines) + "\n```\n"


# ── Checking drawn diagrams ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Flowchart:
    """Nodes (id -> label), edges (source id, target id, doc line) and explicit node paths.

    ``paths`` come from comment lines such as ``%% n0: server/services/search.py``, which map a
    box with a friendly label ("Search service") to the code it stands for, so it can be checked.
    """

    nodes: Mapping[str, str]
    edges: tuple[tuple[str, str, int], ...]
    paths: Mapping[str, str] = field(default_factory=dict)
    lines: Mapping[str, int] = field(default_factory=dict)


def parse_flowchart(lines: Sequence[str], first_line: int) -> Flowchart | None:
    """Parse a Mermaid flowchart; None for other diagram types."""
    comments = [m for ln in lines if (m := NODE_PATH_COMMENT.match(ln))]
    paths = {m.group(1): m.group(2) for m in comments}
    node_lines = {m.group(1): int(m.group(3)) for m in comments if m.group(3)}
    body = [ln.split("%%", 1)[0] for ln in lines]
    header = next((ln.strip() for ln in body if ln.strip()), "")
    if not re.match(r"^(flowchart|graph)\b", header):
        return None
    nodes: dict[str, str] = {}
    edges: list[tuple[str, str, int]] = []
    for offset, raw in enumerate(body):
        if not raw.strip() or NON_EDGE_LINE.match(raw):
            continue
        line = INLINE_LABEL.sub(r"\1", PIPE_LABEL.sub("", raw))
        for match in SHAPE.finditer(line):
            label = next(
                (g for g in match.group("a", "b", "c", "d", "e", "f", "g", "h") if g is not None),
                "",
            )
            nodes[match.group("id")] = label.strip().strip('"')
        plain = SHAPE.sub(lambda m: m.group("id"), line)
        segments = [[i.strip() for i in seg.split("&") if i.strip()] for seg in ARROW.split(plain)]
        for left, right in itertools.pairwise(segments):
            for a in left:
                for b in right:
                    if re.fullmatch(r"[A-Za-z_]\w*", a) and re.fullmatch(r"[A-Za-z_]\w*", b):
                        nodes.setdefault(a, a)
                        nodes.setdefault(b, b)
                        edges.append((a, b, first_line + 1 + offset))
    return Flowchart(nodes, tuple(edges), paths, node_lines)


def label_paths(label: str, repo: Path) -> tuple[str | None, list[str]]:
    """The repository path a node label names (if any), and path-like words that don't exist."""
    missing: list[str] = []
    for token in LABEL_SPLIT.split(label):
        candidate = token.removeprefix("./").rstrip(":;.,")
        looks_like_path = "/" in candidate or re.search(r"\.[A-Za-z]{1,5}$", candidate)
        if not candidate or not looks_like_path or "://" in candidate:
            continue
        cleaned = candidate.rstrip("/")
        if cleaned and (repo / cleaned).exists():
            return cleaned, missing
        if "/" in candidate:
            missing.append(candidate)
    return None, missing


def line_in_file(path: Path, line: int) -> bool:
    """True when ``path`` is a file with at least ``line`` lines."""
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            return line >= 1 and sum(1 for _ in handle) >= line
    except OSError:
        return False


def covers(prefix: str, path: str) -> bool:
    """True when ``path`` is ``prefix`` or inside it."""
    return path == prefix or path.startswith(prefix.rstrip("/") + "/")


def depends(graph: Graph, a: str, b: str) -> bool:
    """True when some file under ``a`` imports something under ``b``.

    Importing a Python package runs its ``__init__.py``, so what that file imports (the names a
    package re-exports) counts too.
    """
    reexports: dict[str, set[str]] = defaultdict(set)
    for imp in graph.imports:
        if PurePosixPath(imp.source).name == "__init__.py":
            reexports[imp.source].add(imp.target)
    frontier = [imp.target for imp in graph.imports if covers(a, imp.source)]
    seen: set[str] = set()
    while frontier:
        target = frontier.pop()
        if target in seen:
            continue
        seen.add(target)
        if covers(b, target) or covers(target, b):
            return True
        frontier += reexports.get(target, ())
    return False


def verify(docs: Path, repo: Path, graph: Graph) -> tuple[list[DiagramFinding], list[str]]:
    """Check every flowchart in the documents against the repository; returns findings and notes."""
    findings: list[DiagramFinding] = []
    drawn: set[str] = set()
    for path in collect_documents(docs, repo):
        doc = load_document(path)
        for block in doc.blocks:
            if block.language != "mermaid":
                continue
            chart = parse_flowchart(block.lines, block.start)
            if chart is None:
                continue
            mapped: dict[str, str] = {}
            for node_id, label in chart.nodes.items():
                explicit = chart.paths.get(node_id)
                if explicit is not None:
                    found, missing = (
                        (explicit, []) if (repo / explicit).exists() else (None, [explicit])
                    )
                else:
                    found, missing = label_paths(label, repo)
                if found:
                    mapped[node_id] = found
                    drawn.add(found)
                    line_no = chart.lines.get(node_id)
                    if line_no is not None and not line_in_file(repo / found, line_no):
                        findings.append(
                            DiagramFinding(
                                Severity.ERROR,
                                path,
                                block.start,
                                "bad-node-line",
                                f"{node_id}: {found} has no line {line_no}",
                            )
                        )
                for word in missing:
                    findings.append(
                        DiagramFinding(
                            Severity.ERROR,
                            path,
                            block.start,
                            "missing-node-path",
                            f"{node_id}: {word}",
                        )
                    )
            for a, b, line in chart.edges:
                pa, pb = mapped.get(a), mapped.get(b)
                if not pa or not pb or pa == pb:
                    continue
                if not any(covers(pa, f) for f in graph.files) or not any(
                    covers(pb, f) for f in graph.files
                ):
                    continue  # one end isn't analysable source (a data store, docs, config)
                if depends(graph, pa, pb):
                    continue
                if depends(graph, pb, pa):
                    detail = f"{pa} → {pb}: the import goes the other way ({pb} imports {pa})"
                    findings.append(
                        DiagramFinding(Severity.WARNING, path, line, "reversed-edge", detail)
                    )
                else:
                    detail = (
                        f"{pa} → {pb}: no import found; if it's a runtime link "
                        "(HTTP, queue, event, injection), say so in the arrow's label"
                    )
                    findings.append(
                        DiagramFinding(Severity.WARNING, path, line, "unverified-edge", detail)
                    )
    mg = module_graph(graph, auto_depth(graph))
    fan_in, _ = fan(mg)
    notes = [
        f"core module `{m}` (used by {n} modules) appears in no diagram"
        for m, n in fan_in.most_common(CORE_HINTS)
        if n > 1 and not any(covers(m, d) or covers(d, m) for d in drawn)
    ]
    return findings, notes


# ── Command line ─────────────────────────────────────────────────────────────────────────────


def snapshot(repo: Path) -> str | None:
    head = run_git(repo, "rev-parse", "HEAD")
    return head.strip() if head else None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Module dependency map, diagrams from imports, diagram checks."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("summary", "mermaid", "verify"):
        p = sub.add_parser(name)
        if name == "verify":
            p.add_argument("docs", type=Path)
            p.add_argument("--repo", type=Path, required=True)
            p.add_argument("--strict", action="store_true", help="exit with 1 on warnings too")
        else:
            p.add_argument("repo", type=Path)
            p.add_argument("--depth", type=int, help="path parts per module (default: automatic)")
        if name == "mermaid":
            p.add_argument("--focus", help="show this module and its direct neighbours")
            p.add_argument("--max-nodes", type=int, default=DEFAULT_MAX_NODES)
            p.add_argument(
                "--labels",
                choices=("auto", "all", "none"),
                default="auto",
                help=f"label arrows (auto: unless there are more than {MAX_LABELLED_EDGES})",
            )
        p.add_argument("--include-tests", action="store_true", help="count test files too")
        p.add_argument(
            "--exclude", nargs="*", default=[], help="leave out paths under these prefixes"
        )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    repo: Path = args.repo.resolve()
    if not repo.is_dir():
        parser.error(f"not a directory: {repo}")
    graph = build_graph(repo, include_tests=args.include_tests, exclude=args.exclude)
    if args.command == "verify":
        docs: Path = args.docs.resolve()
        findings, notes = verify(docs, repo, graph)
        base = docs if docs.is_dir() else docs.parent
        for f in sorted(
            findings, key=lambda f: (f.severity is not Severity.ERROR, str(f.doc), f.line)
        ):
            where = (
                f.doc.relative_to(base).as_posix()
                if f.doc.is_relative_to(base)
                else f.doc.as_posix()
            )
            sys.stdout.write(f"{f.severity:<8} {where}:{f.line}  {f.kind}: {f.detail}\n")
        for note in notes:
            sys.stdout.write(f"NOTE     {note}\n")
        errors = sum(f.severity is Severity.ERROR for f in findings)
        warnings_count = len(findings) - errors
        sys.stdout.write(
            f"diagram check: {errors} errors, {warnings_count} warnings, {len(notes)} notes\n"
        )
        return 1 if errors or (args.strict and findings) else 0
    mg = module_graph(graph, args.depth or auto_depth(graph))
    if args.command == "summary":
        sys.stdout.write(summary(repo, graph, mg))
    else:
        labels = {"auto": None, "all": True, "none": False}[args.labels]
        sys.stdout.write(
            mermaid(
                mg,
                focus=args.focus,
                max_nodes=args.max_nodes,
                commit=snapshot(repo),
                labels=labels,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
