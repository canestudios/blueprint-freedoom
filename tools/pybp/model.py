"""What a Blueprint source file declares: constants, tables, structs, classes and functions."""

from __future__ import annotations

import ast
import math
import tokenize
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .types import ANY, BOOL, FLOAT, INT, ROOT, STR, VOID, Registry, T

# Methods that implement an engine event: the event, and the names its parameters have in the graph.
EVENTS: dict[str, tuple[str, list[str]]] = {
    "begin_play": ("self.ReceiveBeginPlay", []),
    "tick": ("self.ReceiveTick", ["DeltaSeconds"]),
    "end_play": ("self.ReceiveEndPlay", ["EndPlayReason"]),
    "receive_draw_hud": ("self.ReceiveDrawHUD", ["SizeX", "SizeY"]),
    "actor_begin_overlap": ("self.ReceiveActorBeginOverlap", ["OtherActor"]),
    "actor_end_overlap": ("self.ReceiveActorEndOverlap", ["OtherActor"]),
    "post_login": ("self.K2_PostLogin", ["NewPlayer"]),
}


class SourceError(Exception):
    def __init__(self, message: str, node: ast.AST | None = None, file: str = "") -> None:
        line = getattr(node, "lineno", 0)
        super().__init__(f"{file}:{line}: {message}" if file else f"line {line}: {message}")



def read_comments(path: Path) -> dict[int, tuple[str, bool]]:
    """A source file's comments by line: their text without the `#`, and whether they are alone on their line."""
    found: dict[int, tuple[str, bool]] = {}
    with path.open(encoding="utf-8") as handle:
        lines = handle.readlines()
    with path.open(encoding="utf-8") as handle:
        for token in tokenize.generate_tokens(handle.readline):
            if token.type == tokenize.COMMENT:
                line, column = token.start
                text = token.string.lstrip("#").strip()
                alone = not lines[line - 1][:column].strip()
                if text:
                    found[line] = (text, alone)
    return found

@dataclass
class Var:
    name: str
    type: T
    default: ast.AST | None = None
    rep: str = ""  # "", "replicated" or "notify"
    notify: str = ""
    line: int = 0  # its declaration's line in the source


@dataclass
class Func:
    name: str
    params: list[Var]
    returns: list[T]
    node: ast.FunctionDef
    module: "Module"
    cls: "Cls | None" = None
    rpc: str = ""  # "", "server", "client" or "multicast"
    reliable: bool = False

    @property
    def asset(self) -> str:
        return f"{ROOT}/{self.cls.name if self.cls else self.module.name}"


@dataclass
class Struct:
    name: str
    fields: list[Var]
    module: "Module"

    def index(self, name: str) -> int:
        for i, f in enumerate(self.fields):
            if f.name == name:
                return i
        return -1


@dataclass
class Cls:
    name: str
    parent: str
    module: "Module"
    fields: dict[str, Var] = field(default_factory=dict)
    methods: dict[str, Func] = field(default_factory=dict)
    components: list[tuple[str, str, str]] = field(default_factory=list)  # name, class, parent component
    component_values: dict[str, dict[str, Any]] = field(default_factory=dict)  # name -> property defaults
    defaults: dict[str, ast.AST] = field(default_factory=dict)


@dataclass
class Module:
    name: str
    file: str
    consts: dict[str, tuple[T, Any]] = field(default_factory=dict)
    globals: dict[str, tuple[T, ast.AST | None]] = field(default_factory=dict)
    # Module-level statements (tables being filled, mostly): the body of the module's `init_tables` function.
    init_body: list[ast.stmt] = field(default_factory=list)
    # Tables written out as constants: Class Defaults of the game instance, by global name.
    global_defaults: dict[str, Any] = field(default_factory=dict)
    global_lines: dict[str, int] = field(default_factory=dict)  # each global's declaration line
    # The source's comments by line: their text, and whether the comment is alone on its line.
    comments: dict[int, tuple[str, bool]] = field(default_factory=dict)

    def comment_above(self, line: int) -> list[str]:
        """The comment lines directly above a line (alone on their lines, no blank line between)."""
        found: list[str] = []
        line -= 1
        while line in self.comments and self.comments[line][1]:
            found.insert(0, self.comments[line][0])
            line -= 1
        return found

    def comment_on(self, line: int) -> str:
        """The comment at the end of a line of code, or ""."""
        text, alone = self.comments.get(line, ("", True))
        return "" if alone else text
    funcs: dict[str, Func] = field(default_factory=dict)
    imports: dict[str, tuple[str, str]] = field(default_factory=dict)  # local name -> (module, name or "")
    classes: dict[str, Cls] = field(default_factory=dict)
    structs: dict[str, Struct] = field(default_factory=dict)


class NotConst(Exception):
    pass


