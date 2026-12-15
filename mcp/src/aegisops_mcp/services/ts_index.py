"""JavaScript and TypeScript code index built with Tree-sitter, in the same form as the Python one.

Purpose:
    Functions, classes, methods, React components, imports, calls, HTTP routes (Express-like and Next.js) and
    tests, so the call graph, import graph, architecture and impact analysis cover JS and TS files as well.
Resolution rules (deterministic, in this order):
    1. `this.m()` → the method of the enclosing class.
    2. A name defined in an enclosing function or in the same file; `x.m()` where `x = new Foo()` → `Foo.m`.
    3. A name imported (ES modules, `require`, tsconfig path aliases, re-exports) → the symbol in that file.
    4. A top-level function defined exactly once in the repository (files that share globals through script tags).
    `<Component />` counts as a call; a function passed on as a value (`onClick={save}`) counts when rule 1 to 3
    finds it. Anything else stays unresolved and is reported as such rather than guessed.
Must not contain:
    LLM calls or execution of the analysed code.
"""

import json
import re
from pathlib import Path

import tree_sitter_javascript as tsjs
import tree_sitter_typescript as tsts
from tree_sitter import Language, Node, Parser

from aegisops_mcp.core.sandbox import walk
from aegisops_mcp.services.python_index import CodeIndex, ModuleInfo, Symbol

_JS = Language(tsjs.language())
_TS = Language(tsts.language_typescript())
_LANGS = {".js": _JS, ".jsx": _JS, ".mjs": _JS, ".cjs": _JS, ".ts": _TS, ".mts": _TS, ".cts": _TS,
          ".tsx": Language(tsts.language_tsx())}  # fmt: skip
SUFFIXES = tuple(_LANGS)
_FUNCTIONS = ("arrow_function", "function_expression", "generator_function", "function")
_DECLARATIONS = ("function_declaration", "generator_function_declaration")
_CLASSES = ("class_declaration", "abstract_class_declaration", "class")
_VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "all"}
_NEXT_VERBS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
_SERVER = re.compile(r"(^|\.)(app|server|fastify|\w*router|\w*routes?)$", re.I)  # not axios.get, api.get
# calls that give back the function they are given, so the result carries the name: not `list.find(() => …)`
_WRAPPER = re.compile(
    r"(^|\.)(memo|forwardRef|useCallback|observer|debounce|throttle|once|cache|lazy|dynamic|catchAsync|wrap\w*|with[A-Z]\w*"
    r"|\w*[hH]andler)$"
)
_TEST_CALL = re.compile(r"^(test|it)(\.\w+)?$")
_TEST_FILE = re.compile(r"\.(test|spec)\.\w+$|(^|/)(__tests__|tests?|e2e)/")


def _text(node: Node | None) -> str:
    return node.text.decode(errors="replace") if node is not None and node.text else ""


def _string(node: Node | None) -> str | None:
    return _text(node)[1:-1] if node is not None and node.type in ("string", "template_string") else None


def _dotted(node: Node | None) -> str | None:
    """`a`, `a.b`, `this.a.b` as written; None when the start is not a plain name."""
    if node is None:
        return None
    if node.type in ("identifier", "this", "property_identifier", "type_identifier"):
        return _text(node)
    if node.type in ("member_expression", "nested_identifier"):
        parts = [c for c in node.children if c.is_named]
        base = _dotted(node.child_by_field_name("object") or (parts[0] if parts else None))
        last = node.child_by_field_name("property") or (parts[-1] if parts else None)
        return f"{base}.{_text(last)}" if base else None
    if node.type in ("non_null_expression", "parenthesized_expression", "await_expression"):
        return _dotted(next((c for c in node.children if c.is_named), None))
    return None


def _args(call: Node) -> list[Node]:
    box = call.child_by_field_name("arguments")
    return [c for c in box.children if c.is_named and c.type != "comment"] if box is not None else []


