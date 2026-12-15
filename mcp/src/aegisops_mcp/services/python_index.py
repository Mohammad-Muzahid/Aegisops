"""Python code index built with the standard `ast` module.

Purpose:
    Symbols (modules, classes, functions, methods), imports, call sites, HTTP routes and tests of a repository,
    resolved to fully qualified names so graphs and impact analysis can be built on top.
Resolution rules (deterministic, in this order):
    1. `self.m()` inside a class → that class's method `m`; `p.m()` where parameter `p` is annotated with a
       class (also through `Annotated[...]` and module-level aliases, as FastAPI dependencies are) → `Class.m`;
       `self.a.m()` where `__init__` stored an annotated parameter in `self.a` → `Class.m`.
    2. A name imported with `from x import f` → `x.f`; `import x as y` then `y.f()` → `x.f`.
    3. A name defined in the same module.
    4. A name defined exactly once in the whole repository.
    Anything else stays unresolved and is reported as such rather than guessed.
Must not contain:
    LLM calls or execution of the analysed code.
"""

import ast
import builtins
import sys
from dataclasses import dataclass, field
from pathlib import Path

from aegisops_mcp.core.sandbox import walk

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "route", "api_route", "websocket"}


@dataclass
class Symbol:
    qualname: str  # package.module.Class.method
    name: str
    kind: str  # module, class, function, method
    file: str
    line: int
    end_line: int
    module: str
    is_test: bool = False
    route: str | None = None  # "GET /payments" when the function is an HTTP endpoint
    calls: list[str] = field(default_factory=list)  # raw call names as written
    param_types: dict[str, str] = field(default_factory=dict)  # parameter → annotated type name


@dataclass
class ModuleInfo:
    name: str
    file: str
    is_test: bool
    imports: dict[str, str] = field(default_factory=dict)  # local name → qualified target
    imported_modules: set[str] = field(default_factory=set)
    aliases: dict[str, str] = field(default_factory=dict)  # Service = Annotated[IncidentService, …]
    router_prefixes: dict[str, str] = field(default_factory=dict)  # router = APIRouter(prefix="/incidents")
    language: str = "python"  # or "javascript" (also TypeScript; see ts_index.py)
    exports: dict[str, str] = field(default_factory=dict)  # JS: exported name → local name
    reexports: dict[str, tuple[str, str]] = field(default_factory=dict)  # JS: name → (module, name there)
    star_exports: list[str] = field(default_factory=list)  # JS: export * from


@dataclass
class CodeIndex:
    root: Path
    symbols: dict[str, Symbol] = field(default_factory=dict)
    modules: dict[str, ModuleInfo] = field(default_factory=dict)
    by_name: dict[str, list[str]] = field(default_factory=dict)
    attr_types: dict[str, dict[str, str]] = field(default_factory=dict)  # class → {attribute: type name}
    parse_errors: list[str] = field(default_factory=list)

    def find(self, name: str) -> list[Symbol]:
        """Symbols matching a short name (`authenticate_user`) or a qualified suffix (`auth.authenticate_user`)."""
        if name in self.symbols:
            return [self.symbols[name]]
        short = name.rsplit(".", 1)[-1]
        return [self.symbols[q] for q in self.by_name.get(short, []) if q == name or q.endswith("." + name)]


def module_name(root: Path, path: Path) -> str:
    rel = path.relative_to(root).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[0] == "src" and len(parts) > 1:
        parts = parts[1:]
    if parts[-1] == "__init__":
        parts = parts[:-1] or [root.name]
    return ".".join(parts)


def _is_test_file(relative: Path) -> bool:
    return relative.name.startswith("test_") or relative.name.endswith("_test.py") or "tests" in relative.parts


def _call_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _call_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    if isinstance(node, ast.Call):
        return _call_name(node.func)
    return None


def _type_name(node: ast.expr | None) -> str | None:
    """`X`, `pkg.X`, `Annotated[X, ...]`, `X | None` → the class name written for X."""
    if node is None:
        return None
    if isinstance(node, ast.Subscript):
        base = _call_name(node.value)
        if base and base.rsplit(".", 1)[-1] == "Annotated" and isinstance(node.slice, ast.Tuple):
            return _type_name(node.slice.elts[0])
        return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _type_name(node.left) or _type_name(node.right)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return _call_name(node)


