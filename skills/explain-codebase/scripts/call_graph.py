"""Trace what a Python function calls, or what calls it, and draw it as a Mermaid diagram.

Read-only, standard library only: the code is read with ``ast`` and never run. Calls are
resolved statically: functions in the same file, imported names (through re-exports), classes
(to their ``__init__``), ``module.function``, ``self.method`` and ``super().method`` (through
base classes), ``Class.method``, and methods on variables and attributes whose class shows in an
annotation or a constructor call (``engine = Engine(...)``, ``self.model: Model``). Calls through
anything else (callbacks, ``getattr``, untyped parameters) are left out, so a drawing shows the
calls you can be sure of, not every call that happens at run time.

usage:
  python call_graph.py <repo> --from FUNCTION [--depth 3] [--max-nodes 20]
                       [--style tree|sequence] [--callers]
      FUNCTION is src/engine.py:run_race, src/engine.py:Engine.run, src/engine.py:120 (the
      function around that line), src/main.py (its top-level code), or a unique name such as
      Engine.run. --callers draws what calls it instead of what it calls.
      --style spec writes a spec for diagram.py instead: a lane per file, numbered steps.
  python call_graph.py <repo> --list [TEXT] [--limit 30]
      functions whose path or name contains TEXT, the ones that make the most calls first:
      candidates for the spine and for flows worth tracing
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import logging
import sys
import warnings
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Literal

from code_graph import (
    GROUP_COLORS,
    PythonIndex,
    clean_label,
    common_folder,
    covers,
    python_candidates,
    python_index,
    relative_base,
    resolve_python,
    snapshot,
)
from repo_map import is_test_file, list_files

logger = logging.getLogger(__name__)

DEFAULT_DEPTH = 3
DEFAULT_MAX_NODES = 20  # past about twenty boxes a call diagram stops fitting on one screen
DEFAULT_LIMIT = 30
MAX_HOPS = 6  # re-exports and base classes followed before a name is given up on
MODULE_CODE = "<module>"  # the name given to a file's top-level code
SELF_NAMES = frozenset({"self", "cls"})
OPTIONAL = frozenset({"Optional", "typing.Optional"})

Key = tuple[str, str]  # (file, qualified name): "Engine.run", "run_race", "Engine", "<module>"
Kind = Literal["function", "class", "module"]
FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True, slots=True)
class Function:
    """A function, a method, a class (as the target of a constructor call) or top-level code."""

    path: str
    name: str
    line: int
    end: int
    kind: Literal["function", "class", "module"] = "function"

    @property
    def key(self) -> Key:
        return (self.path, self.name)


@dataclass(frozen=True, slots=True)
class CallGraph:
    """Every function, and the calls each one makes, in the order they appear in the code."""

    functions: Mapping[Key, Function]
    calls: Mapping[Key, tuple[tuple[Key, int], ...]]  # (callee, line of the call)
    unresolved: int = 0

    def callers(self) -> dict[Key, tuple[tuple[Key, int], ...]]:
        """For each function, who calls it and on which line, in file and line order."""
        found: dict[Key, list[tuple[Key, int]]] = defaultdict(list)
        for caller, callees in self.calls.items():
            for callee, line in callees:
                found[callee].append((caller, line))
        return {k: tuple(sorted(v, key=lambda c: (c[0][0], c[1]))) for k, v in found.items()}


@dataclass(frozen=True, slots=True)
class Ref:
    """What a name refers to: a module file, a function or method, or a class."""

    kind: Kind
    path: str
    name: str = ""

    @property
    def key(self) -> Key:
        return (self.path, self.name)


@dataclass(slots=True)
class ClassInfo:
    """A class: its methods, bases, and the types of attributes set on ``self``."""

    name: str
    line: int
    end: int
    methods: dict[str, FunctionNode]
    bases: list[ast.expr]
    attributes: dict[str, ast.expr] = field(default_factory=dict)


@dataclass(slots=True)
class ModuleInfo:
    """One parsed file: what it defines and what its imported names point at."""

    path: str
    tree: ast.Module
    functions: dict[str, FunctionNode]
    classes: dict[str, ClassInfo]
    bindings: dict[str, tuple[str, str | None]]  # local name -> (file, attribute or None)
    stars: list[str]  # files imported with "from x import *"


# ── Reading files ────────────────────────────────────────────────────────────────────────────


def import_bindings(
    path: str, tree: ast.Module, index: PythonIndex
) -> tuple[dict[str, tuple[str, str | None]], list[str]]:
    """Names a file imports from the repository, and the files it star-imports.

    ``import a.b`` binds the full dotted name; ``from pkg import name`` binds ``name`` to the
    submodule ``pkg/name.py`` when it exists, otherwise to the attribute ``name`` of ``pkg``.
    """
    bindings: dict[str, tuple[str, str | None]] = {}
    stars: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                module, _package = resolve_python(alias.name, path, index)
                if module:
                    bindings[alias.asname or alias.name] = (module, None)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                module, package = relative_base(path, node.level, node.module, index)
            elif node.module:
                module, package = resolve_python(node.module, path, index)
            else:
                continue
            if package is None and module and module.endswith("__init__.py"):
                package = str(PurePosixPath(module).parent)
            for alias in node.names:
                if alias.name == "*":
                    if module:
                        stars.append(module)
                    continue
                sub = (
                    next(
                        (c for c in python_candidates(package, alias.name) if c in index.files),
                        None,
                    )
                    if package is not None
                    else None
                )
                if sub:
                    bindings[alias.asname or alias.name] = (sub, None)
                elif module:
                    bindings[alias.asname or alias.name] = (module, alias.name)
    return bindings, stars


def _self_attribute(node: ast.expr) -> str | None:
    """``x`` for ``self.x``, otherwise None."""
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id in SELF_NAMES
    ):
        return node.attr
    return None


def _parameters(node: FunctionNode) -> list[ast.arg]:
    a = node.args
    return [*a.posonlyargs, *a.args, *a.kwonlyargs, *(x for x in (a.vararg, a.kwarg) if x)]


def class_info(node: ast.ClassDef) -> ClassInfo:
    """Methods, bases and attribute types of a class.

    An attribute's type comes from a class-level annotation (dataclass fields), an annotated
    ``self.x: T``, a constructor call ``self.x = T(...)``, or ``self.x = param`` where the
    parameter is annotated.
    """
    methods = {
        n.name: n for n in node.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    info = ClassInfo(node.name, node.lineno, node.end_lineno or node.lineno, methods, node.bases)
    for item in node.body:
        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            info.attributes.setdefault(item.target.id, item.annotation)
    for method in methods.values():
        params = {p.arg: p.annotation for p in _parameters(method) if p.annotation is not None}
        for sub in ast.walk(method):
            if isinstance(sub, ast.AnnAssign) and (name := _self_attribute(sub.target)):
                info.attributes.setdefault(name, sub.annotation)
            elif isinstance(sub, ast.Assign):
                for target in sub.targets:
                    if not (name := _self_attribute(target)):
                        continue
                    if isinstance(sub.value, ast.Call):
                        info.attributes.setdefault(name, sub.value.func)
                    elif isinstance(sub.value, ast.Name) and sub.value.id in params:
                        info.attributes.setdefault(name, params[sub.value.id])
    return info


def read_module(path: str, source: str, index: PythonIndex) -> ModuleInfo:
    """Parse one file. Raises SyntaxError or ValueError when it can't be parsed."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(source, filename=path)
    functions: dict[str, FunctionNode] = {}
    classes: dict[str, ClassInfo] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            functions[node.name] = node
        elif isinstance(node, ast.ClassDef):
            classes[node.name] = class_info(node)
    bindings, stars = import_bindings(path, tree, index)
    return ModuleInfo(path, tree, functions, classes, bindings, stars)