def _function_in(node: Node | None) -> Node | None:
    """The function in `() => …`, `memo(() => …)`, `forwardRef(function X() …)`."""
    if node is None:
        return None
    if node.type in _FUNCTIONS:
        return node
    if node.type == "call_expression" and _WRAPPER.search(_dotted(node.child_by_field_name("function")) or ""):
        return next((f for a in _args(node)[:1] if (f := _function_in(a)) is not None), None)
    return None


class _Aliases:
    """Import paths → files of the repository (relative paths and tsconfig/jsconfig `paths`)."""

    def __init__(self, root: Path, files: set[str]) -> None:
        self.root, self.files = root, files
        self._configs: dict[Path, list[tuple[str, Path]]] = {}

    def _config(self, folder: Path) -> list[tuple[str, Path]]:
        if folder not in self._configs:
            found: list[tuple[str, Path]] = []
            for name in ("tsconfig.json", "jsconfig.json"):
                try:
                    raw = (folder / name).read_text(encoding="utf-8", errors="replace")
                    raw = re.sub(r"^\s*//.*$", "", raw, flags=re.M)
                    options = json.loads(re.sub(r",(\s*[}\]])", r"\1", raw)).get("compilerOptions", {})
                    base = folder / options.get("baseUrl", ".")
                    for key, targets in options.get("paths", {}).items():
                        found += [(key.removesuffix("*"), base / t.removesuffix("*")) for t in targets]
                except (OSError, ValueError, AttributeError, TypeError):
                    continue
            self._configs[folder] = found
        return self._configs[folder]

    def resolve(self, importer: Path, source: str) -> str | None:
        """Repository-relative file an import refers to, or None for packages and unknown paths."""
        if source.startswith("."):
            return self._file(importer.parent / source)
        for folder in importer.parents:
            for prefix, target in self._config(folder):
                if source.startswith(prefix) and (hit := self._file(target / source[len(prefix) :])):
                    return hit
            if folder == self.root:
                break
        return None

    def _file(self, path: Path) -> str | None:
        # plain text normalisation: nothing on disk is touched, and only files already listed can match
        parts: list[str] = []
        for part in path.parts:
            if part == "..":
                parts = parts[:-1]
            elif part != ".":
                parts.append(part)
        clean = Path(*parts)
        if not clean.is_relative_to(self.root):
            return None
        rel = str(clean.relative_to(self.root))
        stem = re.sub(r"\.[cm]?jsx?$", "", rel)  # TypeScript sources are imported as "./x.js"
        options = [
            rel,
            *(rel + s for s in SUFFIXES),
            *(stem + s for s in SUFFIXES),
            *(f"{rel}/index{s}" for s in SUFFIXES),
        ]
        return next((o for o in options if o in self.files), None)


def _next_route(rel: str) -> tuple[str, str] | None:
    """("route" | "page" | "api", URL) for files whose place makes them a Next.js address."""
    parts = rel.split("/")
    stem = parts[-1].rsplit(".", 1)[0]
    if "app" in parts[:-1] and stem in ("route", "page"):
        inside = parts[parts.index("app") + 1 : -1]
        return stem, "/" + "/".join(p for p in inside if not p.startswith(("(", "@")))
    if "pages" in parts[:-1]:
        inside = parts[parts.index("pages") + 1 : -1] + ([] if stem == "index" else [stem])
        if inside[:1] == ["api"]:
            return "api", "/" + "/".join(inside)
    return None