def _route(decorators: list[ast.expr], prefixes: dict[str, str]) -> str | None:
    for deco in decorators:
        if isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute) and deco.func.attr in HTTP_METHODS:
            owner = deco.func.value.id if isinstance(deco.func.value, ast.Name) else ""
            first = deco.args[0] if deco.args else None
            path = first.value if isinstance(first, ast.Constant) and isinstance(first.value, str) else ""
            method = deco.func.attr.upper() if deco.func.attr not in ("route", "api_route") else "ANY"
            return f"{method} {prefixes.get(owner, '')}{path}".strip()
    return None


class _Visitor(ast.NodeVisitor):
    def __init__(self, index: CodeIndex, module: ModuleInfo, rel: str) -> None:
        self.index, self.module, self.rel = index, module, rel
        self.stack: list[str] = []
        self.current: Symbol | None = None

    def _add(self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef, kind: str) -> Symbol:
        qual = ".".join([self.module.name, *self.stack, node.name])
        sym = Symbol(
            qualname=qual, name=node.name, kind=kind, file=self.rel, line=node.lineno,
            end_line=node.end_lineno or node.lineno, module=self.module.name,
            is_test=self.module.is_test and node.name.startswith("test"),
            route=_route(node.decorator_list, self.module.router_prefixes) if kind != "class" else None,
        )  # fmt: skip
        self.index.symbols[qual] = sym
        self.index.by_name.setdefault(node.name, []).append(qual)
        return sym

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._add(node, "class")
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        in_class = bool(self.stack) and self.stack[-1][:1].isupper()
        sym = self._add(node, "method" if in_class else "function")
        for arg in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]:
            if type_name := _type_name(arg.annotation):
                sym.param_types[arg.arg] = type_name
        outer, self.current = self.current, sym
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()
        self.current = outer

    visit_FunctionDef = _function
    visit_AsyncFunctionDef = _function

    def visit_Assign(self, node: ast.Assign) -> None:
        target = node.targets[0] if len(node.targets) == 1 else None
        if not self.stack and isinstance(target, ast.Name):
            if isinstance(node.value, ast.Subscript) and (type_name := _type_name(node.value)):
                self.module.aliases[target.id] = type_name
            if isinstance(node.value, ast.Call) and (_call_name(node.value.func) or "").endswith("APIRouter"):
                for kw in node.value.keywords:
                    if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        self.module.router_prefixes[target.id] = kw.value.value
        # self.attr = param  inside __init__: remember the parameter's annotated type for the attribute
        current = self.current
        if (
            current is not None and current.name == "__init__" and isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Name) and target.value.id == "self"
            and isinstance(node.value, ast.Name) and node.value.id in current.param_types
        ):  # fmt: skip
            cls = current.qualname.rsplit(".", 1)[0]
            self.index.attr_types.setdefault(cls, {})[target.attr] = current.param_types[node.value.id]
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        name = _call_name(node.func)
        if name and self.current:
            self.current.calls.append(name)
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            local = alias.asname or alias.name.split(".")[0]
            self.module.imports[local] = alias.name if alias.asname else local
            self.module.imported_modules.add(alias.name)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        base = node.module or ""
        if node.level:  # relative import: resolve against this module's package
            parts = self.module.name.split(".")
            package = parts if self.rel.endswith("__init__.py") else parts[:-1]
            keep = package[: len(package) - (node.level - 1)]
            base = ".".join([*keep, base] if base else keep)
        for alias in node.names:
            self.module.imports[alias.asname or alias.name] = f"{base}.{alias.name}" if base else alias.name
        self.module.imported_modules.add(base)


def build_index(root: Path, max_files: int, max_bytes: int) -> CodeIndex:
    index = CodeIndex(root=root)
    for path in walk(root, max_files, (".py",)):
        rel = str(path.relative_to(root))
        if path.stat().st_size > max_bytes:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=rel)
        except SyntaxError as exc:
            index.parse_errors.append(f"{rel}:{exc.lineno}: {exc.msg}")
            continue
        info = ModuleInfo(name=module_name(root, path), file=rel, is_test=_is_test_file(path.relative_to(root)))
        index.modules[info.name] = info
        index.symbols[info.name] = Symbol(info.name, info.name.rsplit(".", 1)[-1], "module", rel, 1, 1, info.name)
        _Visitor(index, info, rel).visit(tree)
    _link_source_folders(index)
    return index