def dotted_text(node: ast.expr) -> str | None:
    """``a.b.c`` for a chain of attributes on a name, otherwise None."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and (base := dotted_text(node.value)):
        return f"{base}.{node.attr}"
    return None


def top_level_nodes(statements: Iterable[ast.stmt]) -> Iterator[ast.AST]:
    """Every node in top-level statements, without entering function or class bodies."""
    stack: list[ast.AST] = list(statements)
    while stack:
        node = stack.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


# ── Resolving names ──────────────────────────────────────────────────────────────────────────


class Resolver:
    """Works out what names, attributes and calls refer to across the repository's modules."""

    def __init__(self, modules: Mapping[str, ModuleInfo], index: PythonIndex) -> None:
        self.modules = modules
        self.index = index
        self.unresolved = 0

    def symbol(self, path: str, name: str, hops: int = 0) -> Ref | None:
        """What ``name`` means at the top level of the file ``path``, following re-exports."""
        module = self.modules.get(path)
        if module is None or hops > MAX_HOPS:
            return None
        if name in module.functions:
            return Ref("function", path, name)
        if name in module.classes:
            return Ref("class", path, name)
        if name in module.bindings:
            target, attribute = module.bindings[name]
            if attribute is None:
                return Ref("module", target)
            return self.symbol(target, attribute, hops + 1)
        for star in module.stars:
            if found := self.symbol(star, name, hops + 1):
                return found
        if PurePosixPath(path).name == "__init__.py":  # pkg.sub without importing sub first
            folder = str(PurePosixPath(path).parent)
            package = "" if folder == "." else folder
            sub = next((c for c in python_candidates(package, name) if c in self.index.files), None)
            if sub:
                return Ref("module", sub)
        return None

    def dotted(self, path: str, node: ast.expr) -> Ref | None:
        """What a name or attribute chain (``a.b.c``) refers to in the file ``path``."""
        if isinstance(node, ast.Name):
            return self.symbol(path, node.id)
        if not isinstance(node, ast.Attribute):
            return None
        text = dotted_text(node)
        bound = self.modules[path].bindings.get(text) if text else None
        if bound is not None and bound[1] is None:  # "import a.b" then "a.b"
            return Ref("module", bound[0])
        base = self.dotted(path, node.value)
        if base is None:
            return None
        if base.kind == "module":
            return self.symbol(base.path, node.attr)
        if base.kind == "class":
            return self.method(base, node.attr)
        return None

    def class_info(self, ref: Ref) -> ClassInfo | None:
        module = self.modules.get(ref.path)
        return module.classes.get(ref.name) if module and ref.kind == "class" else None

    def class_of(self, path: str, node: ast.expr | None) -> Ref | None:
        """The repository class a type expression names: ``Engine``, ``m.Engine``,
        ``"Engine"``, ``Engine | None`` or ``Optional[Engine]``."""
        if node is None:
            return None
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            try:
                node = ast.parse(node.value, mode="eval").body
            except SyntaxError:
                return None
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            return self.class_of(path, node.left) or self.class_of(path, node.right)
        if isinstance(node, ast.Subscript) and dotted_text(node.value) in OPTIONAL:
            return self.class_of(path, node.slice)
        ref = self.dotted(path, node)
        return ref if ref is not None and ref.kind == "class" else None

    def method(
        self, cls: Ref, name: str, hops: int = 0, *, inherited_only: bool = False
    ) -> Ref | None:
        """The method ``name`` of a class, looked up through its base classes."""
        info = self.class_info(cls)
        if info is None or hops > MAX_HOPS:
            return None
        if not inherited_only and name in info.methods:
            return Ref("function", cls.path, f"{cls.name}.{name}")
        for base in info.bases:
            parent = self.class_of(cls.path, base)
            if parent and (found := self.method(parent, name, hops + 1)):
                return found
        return None

    def attribute_type(self, cls: Ref, name: str, hops: int = 0) -> Ref | None:
        """The class of ``self.<name>`` on instances of ``cls``, when the code shows it."""
        info = self.class_info(cls)
        if info is None or hops > MAX_HOPS:
            return None
        if name in info.attributes:
            return self.class_of(cls.path, info.attributes[name])
        for base in info.bases:
            parent = self.class_of(cls.path, base)
            if parent and (found := self.attribute_type(parent, name, hops + 1)):
                return found
        return None

    def callee(
        self, path: str, func: ast.expr, cls: Ref | None, local: Mapping[str, Ref]
    ) -> Ref | None:
        """The function a call expression's callee refers to (a class means its constructor)."""
        ref: Ref | None = None
        if isinstance(func, ast.Name):
            ref = self.symbol(path, func.id)
        elif isinstance(func, ast.Attribute):
            owner = func.value
            if isinstance(owner, ast.Name) and owner.id in SELF_NAMES and cls:
                ref = self.method(cls, func.attr)
            elif (
                isinstance(owner, ast.Call)
                and isinstance(owner.func, ast.Name)
                and owner.func.id == "super"
                and cls
            ):
                ref = self.method(cls, func.attr, inherited_only=True)
            elif isinstance(owner, ast.Name) and owner.id in local:
                ref = self.method(local[owner.id], func.attr)
            elif (attribute := _self_attribute(owner)) and cls:
                owner_type = self.attribute_type(cls, attribute)
                ref = self.method(owner_type, func.attr) if owner_type else None
            elif isinstance(owner, ast.Call):
                owner_type = self.class_of(path, owner.func)
                ref = self.method(owner_type, func.attr) if owner_type else None
            else:
                ref = self.dotted(path, func)
        if ref is None or ref.kind == "module":
            return None
        if ref.kind == "class":  # a constructor runs __init__ (or a dataclass's __post_init__)
            return self.method(ref, "__init__") or self.method(ref, "__post_init__") or ref
        return ref

    def local_types(
        self, path: str, nodes: Sequence[ast.AST], params: Sequence[ast.arg]
    ) -> dict[str, Ref]:
        """Classes of local variables, from annotations and constructor calls."""
        types: dict[str, Ref] = {}

        def note(name: str, ref: Ref | None) -> None:
            if ref is not None:
                types.setdefault(name, ref)

        for p in params:
            note(p.arg, self.class_of(path, p.annotation))
        for node in nodes:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        note(target.id, self.class_of(path, node.value.func))
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                note(node.target.id, self.class_of(path, node.annotation))
            elif (
                isinstance(node, ast.withitem)
                and isinstance(node.optional_vars, ast.Name)
                and isinstance(node.context_expr, ast.Call)
            ):
                note(node.optional_vars.id, self.class_of(path, node.context_expr.func))
        return types

    def calls_in(
        self, path: str, nodes: Sequence[ast.AST], cls: Ref | None, params: Sequence[ast.arg] = ()
    ) -> tuple[tuple[Key, int], ...]:
        """The functions called among ``nodes``, each once, in the order they appear."""
        local = self.local_types(path, nodes, params)
        found: list[tuple[int, int, Key]] = []
        for node in nodes:
            if not isinstance(node, ast.Call):
                continue
            ref = self.callee(path, node.func, cls, local)
            if ref is None:
                self.unresolved += 1
            else:
                found.append((node.lineno, node.col_offset, ref.key))
        ordered: dict[Key, int] = {}
        for line, _col, key in sorted(found):
            ordered.setdefault(key, line)
        return tuple(ordered.items())