class _File:
    def __init__(self, index: CodeIndex, module: ModuleInfo, names: dict[str, str], aliases: _Aliases) -> None:
        self.index, self.module, self.names, self.aliases = index, module, names, aliases
        self.path = index.root / module.file

    # ---------------------------------------------------------------- symbols
    def add(
        self, name: str, kind: str, node: Node, stack: list[str], route: str | None = None, test: bool = False
    ) -> Symbol:
        qual = ".".join([self.module.name, *stack, name])
        line = node.start_point[0] + 1
        if qual in self.index.symbols:  # the same name twice in one scope
            qual = f"{qual}#{line}"
        sym = Symbol(qual, name, kind, self.module.file, line, node.end_point[0] + 1, self.module.name, test, route)
        self.index.symbols[qual] = sym
        self.index.by_name.setdefault(name, []).append(qual)
        return sym

    def function(self, name: str, node: Node, stack: list[str], kind: str = "function", route: str | None = None,
                 test: bool = False) -> Symbol:  # fmt: skip
        sym = self.add(name, kind, node, stack, route, test)
        for child in node.children:
            self.visit(child, [*stack, name], sym)
        return sym

    # ---------------------------------------------------------------- imports and exports
    def target(self, source: str) -> str | None:
        file = self.aliases.resolve(self.path, source)
        name = self.names.get(file) if file else None
        self.module.imported_modules.add(name or source)
        return name

    def bind(self, local: str, module: str | None, name: str | None) -> None:
        self.module.imports[local] = f"{module}\n{name or ''}" if module else ""  # "" = an outside package

    def import_statement(self, node: Node) -> None:
        source = _string(node.child_by_field_name("source"))
        if source is None:
            return
        module = self.target(source)
        for clause in (c for c in node.children if c.type == "import_clause"):
            for part in clause.children:
                if part.type == "identifier":
                    self.bind(_text(part), module, "default")
                elif part.type == "namespace_import":
                    self.bind(_text(part.children[-1]), module, None)
                elif part.type == "named_imports":
                    for spec in (s for s in part.children if s.type == "import_specifier"):
                        name = _text(spec.child_by_field_name("name"))
                        self.bind(_text(spec.child_by_field_name("alias")) or name, module, name)

    def require(self, left: Node | None, source: str) -> None:
        module = self.target(source)
        if left is None:
            return
        if left.type == "identifier":
            self.bind(_text(left), module, None)
        elif left.type == "object_pattern":
            for part in left.children:
                if part.type == "shorthand_property_identifier_pattern":
                    self.bind(_text(part), module, _text(part))
                elif part.type == "pair_pattern":
                    self.bind(_text(part.child_by_field_name("value")), module, _text(part.child_by_field_name("key")))

    def export_statement(self, node: Node, stack: list[str], current: Symbol) -> None:
        source = _string(node.child_by_field_name("source"))
        specs = [
            (_text(s.child_by_field_name("name")), _text(s.child_by_field_name("alias")))
            for c in node.children if c.type == "export_clause" for s in c.children if s.type == "export_specifier"
        ]  # fmt: skip
        if source is not None:
            module = self.target(source)
            if module and specs:
                self.module.reexports.update({alias or name: (module, name) for name, alias in specs})
            elif module:
                self.module.star_exports.append(module)
            return
        self.module.exports.update({alias: name for name, alias in specs if alias})
        value = node.child_by_field_name("value") or node.child_by_field_name("declaration")
        if any(c.type == "default" for c in node.children) and value is not None:
            self.default_export(value, stack, current)
        else:
            for child in node.children:
                self.visit(child, stack, current)

    def default_export(self, value: Node, stack: list[str], current: Symbol) -> None:
        name = _text(value.child_by_field_name("name"))
        inner = _function_in(value)
        if value.type == "identifier":
            self.module.exports["default"] = _text(value)
        elif name:
            self.module.exports["default"] = name
            self.visit(value, stack, current)
        elif value.type in _FUNCTIONS or value.type in _DECLARATIONS or inner is not None:
            self.function("default", inner or value, stack)
        else:
            if value.type == "call_expression":  # export default memo(Page)
                first = next((a for a in _args(value) if a.type == "identifier"), None)
                if first is not None:
                    self.module.exports["default"] = _text(first)
            self.visit(value, stack, current)

    def common_js(self, left: str, right: Node, stack: list[str], current: Symbol) -> bool:
        """`exports.x = …`, `module.exports = …`. True when handled."""
        if left == "module.exports":
            if right.type == "identifier":
                self.module.exports["default"] = _text(right)
            elif right.type == "object":
                for pair in (c for c in right.children if c.type == "pair"):
                    value = pair.child_by_field_name("value")
                    if value is not None and value.type == "identifier":
                        self.module.exports[_text(pair.child_by_field_name("key"))] = _text(value)
            elif (inner := _function_in(right)) is not None:
                self.function(_text(inner.child_by_field_name("name")) or "default", inner, stack)
                return True
            return False
        name = left.rsplit(".", 1)[-1]
        if left in (f"exports.{name}", f"module.exports.{name}"):
            if (inner := _function_in(right)) is not None:
                self.function(name, inner, stack)
                return True
            if right.type == "identifier":
                self.module.exports[name] = _text(right)
        return False

    # ---------------------------------------------------------------- walk
    def visit(self, node: Node, stack: list[str], current: Symbol) -> None:
        handler = getattr(self, f"on_{node.type}", None)
        if node.type in _DECLARATIONS:
            self.function(_text(node.child_by_field_name("name")) or "default", node, stack)
        elif node.type in _CLASSES and node.is_named:
            name = _text(node.child_by_field_name("name")) or "default"
            self.add(name, "class", node, stack)
            for child in node.children:
                self.visit(child, [*stack, name], current)
        elif node.type == "import_statement":
            self.import_statement(node)
        elif node.type == "export_statement":
            self.export_statement(node, stack, current)
        elif handler is None or not handler(node, stack, current):
            for child in node.children:
                self.visit(child, stack, current)

    def on_method_definition(self, node: Node, stack: list[str], current: Symbol) -> bool:
        self.function(_text(node.child_by_field_name("name")), node, stack, "method")
        return True

    def _field(self, node: Node, stack: list[str], current: Symbol) -> bool:
        name = node.child_by_field_name("name") or node.child_by_field_name("property")
        inner = _function_in(node.child_by_field_name("value"))
        if inner is None or name is None:
            return False
        self.function(_text(name), inner, stack, "method")
        return True

    on_public_field_definition = _field
    on_field_definition = _field

    def on_variable_declarator(self, node: Node, stack: list[str], current: Symbol) -> bool:  # noqa: PLR0911
        left, value = node.child_by_field_name("name"), node.child_by_field_name("value")
        if value is None or left is None:
            return False
        if value.type == "call_expression" and _text(value.child_by_field_name("function")) == "require":
            source = _string(next(iter(_args(value)), None))
            if source is not None:
                self.require(left, source)
                return True
        awaited = value.children[-1] if value.type == "await_expression" else None
        if awaited is not None and awaited.type == "call_expression":  # const { a } = await import("./x")
            called, source = awaited.child_by_field_name("function"), _string(next(iter(_args(awaited)), None))
            if called is not None and called.type == "import" and source is not None:
                self.require(left, source)
                return True
        if left.type != "identifier":
            return False
        name, inner = _text(left), _function_in(value)
        if inner is not None:
            if value.type == "call_expression" and (wrapper := _dotted(value.child_by_field_name("function"))):
                current.calls.append(wrapper)
            self.function(name, inner, stack)
            return True
        if value.type == "new_expression" and (cls := _dotted(value.child_by_field_name("constructor"))):
            self.index.attr_types.setdefault(".".join([self.module.name, *stack]), {})[name] = cls
        if value.type == "object" and not stack:
            self.add(name, "object", node, stack)
            for child in value.children:
                self.visit(child, [name], current)
            return True
        return False

    def on_pair(self, node: Node, stack: list[str], current: Symbol) -> bool:
        inner = _function_in(node.child_by_field_name("value"))
        key = _text(node.child_by_field_name("key")).strip("\"'")
        if inner is None or not re.fullmatch(r"[\w$]+", key):
            return False
        self.function(key, inner, stack, "method")
        return True

    def on_assignment_expression(self, node: Node, stack: list[str], current: Symbol) -> bool:
        left, right = _dotted(node.child_by_field_name("left")), node.child_by_field_name("right")
        return bool(left and right is not None and self.common_js(left, right, stack, current))

    def on_call_expression(self, node: Node, stack: list[str], current: Symbol) -> bool:
        function, args = node.child_by_field_name("function"), _args(node)
        name = _dotted(function)
        if (function is not None and function.type == "import") or name == "require":
            if (source := _string(next(iter(args), None))) is not None:
                self.target(source)
            return False
        if self.module.is_test and name and _TEST_CALL.match(name) and (title := _string(args[0] if args else None)):
            inner = next((f for a in args[1:] if (f := _function_in(a)) is not None), None)
            if inner is not None:
                self.function(title.replace(".", "_"), inner, stack, test=True)
                return True
        if self.route(function, args, stack, current):
            return True
        if name:
            current.calls.append(name)
        current.calls.extend(
            f"?{d}" for a in args if a.type in ("identifier", "member_expression") and (d := _dotted(a))
        )
        return False

    def route(self, function: Node | None, args: list[Node], stack: list[str], current: Symbol) -> bool:
        """`app.get("/x", auth, handler)` and `router.route("/x").post(handler)`."""
        if function is None or function.type != "member_expression":
            return False
        verb, owner = _text(function.child_by_field_name("property")), function.child_by_field_name("object")
        if verb not in _VERBS or owner is None:
            return False
        path, handlers = _string(args[0] if args else None), args[1:]
        if owner.type == "call_expression" and (_dotted(owner.child_by_field_name("function")) or "").endswith(
            ".route"
        ):
            path, handlers = _string(next(iter(_args(owner)), None)), args
        elif not _SERVER.search(_dotted(owner) or ""):
            return False
        if not path or not path.startswith("/") or not handlers:
            return False
        url = f"{verb.upper() if verb != 'all' else 'ANY'} {path}"
        sym = self.add(url.replace(".", "_"), "function", function, stack, url)
        for h in handlers:
            if d := _dotted(h):
                sym.calls.append(d)
            else:
                self.visit(h, [*stack, sym.name], sym)
        return True

    def on_new_expression(self, node: Node, stack: list[str], current: Symbol) -> bool:
        if name := _dotted(node.child_by_field_name("constructor")):
            current.calls.append(name)
        return False

    def _jsx(self, node: Node, stack: list[str], current: Symbol) -> bool:
        name = _dotted(node.child_by_field_name("name"))
        if name and (name[0].isupper() or "." in name):
            current.calls.append(name)
        return False

    on_jsx_self_closing_element = _jsx
    on_jsx_opening_element = _jsx

    def on_jsx_expression(self, node: Node, stack: list[str], current: Symbol) -> bool:
        current.calls.extend(f"?{d}" for c in node.children if c.is_named and (d := _dotted(c)))
        return False