class Program:
    def __init__(self) -> None:
        self.reg = Registry()
        self.modules: dict[str, Module] = {}

    # -- lookups ---------------------------------------------------------------------------------------------

    def cls(self, name: str) -> Cls | None:
        found = self.reg.classes.get(name)
        return found if isinstance(found, Cls) else None

    def struct(self, name: str) -> Struct | None:
        found = self.reg.structs.get(name)
        return found if isinstance(found, Struct) else None

    def chain(self, name: str) -> list[Cls]:
        out = []
        cls = self.cls(name)
        while cls is not None:
            out.append(cls)
            cls = self.cls(cls.parent)
        return out

    def field_of(self, cls_name: str, name: str) -> tuple[Cls, Var] | None:
        for cls in self.chain(cls_name):
            if name in cls.fields:
                return cls, cls.fields[name]
        return None

    def method_of(self, cls_name: str, name: str) -> Func | None:
        for cls in self.chain(cls_name):
            if name in cls.methods:
                return cls.methods[name]
        return None

    def engine_parent(self, cls_name: str) -> str:
        """The first class up the chain that the sources do not declare."""
        chain = self.chain(cls_name)
        return chain[-1].parent if chain else cls_name

    def is_subclass(self, name: str, base: str) -> bool:
        return name == base or any(c.name == base or c.parent == base for c in self.chain(name))

    # -- loading -----------------------------------------------------------------------------------------------

    def load(self, folder: Path) -> None:
        trees = {p.stem: (p, ast.parse(p.read_text(encoding="utf-8"), str(p))) for p in sorted(folder.glob("*.py"))}
        # Names first, so that types in any file may mention structs and classes of any other.
        for name, (path, tree) in trees.items():
            module = self.modules[name] = Module(name, str(path))
            module.comments = read_comments(path)
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    base = ast.unparse(node.bases[0]) if node.bases else "Object"
                    if base == "Struct":
                        module.structs[node.name] = self.reg.structs[node.name] = Struct(node.name, [], module)
                    elif base == "Enum":
                        self.reg.enums[node.name] = [
                            t.id for s in node.body if isinstance(s, ast.Assign) for t in s.targets
                            if isinstance(t, ast.Name)
                        ]
                    else:
                        module.classes[node.name] = self.reg.classes[node.name] = Cls(node.name, base, module)
        for name, (_, tree) in trees.items():
            self.declare(self.modules[name], tree)

    def declare(self, module: Module, tree: ast.Module) -> None:
        for node in tree.body:
            try:
                self.declare_node(module, node)
            except SyntaxError as exc:
                raise SourceError(str(exc), node, module.file) from None
        if module.init_body:
            node = ast.FunctionDef("init_tables", ast.arguments([], [], None, [], [], None, []), module.init_body,
                                   [], None)
            node.lineno = module.init_body[0].lineno
            module.funcs["init_tables"] = Func("init_tables", [], [], node, module)

    def constant_table(self, module: Module, declared: T, value: ast.AST | None) -> Any:
        """A list, set or dict of numbers, booleans and strings written out as constants (its value for editor
        Python: a list, a list for a set, a dict), else None. Structs and objects are made by init_tables."""
        plain = ("int", "float", "bool", "str", "name")
        if declared.k not in ("array", "set", "map") or any(arg.k not in plain for arg in declared.a):
            return None

        def item(node: ast.AST) -> Any:
            found = self.const(module, node)
            if isinstance(found, (bool, int, float, str)):
                return found
            raise NotConst(ast.unparse(node))

        try:
            if declared.k == "array" and isinstance(value, ast.List):
                return [item(e) for e in value.elts]
            if declared.k == "set" and isinstance(value, ast.Set):
                return list(dict.fromkeys(item(e) for e in value.elts))  # in the order init_tables added them
            if declared.k == "map" and isinstance(value, ast.Dict) and all(k is not None for k in value.keys):
                return {item(k): item(v) for k, v in zip(value.keys, value.values, strict=True)}
        except NotConst:
            return None
        return None

    @staticmethod
    def store_global(name: str, value: ast.AST, at: ast.AST) -> ast.stmt:
        assign = ast.Assign([ast.Name(name, ast.Store())], value)
        ast.copy_location(assign, at)
        ast.fix_missing_locations(assign)
        return assign

    def declare_node(self, module: Module, node: ast.stmt) -> None:
        if isinstance(node, ast.ImportFrom):
            source = (node.module or "").split(".")[-1]
            for alias in node.names:
                local = alias.asname or alias.name
                if node.module in ("doom", None, ""):
                    module.imports[local] = (alias.name, "")
                elif (node.module or "").startswith("doom"):
                    module.imports[local] = (source, alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("doom."):
                    module.imports[alias.asname or alias.name.split(".")[-1]] = (alias.name.split(".")[-1], "")
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
            declared = self.reg.parse(node.annotation)
            is_global = isinstance(node.annotation, ast.Subscript) and ast.unparse(node.annotation.value) == "Global"
            if is_global or declared.k in ("array", "map", "set", "struct", "object"):
                # A variable of the game: it lives on the game instance. A table written out as constants is the
                # game instance's Class Default; init_tables gives any other value.
                module.globals[name] = (declared, node.value)
                module.global_lines[name] = node.lineno
                table = self.constant_table(module, declared, node.value)
                if table is not None:
                    module.global_defaults[name] = table
                elif node.value is not None and not (isinstance(node.value, ast.Constant) and node.value.value is None):
                    module.init_body.append(self.store_global(name, node.value, node))
            else:
                module.consts[name] = (declared, self.const(module, node.value))
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in module.globals:
                module.init_body.append(node)
                return
            value = self.const(module, node.value)
            kind = BOOL if isinstance(value, bool) else INT if isinstance(value, int) else (
                FLOAT if isinstance(value, float) else STR)
            module.consts[node.targets[0].id] = (kind, value)
        elif isinstance(node, ast.FunctionDef):
            module.funcs[node.name] = self.function(module, node, None)
        elif isinstance(node, (ast.Assign, ast.AugAssign, ast.For)) or (
            isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
        ):
            module.init_body.append(node)
        elif isinstance(node, ast.ClassDef):
            if node.name in module.structs:
                struct = module.structs[node.name]
                for item in node.body:
                    if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                        struct.fields.append(Var(item.target.id, self.reg.parse(item.annotation), item.value))
            elif node.name in module.classes:
                self.declare_class(module, module.classes[node.name], node)

    def declare_class(self, module: Module, cls: Cls, node: ast.ClassDef) -> None:
        for item in node.body:
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                var = Var(item.target.id, self.reg.parse(item.annotation), item.value, line=item.lineno)
                value = item.value
                if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
                    if value.func.id == "replicated":
                        var.rep, var.default = "replicated", (value.args[0] if value.args else None)
                    elif value.func.id == "rep_notify":
                        var.rep, var.default = "notify", (value.args[0] if value.args else None)
                        var.notify = ast.literal_eval(value.args[1]) if len(value.args) > 1 else ""
                cls.fields[var.name] = var
            elif isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name):
                name, value = item.targets[0].id, item.value
                if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "component":
                    parent = next((ast.literal_eval(k.value) for k in value.keywords if k.arg == "parent"), "")
                    kind = ast.unparse(value.args[0])
                    cls.components.append((name, kind, parent))
                    cls.component_values[name] = {
                        k.arg: ast.literal_eval(k.value) for k in value.keywords if k.arg and k.arg != "parent"
                    }
                    cls.fields[name] = Var(name, T("object", kind))
                else:
                    cls.defaults[name] = value
            elif isinstance(item, ast.FunctionDef):
                cls.methods[item.name] = self.function(module, item, cls)

    def function(self, module: Module, node: ast.FunctionDef, cls: Cls | None) -> Func:
        args = node.args.args[1:] if cls is not None else node.args.args
        defaults = [None] * (len(args) - len(node.args.defaults)) + list(node.args.defaults)
        params = []
        for arg, default in zip(args, defaults, strict=False):
            if arg.annotation is None:
                raise SourceError(f"parameter {arg.arg} of {node.name} needs a type", node, module.file)
            params.append(Var(arg.arg, self.reg.parse(arg.annotation), default))
        result = self.reg.parse(node.returns)
        returns = [] if result == VOID else list(result.a) if result.k == "tuple" else [result]
        fn = Func(node.name, params, returns, node, module, cls)
        for decorator in node.decorator_list:
            name = ast.unparse(decorator)
            if name in ("server", "client", "multicast"):
                fn.rpc = name
            elif name == "reliable":
                fn.reliable = True
        return fn

    # -- constants ---------------------------------------------------------------------------------------------

    def find_const(self, module: Module, name: str) -> tuple[T, Any] | None:
        if name in module.consts:
            return module.consts[name]
        if name in module.imports:
            source, original = module.imports[name]
            if original and source in self.modules:
                return self.find_const(self.modules[source], original)
        return None

    def const(self, module: Module, node: ast.AST | None) -> Any:
        """The value of a constant expression (numbers, strings, other constants, math)."""
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            found = self.find_const(module, node.id)
            if found is not None:
                return found[1]
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == "math":
                return getattr(math, node.attr)
            source = module.imports.get(node.value.id, (node.value.id, ""))[0]
            if source in self.modules and node.attr in self.modules[source].consts:
                return self.modules[source].consts[node.attr][1]
        if isinstance(node, ast.UnaryOp):
            value = self.const(module, node.operand)
            return -value if isinstance(node.op, ast.USub) else (not value if isinstance(node.op, ast.Not) else value)
        if isinstance(node, ast.BinOp):
            a, b = self.const(module, node.left), self.const(module, node.right)
            ops = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b,
                   ast.FloorDiv: lambda: a // b, ast.Mod: lambda: a % b, ast.Pow: lambda: a**b,
                   ast.BitOr: lambda: a | b, ast.BitAnd: lambda: a & b, ast.LShift: lambda: a << b}
            if type(node.op) in ops:
                return ops[type(node.op)]()
        raise NotConst(ast.unparse(node) if node is not None else "None")


__all__ = ["ANY", "EVENTS", "Cls", "Func", "Module", "NotConst", "Program", "SourceError", "Struct", "Var"]