def _body_nodes(node: FunctionNode) -> list[ast.AST]:
    """Every node in a function's body (nested functions included), not its decorators."""
    return [sub for statement in node.body for sub in ast.walk(statement)]


def build_call_graph(
    repo: Path, *, include_tests: bool = False, exclude: Sequence[str] = ()
) -> CallGraph:
    """Read every Python file and resolve the calls each function makes."""
    all_files = [str(p) for p in list_files(repo)]
    index = python_index(all_files)
    prefixes = [e.strip("/") for e in exclude]
    modules: dict[str, ModuleInfo] = {}
    for f in all_files:
        pure = PurePosixPath(f)
        if pure.suffix != ".py" or any(covers(p, f) for p in prefixes):
            continue
        if not include_tests and is_test_file(pure):
            continue
        try:
            source = (repo / f).read_text(encoding="utf-8", errors="replace")
            modules[f] = read_module(f, source, index)
        except (OSError, SyntaxError, ValueError) as exc:
            logger.debug("skipping %s: %s", f, exc)
    resolver = Resolver(modules, index)
    functions: dict[Key, Function] = {}
    calls: dict[Key, tuple[tuple[Key, int], ...]] = {}
    for path, module in modules.items():
        for name, node in module.functions.items():
            fn = Function(path, name, node.lineno, node.end_lineno or node.lineno)
            functions[fn.key] = fn
            calls[fn.key] = resolver.calls_in(path, _body_nodes(node), None, _parameters(node))
        for cname, info in module.classes.items():
            functions[(path, cname)] = Function(path, cname, info.line, info.end, "class")
            cls = Ref("class", path, cname)
            for mname, node in info.methods.items():
                fn = Function(path, f"{cname}.{mname}", node.lineno, node.end_lineno or node.lineno)
                functions[fn.key] = fn
                calls[fn.key] = resolver.calls_in(path, _body_nodes(node), cls, _parameters(node))
        top = resolver.calls_in(path, list(top_level_nodes(module.tree.body)), None)
        if top:
            last = max((n.end_lineno or n.lineno for n in module.tree.body), default=1)
            functions[(path, MODULE_CODE)] = Function(path, MODULE_CODE, 1, last, "module")
            calls[(path, MODULE_CODE)] = top
    return CallGraph(functions, calls, resolver.unresolved)