def add_js(index: CodeIndex, max_files: int, max_bytes: int) -> None:
    """Adds the JavaScript and TypeScript files of `index.root` to the index."""
    root = index.root
    paths = [p for p in walk(root, max_files, SUFFIXES) if ".min." not in p.name and not p.name.endswith(".d.ts")]
    paths = [p for p in paths if p.stat().st_size <= max_bytes]
    names: dict[str, str] = {}
    taken = set(index.modules)
    for path in paths:
        rel = path.relative_to(root)
        name = ".".join(p.replace(".", "_") for p in rel.with_suffix("").parts)
        if name in taken:
            name += "_" + path.suffix[1:]
        taken.add(name)
        names[str(rel)] = name
    aliases = _Aliases(root, set(names))
    for path in paths:
        rel_name = str(path.relative_to(root))
        info = ModuleInfo(names[rel_name], rel_name, bool(_TEST_FILE.search(rel_name)), language="javascript")
        own = Symbol(info.name, info.name.rsplit(".", 1)[-1], "module", rel_name, 1, 1, info.name, info.is_test)
        index.modules[info.name], index.symbols[info.name] = info, own
        try:
            tree = Parser(_LANGS[path.suffix]).parse(path.read_bytes())
            _File(index, info, names, aliases).visit(tree.root_node, [], own)
        except RecursionError:
            index.parse_errors.append(f"{rel_name}: nested too deeply (generated code?)")
            continue
        _mark_next_route(index, info)