def _link_source_folders(index: CodeIndex) -> None:
    """Code below a subfolder is imported by a shorter name: `shop.cart` for backend/src/shop/cart.py.

    Python finds it because backend/src, or the folder the program starts in, is on its path. Here a folder counts as
    such a starting point when it is not a package itself and is called src or lib, or contains the importing file.
    """
    short: dict[str, list[tuple[list[str], str]]] = {}  # import name → (starting folder, module)
    for name in index.modules:
        parts = name.split(".")
        for cut in range(1, len(parts)):
            if ".".join(parts[:cut]) not in index.modules and parts[cut] not in sys.stdlib_module_names:
                short.setdefault(".".join(parts[cut:]), []).append((parts[:cut], name))

    def full(importer: list[str], target: str) -> str:
        parts = target.split(".")
        for end in range(len(parts), 0, -1):
            head = ".".join(parts[:end])
            if head in index.modules:
                return target
            near = [
                (_shared(start, importer), name) for start, name in short.get(head, [])
                if start[-1] in ("src", "lib") or importer[: len(start)] == start
            ]  # fmt: skip
            best = [name for depth, name in near if depth == max(near)[0]]
            if len(best) == 1:
                return ".".join([best[0], *parts[end:]])
            if best:
                return target  # two projects have it and neither is nearer: left unresolved
        return target

    for module in index.modules.values():
        folder = module.name.split(".")
        module.imports = {local: full(folder, target) for local, target in module.imports.items()}
        module.imported_modules = {full(folder, target) for target in module.imported_modules}


def _shared(a: list[str], b: list[str]) -> int:
    return next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))


def _member(owner: str | None, rest: str) -> str | None:
    return f"{owner}.{rest.split('.', maxsplit=1)[0]}" if owner else None


def _candidate(index: CodeIndex, module: ModuleInfo | None, caller: Symbol, raw: str) -> str | None:  # noqa: PLR0911
    head, _, rest = raw.partition(".")
    if head == "self" and rest and caller.kind == "method":
        cls = caller.qualname.rsplit(".", 1)[0]
        attr, _, method = rest.partition(".")
        typed = index.attr_types.get(cls, {}).get(attr)
        if method and module and typed:
            return _member(_qualify(index, module, typed), method)
        return _member(cls, rest)
    if rest and module and head in caller.param_types:
        found = _member(_qualify(index, module, caller.param_types[head]), rest)
        if found in index.symbols:
            return found
    if module and head in module.imports:
        return module.imports[head] + (f".{rest}" if rest else "")
    if rest:
        return None
    # the scopes Python itself looks in: inside this function, the functions around it, then the module
    scope = caller.qualname
    while scope.startswith(caller.module):
        inside = index.symbols.get(scope)
        if f"{scope}.{raw}" in index.symbols and not (inside and inside.kind == "class"):
            return f"{scope}.{raw}"
        if scope == caller.module:
            break
        scope = scope.rpartition(".")[0]
    if hasattr(builtins, raw):
        return None
    # left over: a name that came in with `from x import *`; only when one Python function in the project has it
    candidates = [
        q for q in index.by_name.get(raw, [])
        if index.symbols[q].kind == "function" and index.modules[index.symbols[q].module].language == "python"
    ]  # fmt: skip
    return candidates[0] if len(candidates) == 1 else None


def resolve_call(index: CodeIndex, caller: Symbol, raw: str) -> str | None:
    """Qualified name of the function `raw` refers to inside `caller`, or None when it cannot be told."""
    found = _candidate(index, index.modules.get(caller.module), caller, raw)
    return found if found in index.symbols else None


def _qualify(index: CodeIndex, module: ModuleInfo, type_name: str) -> str | None:
    """Qualified class name for a type written in `module` (follows one alias and the imports)."""
    type_name = module.aliases.get(type_name, type_name)
    head, _, rest = type_name.partition(".")
    if head in module.imports:
        qual = module.imports[head] + (f".{rest}" if rest else "")
    else:
        qual = f"{module.name}.{type_name}"
    return qual if qual in index.symbols and index.symbols[qual].kind == "class" else None