# ── Choosing what to draw ────────────────────────────────────────────────────────────────────


def find_function(cg: CallGraph, spec: str) -> Key:
    """The function a ``--from`` value names. Raises LookupError with a helpful message."""
    spec = spec.strip().replace("\\", "/").removeprefix("./")
    if "::" in spec:
        path, name = spec.split("::", 1)
    elif ":" in spec:
        path, name = spec.rsplit(":", 1)
    elif spec.endswith(".py"):
        path, name = spec, ""
    else:
        path, name = "", spec
    if path and not any(f.path == path for f in cg.functions.values()):
        # A path can be shortened to its end ("engine.py") when only one file ends that way.
        ends = {f.path for f in cg.functions.values() if f.path.endswith("/" + path)}
        if len(ends) > 1:
            raise LookupError(f"{path} matches {len(ends)} files: {', '.join(sorted(ends)[:10])}")
        path = next(iter(ends), path)
    pool = [f for f in cg.functions.values() if not path or f.path == path]
    if path and not pool:
        raise LookupError(
            f"no Python code found in {path} (is the path relative to the repository root? "
            "test files are left out unless --include-tests is given)"
        )
    if not name:
        if (path, MODULE_CODE) in cg.functions:
            return (path, MODULE_CODE)
        raise LookupError(f"{path} makes no calls at the top level; name a function: {path}:NAME")
    if name.isdigit():
        line = int(name)
        around = [f for f in pool if f.kind != "class" and f.line <= line <= f.end]
        inner = [f for f in around if f.kind == "function"] or around
        if not inner:
            raise LookupError(f"no function around {path}:{line}")
        return max(inner, key=lambda f: f.line).key
    matches = [f for f in pool if f.name == name] or [
        f for f in pool if f.name.endswith("." + name)
    ]
    if len(matches) == 1:
        found = matches[0]
        init = (found.path, f"{found.name}.__init__")
        return init if found.kind == "class" and init in cg.functions else found.key
    if not matches:
        near = sorted(f"{f.path}:{f.name}" for f in pool if name.lower() in f.name.lower())[:10]
        hint = f"; similar: {', '.join(near)}" if near else ""
        raise LookupError(f"no function named {name}{hint}")
    listed = ", ".join(sorted(f"{f.path}:{f.name}" for f in matches)[:10])
    raise LookupError(f"{name} is ambiguous; use one of: {listed}")