def _mark_next_route(index: CodeIndex, module: ModuleInfo) -> None:
    place = _next_route(module.file)
    if place is None:
        return
    kind, url = place
    if kind == "route":
        for verb in _NEXT_VERBS:
            if (q := f"{module.name}.{verb}") in index.symbols:
                index.symbols[q].route = f"{verb} {url}"
    elif (q := f"{module.name}.{module.exports.get('default', 'default')}") in index.symbols:
        index.symbols[q].route = f"{'PAGE' if kind == 'page' else 'ANY'} {url}"


def _export(index: CodeIndex, module: str, name: str, depth: int = 0) -> str | None:
    """Qualified symbol behind `name` exported by `module`, following re-exports."""
    info = index.modules.get(module)
    if info is None or depth > 8:
        return None
    if name in info.reexports:
        return _export(index, *info.reexports[name], depth + 1)
    local = info.exports.get(name, name)
    if (q := f"{module}.{local}") in index.symbols:
        return q
    if info.imports.get(local):  # import { a } from "./a"; export { a }
        source, _, there = info.imports[local].partition("\n")
        return _export(index, source, there, depth + 1) if there else source
    return next((hit for star in info.star_exports if (hit := _export(index, star, name, depth + 1))), None)


def _head(index: CodeIndex, caller: Symbol, head: str, depth: int = 0) -> tuple[str | None, bool]:
    """(what `head` refers to inside `caller`, whether the name is known at all)."""
    scope = caller.qualname
    while True:
        if (
            scope != caller.module
            and head == "this"
            and scope in index.symbols
            and index.symbols[scope].kind in ("class", "object")
        ):
            return scope, True
        if head != "this":
            if (q := f"{scope}.{head}") in index.symbols:
                return q, True
            if (typed := index.attr_types.get(scope, {}).get(head)) and depth < 4:
                return _head(index, caller, typed, depth + 1)
        if scope == caller.module or "." not in scope:
            break
        scope = scope[: scope.rindex(".")]
    module = index.modules[caller.module]
    if head in module.imports:
        source, _, name = module.imports[head].partition("\n")
        if not source:
            return None, True
        return (_export(index, source, name) or source) if name else source, True
    return None, False


def resolve_js(index: CodeIndex, caller: Symbol, raw: str) -> str | None:
    """Qualified name of the symbol `raw` refers to inside `caller`, or None when it cannot be told."""
    passed_on = raw.startswith("?")
    head, _, rest = raw.removeprefix("?").partition(".")
    base, known = _head(index, caller, head)
    if rest and base:
        member = rest.split(".", 1)[0]
        found = _export(index, base, member) if base in index.modules else f"{base}.{member}"
        return found if found in index.symbols else None
    if base:
        if base in index.modules:  # const f = require("./f")
            base = _export(index, base, "default")
        return base if base in index.symbols else None
    if known or rest or passed_on:
        return None
    candidates = [
        q for q in index.by_name.get(head, [])
        if index.symbols[q].kind in ("function", "class") and q == f"{index.symbols[q].module}.{head}"
        and index.modules[index.symbols[q].module].language == "javascript"
        and not index.modules[index.symbols[q].module].imports
    ]  # fmt: skip
    return candidates[0] if len(candidates) == 1 else None