@dataclass(frozen=True, slots=True)
class Step:
    """One drawn call. ``first`` marks the call where the callee is first reached (and expanded)."""

    caller: Key
    callee: Key
    line: int
    first: bool


@dataclass(frozen=True, slots=True)
class Trace:
    """The part of the call graph reached from one function."""

    start: Key
    nodes: tuple[Key, ...]
    steps: tuple[Step, ...]
    expanded: frozenset[Key]
    unexpanded: frozenset[Key]  # drawn functions that make calls which weren't followed
    beyond: int  # calls past the depth limit, not drawn
    hidden: int  # functions left out to stay within the node limit
    callers: bool
    depth: int


def trace(
    cg: CallGraph,
    start: Key,
    *,
    depth: int = DEFAULT_DEPTH,
    max_nodes: int = DEFAULT_MAX_NODES,
    callers: bool = False,
    classes: bool = False,
    hide: Sequence[str] = (),
) -> Trace:
    """Walk the calls from ``start`` (or the callers, with ``callers``) depth-first, in code order.

    Depth-first keeps the numbering close to the order things happen: a call's own calls come
    before the next call in the same function. Constructing a class that has no ``__init__``
    (a dataclass, a named tuple) is left out unless ``classes`` is set, and so is any function
    whose name contains one of the ``hide`` texts.
    """
    links = cg.callers() if callers else cg.calls

    def wanted(key: Key) -> bool:
        fn = cg.functions.get(key)
        return (
            fn is not None
            and (classes or fn.kind != "class")
            and not any(h and h in key[1] for h in hide)
        )

    nodes = [start]
    seen = {start}
    steps: list[Step] = []
    drawn: set[tuple[Key, Key]] = set()
    expanded: set[Key] = set()
    unexpanded: set[Key] = set()
    beyond = hidden = 0

    def visit(key: Key, level: int) -> None:
        nonlocal beyond, hidden
        nexts = [(other, line) for other, line in links.get(key, ()) if wanted(other)]
        if level >= depth:
            if nexts:
                unexpanded.add(key)
            beyond += sum(1 for other, _ in nexts if other not in seen)
            return
        expanded.add(key)
        for other, line in nexts:
            caller, callee = (other, key) if callers else (key, other)
            if other not in seen:
                if len(nodes) >= max_nodes:
                    hidden += 1
                    unexpanded.add(key)
                    continue
                seen.add(other)
                nodes.append(other)
                drawn.add((caller, callee))
                steps.append(Step(caller, callee, line, True))
                visit(other, level + 1)
            elif (caller, callee) not in drawn:
                drawn.add((caller, callee))
                steps.append(Step(caller, callee, line, False))

    visit(start, 0)
    return Trace(
        start,
        tuple(nodes),
        tuple(steps),
        frozenset(expanded),
        frozenset(unexpanded),
        beyond,
        hidden,
        callers,
        depth,
    )


# ── Drawing ──────────────────────────────────────────────────────────────────────────────────


def label(key: Key) -> str:
    """How a function appears in a diagram."""
    return "top-level code" if key[1] == MODULE_CODE else f"{key[1]}()"


def file_labels(paths: Sequence[str]) -> tuple[dict[str, str], str]:
    """Short names for files (relative to the folder they share) and that folder."""
    prefix = common_folder(paths)
    return {p: p.removeprefix(prefix + "/") if prefix else p for p in paths}, prefix


def _header(cg: CallGraph, tr: Trace, commit: str | None) -> list[str]:
    start = cg.functions[tr.start]
    what = "what calls" if tr.callers else "what"
    verb = "" if tr.callers else " calls"
    at = f" at {commit[:12]}" if commit else ""
    lines = [
        f"    %% drawn by call_graph.py{at}: {what} {start.path}:{start.name}{verb}, "
        f"{tr.depth} levels; static calls only"
    ]
    if not tr.callers:
        lines.append("    %% numbers give the order of the calls in the code, depth first")
    if tr.beyond:
        lines.append(f"    %% {tr.beyond} calls past the depth limit not drawn (raise --depth)")
    if tr.hidden:
        lines.append(f"    %% {tr.hidden} functions left out (raise --max-nodes)")
    return lines


def tree(cg: CallGraph, tr: Trace, commit: str | None = None) -> str:
    """A top-down flowchart: one box per function, framed by file, arrows from caller to callee.

    The start has a rounded shape and a thick border; a dashed border means the function makes
    calls that weren't drawn (past the depth or node limit).
    """
    ids = {k: f"f{i}" for i, k in enumerate(tr.nodes)}
    files = list(dict.fromkeys(k[0] for k in tr.nodes))
    names, prefix = file_labels(files)
    lines = ["flowchart TD", *_header(cg, tr, commit)]
    if prefix:
        lines.append(f"    %% file names are relative to {prefix}/")
    lines += [f"    %% {ids[k]}: {k[0]}:{cg.functions[k].line}" for k in tr.nodes]
    more = [k for k in tr.nodes if k in tr.unexpanded]
    for g, path in enumerate(files):
        lines.append(f'    subgraph s{g} ["{clean_label(names[path])}"]')
        for k in (k for k in tr.nodes if k[0] == path):
            left, right = ('(["', '"])') if k == tr.start else ('["', '"]')
            lines.append(f"        {ids[k]}{left}{clean_label(label(k))}{right}")
        lines.append("    end")
    for n, step in enumerate(tr.steps, 1):
        arrow = "-->" if tr.callers else f'-- "{n}" -->'
        lines.append(f"    {ids[step.caller]} {arrow} {ids[step.callee]}")
    for g, path in enumerate(files):
        color = GROUP_COLORS[g % len(GROUP_COLORS)]
        members = ",".join(ids[k] for k in tr.nodes if k[0] == path)
        lines.append(f"    classDef c{g} stroke:{color},stroke-width:2px")
        lines.append(f"    class {members} c{g}")
        lines.append(f"    style s{g} stroke:{color},stroke-width:1.5px")
    if more:
        lines.append("    classDef more stroke-dasharray:5 4")
        lines.append(f"    class {','.join(ids[k] for k in more)} more")
    lines.append("    classDef start stroke-width:4px")
    lines.append(f"    class {ids[tr.start]} start")
    return "```mermaid\n" + "\n".join(lines) + "\n```\n"


def sequence(cg: CallGraph, tr: Trace, commit: str | None = None) -> str:
    """A sequence diagram: one lifeline per file, calls numbered in order, nesting shown by
    activation bars. Only for what a function calls (``tr.callers`` is False)."""
    files = list(dict.fromkeys(k[0] for k in tr.nodes))
    names, prefix = file_labels(files)
    pid = {path: f"p{i}" for i, path in enumerate(files)}
    lines = ["sequenceDiagram", "    autonumber", *_header(cg, tr, commit)]
    if prefix:
        lines.append(f"    %% file names are relative to {prefix}/")
    lines += [f"    %% {pid[p]}: {p}" for p in files]
    lines += [f"    participant {pid[p]} as {clean_label(names[p])}" for p in files]
    lines.append(f"    Note over {pid[tr.start[0]]}: {clean_label(label(tr.start))}")
    children: dict[Key, list[Step]] = defaultdict(list)
    for step in tr.steps:
        children[step.caller].append(step)

    def emit(key: Key) -> None:
        for step in children[key]:
            source, target = pid[step.caller[0]], pid[step.callee[0]]
            lines.append(f"    {source}->>{target}: {clean_label(label(step.callee))}")
            if step.first and children[step.callee]:
                lines.append(f"    activate {target}")
                emit(step.callee)
                lines.append(f"    deactivate {target}")

    emit(tr.start)
    return "```mermaid\n" + "\n".join(lines) + "\n```\n"


DEPTH_TITLES = ("Starts here", "Calls directly", "Two calls deep", "Three calls deep")
FILE_COLORS = ("blue", "green", "orange", "purple", "yellow", "red", "grey")


def flow_spec(cg: CallGraph, tr: Trace) -> dict[str, object]:
    """The trace as a spec for diagram.py: a lane per call depth (the start, what it calls,
    what those call), a box per function coloured by its file, and the calls numbered in the
    order they happen. Rename the boxes for a reader and say in each what it does, then render.
    """
    depth = {tr.start: 0}
    for st in tr.steps:
        if st.first:
            parent, child = (st.callee, st.caller) if tr.callers else (st.caller, st.callee)
            depth[child] = depth[parent] + 1
    deepest = max(depth.values())

    def lane_index(k: Key) -> int:  # callers draw to the left of what they call
        return deepest - depth[k] if tr.callers else depth[k]

    def lane_title(i: int) -> str:
        level = deepest - i if tr.callers else i
        if tr.callers:
            return "The function" if level == 0 else f"Callers, {level} up"
        return DEPTH_TITLES[level] if level < len(DEPTH_TITLES) else f"{level} calls deep"

    files = list(dict.fromkeys(k[0] for k in tr.nodes))
    names, _prefix = file_labels(files)
    color = {p: FILE_COLORS[i % len(FILE_COLORS)] for i, p in enumerate(files)}
    ids = {k: f"f{i}" for i, k in enumerate(tr.nodes)}
    start = cg.functions[tr.start]
    title = f"Who calls {start.name}" if tr.callers else f"What {start.name} does, step by step"
    return {
        "title": title,
        "caption": f"Traced from {start.path}:{start.line} by call_graph.py; static calls only. "
        "Box colours show the file each function lives in.",
        "arrows": "calls",
        "order": "given",
        "lanes": [{"id": f"d{i}", "title": lane_title(i)} for i in range(deepest + 1)],
        "nodes": [
            {
                "id": ids[k],
                "title": label(k),
                "text": f"{names[k[0]]} · line {cg.functions[k].line}",
                "lane": f"d{lane_index(k)}",
                "path": f"{k[0]}:{cg.functions[k].line}",
                "color": color[k[0]],
            }
            for k in tr.nodes
        ],
        "edges": [
            {"from": ids[st.caller], "to": ids[st.callee], **({} if tr.callers else {"step": n})}
            for n, st in enumerate(tr.steps, 1)
        ],
    }


def listing(cg: CallGraph, text: str = "", limit: int = DEFAULT_LIMIT) -> str:
    """Functions matching ``text``, the ones making the most calls first."""
    used = Counter(callee for callees in cg.calls.values() for callee, _ in callees)
    rows = [
        f
        for f in cg.functions.values()
        if f.kind != "class" and text.lower() in f"{f.path}:{f.name}".lower()
    ]
    rows.sort(key=lambda f: (-len(cg.calls.get(f.key, ())), -used[f.key], f.path, f.line))
    out = ["calls  called by  function"]
    out += [
        f"{len(cg.calls.get(f.key, ())):>5}  {used[f.key]:>9}  {f.path}:{f.line}  {f.name}"
        for f in rows[:limit]
    ]
    if len(rows) > limit:
        out.append(f"... {len(rows) - limit} more (raise --limit, or give TEXT to filter)")
    return "\n".join(out) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Trace and draw Python call graphs, statically.")
    parser.add_argument("repo", type=Path)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument(
        "--from",
        dest="start",
        metavar="FUNCTION",
        help="path:function, path:Class.method, path:line, path (top-level code) or a unique name",
    )
    what.add_argument(
        "--list", nargs="?", const="", metavar="TEXT", help="list functions, busiest first"
    )
    parser.add_argument("--callers", action="store_true", help="draw what calls it instead")
    parser.add_argument(
        "--depth", type=int, default=DEFAULT_DEPTH, help="levels of calls to follow"
    )
    parser.add_argument("--max-nodes", type=int, default=DEFAULT_MAX_NODES)
    parser.add_argument(
        "--style",
        choices=("tree", "sequence", "spec"),
        default="tree",
        help="a Mermaid tree or sequence diagram, or a spec for diagram.py to draw",
    )
    parser.add_argument(
        "--hide", nargs="*", default=[], metavar="TEXT", help="leave out functions named like this"
    )
    parser.add_argument(
        "--classes",
        action="store_true",
        help="also draw constructing classes that have no __init__ (dataclasses, named tuples)",
    )
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="rows for --list")
    parser.add_argument("--include-tests", action="store_true", help="read test files too")
    parser.add_argument("--exclude", nargs="*", default=[], help="leave out paths under these")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.callers and args.style == "sequence":
        parser.error("--callers draws a tree; leave out --style sequence")
    repo: Path = args.repo.resolve()
    if not repo.is_dir():
        parser.error(f"not a directory: {repo}")
    cg = build_call_graph(repo, include_tests=args.include_tests, exclude=args.exclude)
    if args.list is not None:
        sys.stdout.write(listing(cg, args.list, args.limit))
        return 0
    try:
        start = find_function(cg, args.start)
    except LookupError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2
    tr = trace(
        cg,
        start,
        depth=args.depth,
        max_nodes=args.max_nodes,
        callers=args.callers,
        classes=args.classes,
        hide=args.hide,
    )
    if args.style == "spec":
        sys.stdout.write(json.dumps(flow_spec(cg, tr), indent=2) + "\n")
        return 0
    draw = sequence if args.style == "sequence" else tree
    sys.stdout.write(draw(cg, tr, snapshot(repo)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
