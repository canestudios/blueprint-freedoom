"""One Python function to one Blueprint function, as Graph DSL text.

Every Python local is a Blueprint local variable and every expression a tree of pure nodes, so a function reads
and runs in the same order as its source. Calls to Blueprint functions and to engine functions with an exec pin
are lifted out, in evaluation order, into statements before the one that uses their result.
"""

from __future__ import annotations

import ast
import copy
import json
import math
import re
from typing import Any

from .api import Api, Schema
from .model import EVENTS, Cls, Func, Module, NotConst, Program, SourceError
from .types import ANY, BOOL, FLOAT, INT, NAME, ROOT, STR, VOID, T

ML = "KismetMathLibrary"
SL = "KismetStringLibrary"
AL = "KismetArrayLibrary"
MAPL = "BlueprintMapLibrary"
SETL = "BlueprintSetLibrary"
SYS = "KismetSystemLibrary"

MATH = {
    "sqrt": f"{ML}.Sqrt", "hypot": f"{ML}.Hypotenuse", "cos": f"{ML}.Cos", "sin": f"{ML}.Sin", "tan": f"{ML}.Tan",
    "atan2": f"{ML}.Atan2", "acos": f"{ML}.Acos", "asin": f"{ML}.Asin", "atan": f"{ML}.Atan",
    "radians": f"{ML}.DegreesToRadians", "degrees": f"{ML}.RadiansToDegrees", "floor": f"{ML}.FFloor",
    "ceil": f"{ML}.FCeil", "exp": f"{ML}.Exp", "log": f"{ML}.Loge", "pow": f"{ML}.MultiplyMultiply_FloatFloat",
}
MATH_INT = {"floor", "ceil"}
# Members of the engine's actor classes that a local variable of a Blueprint may not be named after.
ENGINE_MEMBERS = {
    "owner", "instigator", "controller", "tags", "mesh", "role", "score", "tick", "playerstate", "player", "pawn",
    "character", "hud",
}
# Engine classes a source may name as a value (`spawn(PointLight, location)`).
ENGINE_CLASS_VALUES = {"PointLight", "DirectionalLight", "SkyLight", "PostProcessVolume"}
MUTATORS = {
    "array": {"append", "extend", "clear", "insert", "remove", "pop"},
    "map": {"pop", "remove", "clear", "update"},
    "set": {"add", "discard", "remove", "clear", "update"},
}
STRING_METHODS = {
    "startswith": ("StartsWith", BOOL), "endswith": ("EndsWith", BOOL), "upper": ("ToUpper", STR),
    "lower": ("ToLower", STR), "lstrip": ("Trim", STR), "rstrip": ("TrimTrailing", STR),
    "find": ("FindSubstring", INT), "replace": ("Replace", STR),
}
TL = "KismetTextLibrary"
# A format spec of an f-string: an optional `+`, zero padding to a number of digits, and `d` or `.<n>f`.
FORMAT_SPEC = re.compile(r"(?P<sign>\+?)(?:0(?P<width>\d+))?(?:\.(?P<places>\d+))?(?P<kind>[df]?)")


CONSTRUCTION_SCRIPT = "UserConstructionScript"  # the graph a class's `post_init` becomes
GLOBALS_LOCAL = "doom_globals"  # the local holding the game instance, where the module tables live
GLOBALS_CAST = f"(cast `{ROOT}/DoomGlobals` (`GameplayStatics.GetGameInstance`) :!pure true)"


COSTLY = re.compile(
    r"`(KismetStringLibrary|BlueprintMapLibrary|BlueprintSetLibrary|KismetSystemLibrary|GameplayStatics)\."
    r"|`KismetArrayLibrary\.Array_(Find|Contains)`"
)


def by_ref(t: T) -> bool:
    """Whether Get (a ref) returns an element of this type by reference: not an object or a class, which it gets
    with a call that copies, at every read (K2Node_GetArrayItem)."""
    return t.k not in ("object", "class", "any")


def costly(code: str) -> bool:
    """Whether an operand of `and`/`or` calls string, container search or engine functions. Blueprint's AND and
    OR nodes evaluate every operand; such an operand goes behind a Branch instead, which skips it as Python's
    `and`/`or` do."""
    return COSTLY.search(code) is not None


# Built-ins and helpers of the dialect that change nothing they are given.
PURE_BUILTINS = {
    "len", "abs", "min", "max", "int", "float", "str", "bool", "round", "valid", "cast", "isinstance", "as_", "make",
    "range", "enumerate", "reversed", "any", "all", "sum", "list", "set", "dict",
}
# Methods of containers and strings that only read.
READERS = {"get", "find", "keys", "values", "items", "count", "index", "split", "join", "strip", *STRING_METHODS}
ALL_MUTATORS = set().union(*MUTATORS.values()) | {"setdefault", "sort", "reverse"}


def dotted(node: ast.AST) -> str | None:
    """`a.b.c` as text, for a name or a chain of members read from one; else None."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return ".".join([node.id, *reversed(parts)]) if isinstance(node, ast.Name) else None


def overlaps(a: str, b: str) -> bool:
    """Whether two paths name the same variable or one holds the other (`self.data` and `self.data.lines`)."""
    return a == b or b.startswith(a + ".") or a.startswith(b + ".")


def flat_targets(target: ast.AST) -> list[ast.AST]:
    if isinstance(target, (ast.Tuple, ast.List)):
        return [part for elt in target.elts for part in flat_targets(elt)]
    if isinstance(target, ast.Starred):
        return flat_targets(target.value)
    return [target]


def changed_paths(node: ast.AST) -> set[str]:
    """The variables and members that code changes: assigned, deleted, bound by a loop, or changed by a container
    method (`self.items.append(x)` changes `self.items`, `d[k] = v` changes `d`)."""
    found: set[str] = set()
    for sub in ast.walk(node):
        targets: list[ast.AST] = []
        if isinstance(sub, (ast.Assign, ast.Delete)):
            targets = list(sub.targets)
        elif isinstance(sub, (ast.AugAssign, ast.AnnAssign, ast.For, ast.comprehension, ast.NamedExpr)):
            targets = [sub.target]
        elif isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr in ALL_MUTATORS:
            targets = [sub.func.value]
        for target in targets:
            for part in flat_targets(target):
                while isinstance(part, ast.Subscript):
                    part = part.value
                path = dotted(part)
                if path is not None:
                    found.add(path)
    return found


def read_paths(node: ast.AST) -> set[str]:
    """The variables and members an expression reads, each as its longest path (`self.cursor`, not `self`)."""
    path = dotted(node)
    if path is not None:
        return {path}
    return {p for child in ast.iter_child_nodes(node) for p in read_paths(child)}


_WRITERS: dict[int, dict[str, set[str]]] = {}
ENGINE = "<engine>"  # stands for the engine, which calls the events of the sources


def member_writers(prog: Program) -> dict[str, set[str]]:
    """For each member name, the names of the functions and methods that may change a member of that name:
    themselves, or through what they call. A call to the engine may run any engine event."""
    cached = _WRITERS.get(id(prog))
    if cached is not None:
        return cached
    funcs = [f for mod in prog.modules.values() for f in mod.funcs.values()]
    funcs += [m for mod in prog.modules.values() for c in mod.classes.values() for m in c.methods.values()]
    writes: dict[str, set[str]] = {}
    calls: dict[str, set[str]] = {}
    for f in funcs:
        writes.setdefault(f.name, set()).update(p.rsplit(".", 1)[1] for p in changed_paths(f.node) if "." in p)
        called = calls.setdefault(f.name, set())
        for node in ast.walk(f.node):
            if isinstance(node, ast.Call):
                func = node.func
                called.add(func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute)
                           else "")
    writes[ENGINE] = set()
    calls[ENGINE] = {f.name for f in funcs if f.name in EVENTS or f.name == "post_init"}
    changed = True
    while changed:
        changed = False
        for name, called in calls.items():
            before = len(writes[name])
            for callee in called:
                writes[name] |= writes.get(callee, set())
            changed |= len(writes[name]) != before
    result: dict[str, set[str]] = {}
    for name, attrs in writes.items():
        for attr in attrs:
            result.setdefault(attr, set()).add(name)
    _WRITERS[id(prog)] = result
    return result


def quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def number(value: float) -> str:
    if math.isinf(value):
        return "3.4e38" if value > 0 else "-3.4e38"
    text = repr(float(value))
    return text if any(c in text for c in ".e") else text + ".0"


def form_items(code: str) -> list[str] | None:
    """The top-level items of one parenthesized DSL form, `(head a b)` -> ["head", "a", "b"]; None when `code`
    is not exactly one form."""
    if not (code.startswith("(") and code.endswith(")")):
        return None
    items: list[str] = []
    depth, start, quoted = 0, -1, ""
    i = 0
    while i < len(code):
        char = code[i]
        if quoted:
            if char == "\\":
                i += 1
            elif char == quoted:
                quoted = ""
        elif char in "\"`":
            quoted = char
            if depth == 1 and start < 0:
                start = i
        elif char == "(":
            depth += 1
            if depth == 2 and start < 0:
                start = i
        elif char == ")":
            depth -= 1
            if depth == 0:
                if start >= 0:
                    items.append(code[start:i])
                return items if i == len(code) - 1 else None
        elif char.isspace():
            if depth == 1 and start >= 0:
                items.append(code[start:i])
                start = -1
        elif depth == 1 and start < 0:
            start = i
        i += 1
    return None


NEGATED = {"==": "!=", "!=": "==", f"`{SL}.EqualEqual_StrStr`": f"`{SL}.NotEqual_StrStr`",
           f"`{SL}.NotEqual_StrStr`": f"`{SL}.EqualEqual_StrStr`"}


def negate(code: str) -> str:
    """`not` of a condition without stacking nodes: (not (not x)) is x, (not (== a b)) is (!= a b)."""
    items = form_items(code)
    if items and items[0] == "not" and len(items) == 2:
        return items[1]
    if items and items[0] in NEGATED and len(items) == 3:
        return f"({NEGATED[items[0]]} {items[1]} {items[2]})"
    return f"(not {code})"


def plain(code: str) -> bool:
    """A literal, a local, a parameter or a bound output: reading it twice costs nothing."""
    return is_literal(code) or re.fullmatch(r"\(`local\.\w+`\)|_?\w+", code) is not None


def is_literal(code: str) -> bool:
    return code.lstrip("-").replace(".", "", 1).isdigit()


def continues(stmts: list[ast.stmt]) -> bool:
    """Whether a `continue` of the enclosing loop may run in these statements."""
    for s in stmts:
        if isinstance(s, ast.Continue):
            return True
        if isinstance(s, ast.If) and (continues(s.body) or continues(s.orelse)):
            return True
    return False


def without_continue(stmts: list[ast.stmt], rest: list[ast.stmt]) -> list[ast.stmt]:
    """`stmts` then `rest`, rewritten so that no `continue` is left: what a continue skipped moves into the
    branches that did not continue."""
    if not stmts:
        return rest
    head, tail = stmts[0], stmts[1:]
    if isinstance(head, ast.Continue):
        return []
    if isinstance(head, (ast.Return, ast.Break)):
        return [head]
    if isinstance(head, ast.If) and continues([head]):
        after = without_continue(tail, rest)
        new = ast.If(head.test, without_continue(head.body, after), without_continue(head.orelse, after))
        return [ast.copy_location(new, head)]
    return [head, *without_continue(tail, rest)]


def breaks_out(stmts: list[ast.stmt]) -> bool:
    """Whether a `break` of the enclosing loop may run in these statements."""
    for s in stmts:
        if isinstance(s, ast.Break):
            return True
        if isinstance(s, ast.If) and (breaks_out(s.body) or breaks_out(s.orelse)):
            return True
    return False


def replace_breaks(stmts: list[ast.stmt], flag: str) -> list[ast.stmt]:
    """`break` as "clear the flag the loop condition reads, and skip the rest of this turn"."""
    out: list[ast.stmt] = []
    for s in stmts:
        if isinstance(s, ast.Break):
            clear = ast.Assign([ast.Name(flag, ast.Store())], ast.Constant(False))
            out += [ast.copy_location(clear, s), ast.copy_location(ast.Continue(), s)]
            ast.fix_missing_locations(out[-2])
        elif isinstance(s, ast.If) and breaks_out([s]):
            new = ast.If(s.test, replace_breaks(s.body, flag), replace_breaks(s.orelse, flag))
            out.append(ast.copy_location(new, s))
        else:
            out.append(s)
    return out


def returns_in(stmts: list[ast.stmt]) -> bool:
    """Whether a `return` may run in these statements (nested loops and branches included)."""
    for s in stmts:
        for node in ast.walk(s):
            if isinstance(node, ast.Return):
                return True
    return False


def lift_returns(stmts: list[ast.stmt], flag: str, depth: int = 0) -> list[ast.stmt]:
    """A function without outputs, with its returns from inside loops turned into "set the flag and break",
    and a check of the flag after each loop that held one.

    The Graph DSL gives such a function no result node: its `(return)` only ends the statement chain, which
    inside a loop body goes on with the next turn.
    """
    out: list[ast.stmt] = []
    for s in stmts:
        if isinstance(s, ast.Return) and depth > 0:
            mark = ast.Assign([ast.Name(flag, ast.Store())], ast.Constant(True))
            out += [ast.copy_location(mark, s), ast.copy_location(ast.Break(), s)]
            ast.fix_missing_locations(out[-2])
            return out  # what follows a return never runs
        if isinstance(s, ast.If):
            new = ast.If(s.test, lift_returns(s.body, flag, depth), lift_returns(s.orelse, flag, depth))
            out.append(ast.copy_location(new, s))
        elif isinstance(s, (ast.For, ast.While)) and returns_in(s.body):
            new_loop = copy.copy(s)
            new_loop.body = lift_returns(s.body, flag, depth + 1)
            out.append(new_loop)
            leave: ast.stmt = ast.Return() if depth == 0 else ast.Break()
            check = ast.If(ast.Name(flag, ast.Load()), [ast.copy_location(leave, s)], [])
            out.append(ast.fix_missing_locations(ast.copy_location(check, s)))
        else:
            out.append(s)
    return out


def loop_returns(stmts: list[ast.stmt]) -> bool:
    """Whether a `return` sits inside a loop of these statements."""
    for s in stmts:
        if isinstance(s, (ast.For, ast.While)) and returns_in(s.body):
            return True
        if isinstance(s, ast.If) and (loop_returns(s.body) or loop_returns(s.orelse)):
            return True
    return False


class Fn:
    def __init__(self, prog: Program, api: Api, fn: Func) -> None:
        self.p, self.api, self.fn = prog, api, fn
        self.mod: Module = fn.module
        self.cls: Cls | None = fn.cls
        self.params = {v.name: v.type for v in fn.params}
        self.locals: dict[str, T] = {}
        self.wires: dict[str, tuple[str, T]] = {}
        self.pre: list[tuple[str, bool]] = []
        self.unsafe = False
        self.count = 0
        self.shadow = self.assigned_params()
        # A Blueprint local cannot share its name with a member of its class: those get a suffix.
        self.taken: set[str] = set(fn.module.funcs) if fn.cls is None else set()
        for cls in (prog.chain(fn.cls.name) if fn.cls is not None else []):
            self.taken |= set(cls.fields) | set(cls.methods)
        self.breaks: dict[tuple[str, str], list[str]] = {}
        self.empties: dict[T, str] = {}
        self.uses_globals = False
        self.loop_depth = 0
        self.rest: list[ast.stmt] = []  # the statements after the one being compiled, in its block
        self.source_ids = {id(n) for n in ast.walk(fn.node)}  # the source's own nodes (not the translator's)
        self.aliases: dict[str, int] = {}  # locals that read a MapData element in place: their statement
        self.alias_reads: dict[str, set[str]] = {}  # what each such element's index and array read
        self.calls: dict[str, list[tuple[str, T]]] = {}  # pure engine calls with several outputs, bound once
        # The first occurrence of each name in the body, in source order.
        self.first_seen: dict[str, int] = {}
        for node in sorted((n for n in ast.walk(fn.node) if isinstance(n, ast.Name)),
                           key=lambda n: (n.lineno, n.col_offset)):
            self.first_seen.setdefault(node.id, id(node))

    # -- helpers ---------------------------------------------------------------------------------------------

    def fail(self, message: str, node: ast.AST | None = None) -> SourceError:
        return SourceError(f"{self.fn.name}: {message}", node, self.mod.file)

    def assigned_params(self) -> set[str]:
        found: set[str] = set()
        for node in ast.walk(self.fn.node):
            targets: list[ast.AST] = []
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
            elif isinstance(node, (ast.AugAssign, ast.AnnAssign, ast.For)):
                targets = [node.target]
            for target in targets:
                for name in ast.walk(target):
                    if isinstance(name, ast.Name) and name.id in self.params and isinstance(name.ctx, ast.Store):
                        found.add(name.id)
        return found

    def uid(self, prefix: str) -> str:
        self.count += 1
        return f"_{prefix}{self.count}"

    def temp(self, t: T, hint: str = "t") -> str:
        """A new local variable; returns its name."""
        if t.k in ("any", "void", "tuple"):
            raise self.fail(f"cannot hold a value of unknown type ({t}) in a temporary")
        self.count += 1
        name = f"{hint}_{self.count}"
        self.locals[name] = t
        return name

    def empty(self, t: T) -> str:
        """An empty container of type `t`: a local nothing writes."""
        if t not in self.empties:
            self.empties[t] = self.temp(t, "empty")
        return self.rd(self.empties[t])

    def graph_name(self, name: str) -> str:
        # Names are compared without case in a Blueprint, and the engine's own members count too.
        return name + "_l" if name in self.taken or name.lower() in ENGINE_MEMBERS else name

    def rd(self, name: str) -> str:
        return f"(`local.{self.graph_name(name)}`)"

    def wr(self, name: str, code: str) -> str:
        return f"(set `local.{self.graph_name(name)}` {code})"

    def emit(self, code: str, impure: bool = True) -> None:
        self.pre.append((code, impure))

    def capture(self, work: Any) -> tuple[Any, list[tuple[str, bool]], bool]:
        saved_pre, saved_unsafe = self.pre, self.unsafe
        saved_breaks, saved_calls = dict(self.breaks), dict(self.calls)
        self.pre, self.unsafe = [], False
        try:
            result = work()
            return result, self.pre, self.unsafe
        finally:
            # What was bound inside may end up in a branch: nothing outside may reuse it.
            self.pre, self.unsafe = saved_pre, saved_unsafe or self.unsafe
            self.breaks, self.calls = saved_breaks, saved_calls

    def clear(self, hold: str, t: T) -> None:
        """Empties a temporary container before it is filled. Outside a loop it is empty already: the virtual
        machine zeroes a function's locals at each call, and a temporary serves one place."""
        if self.loop_depth:
            ref = {"array": f"{AL}.Array_Clear", "map": f"{MAPL}.Map_Clear", "set": f"{SETL}.Set_Clear"}[t.k]
            self.emit(f"(`{ref}` {self.rd(hold)})")

    def path(self, t: T) -> str:
        return self.p.reg.path(t)

    def spell(self, t: T) -> str:
        return self.p.reg.spell(t)

    def fit(self, code: str, have: T, want: T | None) -> str:
        """`code` made to fit a pin of type `want`."""
        if want is None or have == want:
            return code
        if want.k == "float" and have.k == "int":
            return code + ".0" if is_literal(code) else f"(`{ML}.Conv_IntToDouble` {code})"
        if want.k == "str" and have.k == "name":
            return f"(`{SL}.Conv_NameToString` {code})"
        if want.k == "name" and have.k == "str" and not code.startswith('"'):
            return f"(`{SL}.Conv_StringToName` {code})"
        return code

    def truthy(self, code: str, t: T) -> str:
        if t.k == "bool":
            return code
        if t.k in ("int", "byte"):
            return f"(!= {code} 0)"
        if t.k == "float":
            return f"(!= {code} 0.0)"
        if t.k == "str":
            return f"(not (`{SL}.IsEmpty` {code}))"
        if t.k == "array":
            return f"(> (`{AL}.Array_Length` {code}) 0)"
        if t.k == "map":
            return f"(> (`{MAPL}.Map_Length` {code}) 0)"
        if t.k == "set":
            return f"(> (`{SETL}.Set_Length` {code}) 0)"
        if t.k in ("object", "class", "any"):
            return f"(`{SYS}.IsValid` {code})"
        raise self.fail(f"no truth value for {t}")

    # -- the function ------------------------------------------------------------------------------------------

    def compile(self) -> str:
        body: list[str] = []
        for name in sorted(self.shadow):
            self.locals[name + "_v"] = self.params[name]
            body.append(self.wr(name + "_v", name))
        stmts = self.fn.node.body
        if not self.fn.returns and loop_returns(stmts):
            flag = "returned"
            start = ast.fix_missing_locations(ast.copy_location(
                ast.Assign([ast.Name(flag, ast.Store())], ast.Constant(False)), stmts[0]))
            stmts = [start, *lift_returns(stmts, flag)]
        body += self.block(stmts)
        if self.uses_globals:
            # The module tables live on the game instance: one reference for the whole call, as a Blueprint keeps
            # a cast result instead of casting again at every read.
            self.locals[GLOBALS_LOCAL] = T("object", "DoomGlobals")
            body.insert(0, self.wr(GLOBALS_LOCAL, GLOBALS_CAST))
        return "\n".join([self.signature(), *("  " + line for chunk in body for line in chunk.split("\n"))]) + ")"

    def event_body(self, pins: list[str]) -> list[str] | None:
        """The method's statements for its engine event's graph, its parameters read from the event's pins; None
        when they need what an event graph lacks: local variables, or a return."""
        if self.fn.returns or self.shadow or any(isinstance(n, ast.Return) for n in ast.walk(self.fn.node)):
            return None
        for param, pin in zip(self.fn.params, pins, strict=False):
            self.wires[param.name] = (pin, param.type)
        body = self.block(self.fn.node.body)
        if self.locals or self.uses_globals:
            return None
        return body

    def signature(self, with_locals: bool = True) -> str:
        fn = self.fn
        lines = [f"(fn `{fn.name}`"]
        params = " ".join(f"({v.name} :type {quote(self.spell(v.type) + self.byref(v.type))})" for v in fn.params)
        lines.append(f"  (params{' ' if params else ''}{params})")
        if fn.returns:
            names = ["ret"] if len(fn.returns) == 1 else [f"ret{i}" for i in range(len(fn.returns))]
            outs = " ".join(f"({n} :type {quote(self.spell(t))})" for n, t in zip(names, fn.returns, strict=True))
            lines.append(f"  (returns {outs})")
        else:
            lines.append("  (returns)")
        if with_locals:
            items = " ".join(
                f"({self.graph_name(n)} :type {quote(self.spell(t))})" for n, t in self.locals.items()
            )
            lines.append(f"  (locals{' ' if items else ''}{items})")
        return "\n".join(lines)

    @staticmethod
    def byref(t: T) -> str:
        return " (by ref)" if t.k in ("array", "map", "set") else ""

    # -- statements --------------------------------------------------------------------------------------------

    def block(self, stmts: list[ast.stmt]) -> list[str]:
        # A struct broken once serves the block's later statements too (one Break node in the graph; a pure
        # node still runs for each statement that reads it, so it reads the struct's current value). What a
        # nested block breaks stays in it: its binds are not visible after it.
        saved, saved_calls, saved_rest = dict(self.breaks), dict(self.calls), self.rest
        before = set(self.wires)
        out: list[str] = []
        try:
            i = 0
            while i < len(stmts):
                self.rest = stmts[i + 1:]
                guarded = self.cast_guard(stmts[i], stmts[i + 1] if i + 1 < len(stmts) else None)
                if guarded is not None:
                    out += guarded
                    i += 2
                    continue
                out += self.stmt(stmts[i])
                i += 1
        finally:
            self.breaks, self.calls, self.rest = saved, saved_calls, saved_rest
            # An element read in place serves the statements after it in its own block only.
            for name in [n for n in self.wires if n not in before and n in self.aliases]:
                del self.wires[name]
        return out

    def cast_guard(self, a: ast.stmt, b: ast.stmt | None) -> list[str] | None:
        """`x = cast(T, y)` and the check of x after it: Blueprint's Cast node, its Cast Failed pin taking what runs
        when y is not a T. The checks: `if x is None: return ...` (what follows runs on success), `if x is not None
        [and c]: ... [else: ...]` and `if x is None: ... else: ...`. Only when x is bound once and read only where
        the cast succeeded. The Cast node fails where Python's `is None` holds (no object, or one of another
        class): an actor destroyed and not yet collected still casts, as in Python (`valid(x)` checks that)."""
        if not (isinstance(a, ast.Assign) and len(a.targets) == 1 and isinstance(a.targets[0], ast.Name)
                and isinstance(a.value, ast.Call) and isinstance(a.value.func, ast.Name) and a.value.func.id == "cast"
                and len(a.value.args) == 2 and isinstance(b, ast.If)):
            return None
        name = a.targets[0].id
        test, after = b.test, False
        if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And) and not b.orelse:
            first, *others = test.values
            if ast.unparse(first) != f"{name} is not None":
                return None
            rest_test = others[0] if len(others) == 1 else ast.copy_location(ast.BoolOp(ast.And(), others), test)
            success: list[ast.stmt] = [ast.copy_location(ast.If(rest_test, b.body, []), b)]
            failure: list[ast.stmt] = []
            reads = b.body
        elif ast.unparse(test) == f"{name} is not None":
            success, failure, reads = b.body, b.orelse, b.body
        elif ast.unparse(test) == f"{name} is None" and b.orelse:
            success, failure, reads = b.orelse, b.body, b.orelse
        elif ast.unparse(test) == f"{name} is None" and len(b.body) == 1 and isinstance(b.body[0], ast.Return):
            # What follows the check runs on success.
            success, failure, reads, after = [], b.body, self.rest[1:], True
        else:
            return None
        if name in self.params or name in self.wires or self.store_count(name) != 1 or not self.used_only_in(
                name, reads, {id(a.targets[0])} | {id(n) for n in ast.walk(test)}):
            return None
        saved, self.pre = self.pre, []
        try:
            kind = self.p.reg.parse(a.value.args[0])
            code, _ = self.expr(a.value.args[1])
            typed = self.uid("cast")
            failed = self.block(failure)
            self.wires[name] = (typed, kind)
            succeeded = self.block(success)
            if not after:
                del self.wires[name]
            lines = [f"(bind {typed} (cast `{self.path(kind)}` {code})",
                     *self.indent([self.arm("then", succeeded), self.arm("CastFailed", failed)])]
            lines[-1] += ")"
            comments = [f"; {text}" for text in self.mod.comment_above(a.lineno)] if id(a) in self.source_ids else []
            return comments + [code for code, _ in self.pre] + ["\n".join(lines)]
        finally:
            self.pre = saved

    def store_count(self, name: str) -> int:
        """How many times the function binds a name (assignments, loop and comprehension targets)."""
        return sum(1 for n in ast.walk(self.fn.node) if isinstance(n, ast.Name) and n.id == name
                   and isinstance(n.ctx, ast.Store))

    def used_only_in(self, name: str, stmts: list[ast.stmt], exclude: set[int]) -> bool:
        """Whether every mention of a name, but the excluded nodes, is in these statements."""
        inside = {id(n) for s in stmts for n in ast.walk(s)} | exclude
        return all(id(n) in inside for n in ast.walk(self.fn.node) if isinstance(n, ast.Name) and n.id == name)

    def stmt(self, s: ast.stmt) -> list[str]:
        saved, self.pre = self.pre, []
        try:
            tail = self.statement(s)
            lines = [code for code, _ in self.pre] + tail
            if lines and id(s) in self.source_ids:
                # The comment above the statement in the source: a comment box in the graph.
                lines = [f"; {text}" for text in self.mod.comment_above(s.lineno)] + lines
            return lines
        except SyntaxError as exc:
            raise self.fail(str(exc), s) from None
        finally:
            self.pre = saved

    def statement(self, s: ast.stmt) -> list[str]:
        if isinstance(s, ast.Expr):
            if not isinstance(s.value, ast.Constant):
                self.expr(s.value)
            return []
        if isinstance(s, (ast.Pass, ast.Assert, ast.Global, ast.Import, ast.ImportFrom)):
            return []
        if isinstance(s, ast.AnnAssign):
            if not isinstance(s.target, ast.Name):
                raise self.fail("only names can be declared", s)
            declared = self.p.reg.parse(s.annotation)
            self.declare(s.target.id, declared, s)
            if s.value is None:
                return []
            return self.assign(s.target, s.value, declared)
        if isinstance(s, ast.Assign):
            out: list[str] = []
            for target in s.targets:
                out += self.assign(target, s.value, None)
            return out
        if isinstance(s, ast.AugAssign):
            value = ast.BinOp(self.load(s.target), s.op, s.value)
            return self.assign(s.target, ast.copy_location(value, s), None)
        if isinstance(s, ast.If):
            return self.if_(s)
        if isinstance(s, ast.For):
            return self.for_(s)
        if isinstance(s, ast.While):
            return self.while_(s)
        if isinstance(s, ast.Break):
            return ["(break)"]
        if isinstance(s, ast.Continue):
            raise self.fail("continue outside a loop body", s)
        if isinstance(s, ast.Return):
            return self.return_(s)
        if isinstance(s, ast.Raise):
            text = ast.unparse(s.exc) if s.exc is not None else "error"
            return [f"(`{SYS}.PrintString` :`InString` {quote(text)})", self.default_return()]
        if isinstance(s, ast.Delete):
            out = []
            for target in s.targets:
                if not isinstance(target, ast.Subscript):
                    raise self.fail("del needs container[key]", s)
                base, bt = self.expr(target.value)
                key, _ = self.expr(target.slice, bt.a[0] if bt.k == "map" else INT)
                ref = f"{MAPL}.Map_Remove" if bt.k == "map" else f"{AL}.Array_Remove"
                out.append(f"(`{ref}` {base} {key})")
            return out
        raise self.fail(f"unsupported statement {type(s).__name__}", s)

    @staticmethod
    def load(target: ast.AST) -> ast.expr:
        copy = ast.parse(ast.unparse(target), mode="eval").body
        return ast.copy_location(copy, target)

    def declare(self, name: str, t: T, node: ast.AST | None = None) -> None:
        if name in self.params and name not in self.shadow:
            raise self.fail(f"{name} is a parameter", node)
        if name in self.shadow:
            return
        known = self.locals.get(name)
        if known is not None and known != t and t.k != "any":
            if {known.k, t.k} == {"int", "float"} or (known.k == "object" and t.k == "object"):
                return
            raise self.fail(f"local {name} is {known}, not {t}", node)
        if known is None:
            if t.k in ("any", "void", "tuple"):
                raise self.fail(f"local {name} needs a type annotation", node)
            self.locals[name] = t

    def local_name(self, name: str) -> str:
        return name + "_v" if name in self.shadow else name

    def default_return(self) -> str:
        return "(return)"

    def return_(self, s: ast.Return) -> list[str]:
        returns = self.fn.returns
        if s.value is None:
            return ["(return)"]
        values = s.value.elts if isinstance(s.value, ast.Tuple) and len(returns) > 1 else [s.value]
        if len(values) != len(returns):
            if len(returns) > 1 and isinstance(s.value, ast.Call):
                outs = self.outputs(s.value)
                if outs is not None and len(outs) == len(returns):
                    return [f"(return {' '.join(self.fit(c, t, w) for (c, t), w in zip(outs, returns, strict=True))})"]
            raise self.fail(f"returns {len(values)} values, declared {len(returns)}", s)
        codes = []
        for value, want in zip(values, returns, strict=True):
            code, have = self.expr(value, want)
            codes.append(self.fit(code, have, want))
        return [f"(return {' '.join(codes)})"]

    def if_(self, s: ast.If) -> list[str]:
        if isinstance(s.test, ast.BoolOp) and isinstance(s.test.op, ast.And) and not s.orelse:
            # `if a and b:` with no else: a Branch inside a Branch, Blueprint's short-circuit AND.
            first, *rest = s.test.values
            inner_test = rest[0] if len(rest) == 1 else ast.copy_location(ast.BoolOp(ast.And(), rest), s.test)
            inner = ast.copy_location(ast.If(inner_test, s.body, []), s)
            return self.if_(ast.copy_location(ast.If(first, [inner], []), s))
        switch = self.switch(s)
        if switch is not None:
            return switch
        test = self.cond(s.test)
        body = self.block(s.body)
        orelse = self.orelse(s.orelse)
        if not body:
            if not orelse:
                return []
            test, body, orelse = negate(test), self.block(s.orelse), []
        lines = [f"(if {test}", *self.indent(body)]
        if orelse:
            lines += self.indent(orelse)
        lines[-1] += ")"
        return ["\n".join(lines)]

    def switch(self, s: ast.If) -> list[str] | None:
        """`if x == a: ... elif x == b: ... else: ...` on one Name, or on one int with consecutive cases: a Switch
        on Name or Switch on Int. A String switch is not used (it ignores case), nor an int one with gaps (a value
        between two cases takes an empty pin, not the default)."""
        cases: list[tuple[object, list[ast.stmt]]] = []
        node: ast.If = s
        subject: ast.expr | None = None
        default: list[ast.stmt] = []
        while True:
            test = node.test
            matches = (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)
                       and isinstance(test.comparators[0], ast.Constant)
                       and not any(isinstance(n, ast.Call) for n in ast.walk(test.left))
                       and (subject is None or ast.dump(test.left) == ast.dump(subject)))
            if not matches:
                if subject is None:
                    return None
                default = [node]
                break
            assert isinstance(test, ast.Compare)
            subject = test.left
            cases.append((test.comparators[0].value, node.body))
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                node = node.orelse[0]
                continue
            default = node.orelse
            break
        values = [value for value, _ in cases]
        if len(cases) < 2 or len(set(values)) != len(values) or subject is None:
            return None
        (code, t), pre, _ = self.capture(lambda: self.expr(subject))
        if any(impure for _, impure in pre):
            return None
        if (t.k == "name" and all(isinstance(v, str) and v for v in values)
                and len({str(v).lower() for v in values} | {"default"}) == len(values) + 1):
            # Names compare without case, and `Default` is the name of the switch's own pin.
            head, keys = "name", [str(v) for v in values]
        elif (t.k == "int" and all(isinstance(v, int) and not isinstance(v, bool) for v in values)
              and max(values) - min(values) + 1 == len(values)):  # type: ignore[operator]
            head, keys = "int", [str(v) for v in values]
            # The pins in the order of their values, as the node numbers them.
            keys, cases = zip(*sorted(zip(keys, cases, strict=True), key=lambda pair: int(pair[0])))  # type: ignore[assignment]
        else:
            return None
        code, t = self.expr(subject)  # for real now: its binds serve the arms too
        arms = []
        for key, (_, body) in zip(keys, cases, strict=True):
            arms.append(self.arm(key, self.block(body)))
        arms.append(self.arm("Default", self.block(default)))
        lines = [f"(switch {head} {code}", *self.indent(arms)]
        lines[-1] += ")"
        return ["\n".join(lines)]

    def arm(self, pin: str, stmts: list[str]) -> str:
        """One output of a multi-exec node: its statements, or straight on to what follows it."""
        if not stmts:
            return f"(:`{pin}` _)"
        lines = [f"(:`{pin}`", *self.indent(stmts)]
        lines[-1] += ")"
        return "\n".join(lines)

    def orelse(self, stmts: list[ast.stmt]) -> list[str]:
        if not stmts:
            return []
        if len(stmts) == 1 and isinstance(stmts[0], ast.If):
            inner = stmts[0]
            test, pre, _ = self.capture(lambda: self.cond(inner.test))
            if not any(impure for _, impure in pre):
                self.pre += pre
                body = self.block(inner.body) or ["_"]
                lines = [f"(elif {test}", *self.indent(body), *self.indent(self.orelse(inner.orelse))]
                lines[-1] += ")"
                return ["\n".join(lines)]
        body = self.block(stmts)
        if not body:
            return []
        lines = ["(else", *self.indent(body)]
        lines[-1] += ")"
        return ["\n".join(lines)]

    @staticmethod
    def indent(lines: list[str]) -> list[str]:
        return ["  " + line for chunk in lines for line in chunk.split("\n")]

    def loop(self, head: str, first: list[str], body: list[ast.stmt], last: list[str] | None = None) -> list[str]:
        saved = dict(self.wires)
        self.loop_depth += 1
        try:
            code = first + self.block(without_continue(body, [])) + (last or [])
        finally:
            self.loop_depth -= 1
        self.wires = {k: v for k, v in self.wires.items() if k in saved}
        lines = [head, *self.indent(code or ["_"])]
        lines[-1] += ")"
        return ["\n".join(lines)]

    def flagged(self, body: list[ast.stmt]) -> tuple[list[ast.stmt], str | None]:
        """A while loop's body with its breaks turned into a cleared flag (the While Loop macro has no break)."""
        if not breaks_out(body):
            return body, None
        flag = self.temp(BOOL, "run")
        self.emit(self.wr(flag, "true"))
        return replace_breaks(body, flag), flag

    def while_(self, s: ast.While) -> list[str]:
        body, run = self.flagged(s.body)
        test, pre, _ = self.capture(lambda: self.cond(s.test))
        if not any(impure for _, impure in pre):
            self.pre += pre
            if run is not None:
                test = self.rd(run) if test == "true" else f"(and {self.rd(run)} {test})"
            return self.loop(f"(while {test}", [], body)
        # The condition runs statements: it is computed into a flag before the loop and at the end of each turn.
        flag = self.temp(BOOL, "loop")
        self.pre += [(code, True) for code, _ in pre] + [(self.wr(flag, test), True)]
        # The same condition again at the end of each turn: compiled anew, since a name is bound only once.
        self.loop_depth += 1
        try:
            test, pre, _ = self.capture(lambda: self.cond(s.test))
        finally:
            self.loop_depth -= 1
        again = [code for code, _ in pre] + [self.wr(flag, test)]
        if run is None:
            return self.loop(f"(while {self.rd(flag)}", [], body, again)
        guarded = chr(10).join([f"(if {self.rd(run)}", *self.indent(again)]) + ")"
        return self.loop(f"(while (and {self.rd(run)} {self.rd(flag)})", [], body, [guarded])

    def for_(self, s: ast.For) -> list[str]:
        it = s.iter
        if isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range":
            return self.for_range(s, it)
        index_name = None
        index_start: ast.expr | None = None
        target = s.target
        if isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "enumerate":
            if not (isinstance(target, ast.Tuple) and len(target.elts) == 2):
                raise self.fail("enumerate needs `for index, item in`", s)
            index_node, target = target.elts
            assert isinstance(index_node, ast.Name)
            starts = it.args[1:] + [k.value for k in it.keywords if k.arg == "start"]
            index_start = starts[0] if starts else None
            index_name, it = index_node.id, it.args[0]
        if isinstance(it, ast.Call) and isinstance(it.func, ast.Attribute) and it.func.attr in (
            "items", "keys", "values"
        ):
            return self.for_map(s, it.func.value, it.func.attr)
        if isinstance(it, ast.Attribute) and any(isinstance(n, (ast.Subscript, ast.Call)) for n in ast.walk(it.value)):
            # A list held by an object that a lookup or a call gives (`TABLE[key].frames`): the object goes into a
            # local first, or the loop would run the lookup again at every turn and every read.
            (base, bt), pre, _ = self.capture(lambda: self.expr(it.value))
            if bt.k == "object":
                self.pre += pre
                hold = self.temp(bt, "of")
                self.emit(self.wr(hold, base))
                held = self.uid("of")
                self.wires[held] = (self.rd(hold), bt)
                it = ast.copy_location(ast.Attribute(ast.Name(held, ast.Load()), it.attr, ast.Load()), it)
        code, t = self.expr(it)
        if t.k == "map":
            return self.for_map(s, it, "keys")
        if t.k == "set" and isinstance(target, ast.Name) and index_name is None and self.native_loop_fits(
            s, [(target.id, t.a[0])], it
        ):
            value = self.uid("value")
            return self.native_loop(f"(bind {value} (|SetForEach {code})", s, {target.id: (value, t.a[0])}, it)
        if t.k == "set":
            code, t = f"(`{SETL}.Set_ToArray` {code})", T("array", a=t.a)
            code = self.lift(code, t)
        if t.k == "str":
            # A string iterates over its characters.
            code, t = f"(`{SL}.GetCharacterArrayFromString` {code})", T("array", a=(STR,))
        if t.k != "array":
            raise self.fail(f"cannot iterate over {t}", s)
        if not isinstance(target, ast.Name):
            raise self.fail("the loop variable must be one name (read a struct's fields in the body)", s)
        if not (self.container_ref(it) or code.startswith(("_r", "_c"))):
            # Python reads the iterable once; a pure node feeding a loop would be evaluated on every turn.
            hold = self.temp(t, "each")
            self.emit(self.wr(hold, code))
            code = self.rd(hold)
        start = self.expr(index_start, INT)[0] if index_start is not None else ""
        if by_ref(t.a[0]) and self.only_read_in(target.id, s, t.a[0]):
            # Blueprint's way through an array it only reads: Get (a ref) reads the element in place, where For
            # Each would copy it out of the array. The loop is a For Each over the indices: its own Get has
            # nothing wired to it, and it reads the length on every turn as Python's loop does.
            index = self.uid("i")
            loop_wires = {target.id: (self.array_item(code, index), t.a[0])}
            if index_name is not None:
                loop_wires[index_name] = (f"(+ {index} {start})" if start else index, INT)
            return self.wired_loop(f"(for ({self.uid('unread')} {index}) {code}", [], s.body, loop_wires)
        element, index = self.uid("e"), self.uid("i")
        self.declare(target.id, t.a[0], s)
        first = [self.wr(self.local_name(target.id), element)]
        if index_name is not None:
            self.wires[index_name] = (f"(+ {index} {start})" if start else index, INT)
        return self.loop(f"(for ({element} {index}) {code}", first, s.body)

    def only_read_in(self, name: str, loop: ast.For, element: T) -> bool:
        """Whether a loop variable is only read, and only inside its loop (Python keeps it after the loop): then
        it can be the array's element in place. A struct's members changed through it (`x.n = 1`,
        `x.items.append(...)`) need it to be a copy, as the Python game's list holds values here."""
        # This loop (also one the translator makes for a generator or a comprehension: it holds the source's own
        # nodes), and any loop or comprehension that binds the same name again before reading it. Not a loop
        # around this one: after this loop ends, its body reads this loop's last element.
        def binds(target: ast.AST) -> bool:
            return any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(target))

        scopes: list[ast.AST] = [loop]
        for other in ast.walk(self.fn.node):
            around = other is not loop and any(n is loop for n in ast.walk(other))
            if isinstance(other, ast.For) and binds(other.target) and not around:
                scopes.append(other)
            elif isinstance(other, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) and any(
                binds(gen.target) for gen in other.generators
            ):
                scopes.append(other)
        inside = {id(node) for scope in scopes for node in ast.walk(scope)}
        for node in ast.walk(self.fn.node):
            if isinstance(node, ast.Name) and node.id == name and id(node) not in inside:
                return False
        for node in ast.walk(loop):
            targets: list[ast.AST] = []
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
            elif isinstance(node, (ast.AugAssign, ast.AnnAssign)) or (isinstance(node, ast.For) and node is not loop):
                targets = [node.target]
            elif isinstance(node, ast.Delete):
                targets = list(node.targets)
            elif isinstance(node, (ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp)):
                targets = [gen.target for gen in node.generators]
            for target in targets:
                for part in ast.walk(target):
                    root = part
                    while isinstance(root, (ast.Attribute, ast.Subscript)):
                        root = root.value
                    # The variable itself rebound, or a member of a struct value changed through it (an object's
                    # members change in the object, which the array holds by reference).
                    if isinstance(root, ast.Name) and root.id == name and (root is part or element.k != "object"):
                        return False
            if element.k == "struct" and isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                root = node.func.value
                while isinstance(root, (ast.Attribute, ast.Subscript)):
                    root = root.value
                if isinstance(root, ast.Name) and root.id == name:
                    return False
        return True

    def for_range(self, s: ast.For, it: ast.Call) -> list[str]:
        if not isinstance(s.target, ast.Name):
            raise self.fail("range needs one loop variable", s)
        args = [self.expr(a, INT)[0] for a in it.args]
        if len(args) == 3:
            # A step other than one: a counted while loop.
            name = s.target.id
            self.declare(name, INT, s)
            step_value = self.p.const(self.mod, it.args[2])
            compare = "<" if step_value > 0 else ">"
            self.emit(self.wr(name, args[0]))
            bump = [self.wr(name, f"(+ {self.rd(name)} {args[2]})")]
            body, run = self.flagged(s.body)
            test = f"({compare} {self.rd(name)} {args[1]})"
            if run is not None:
                test = f"(and {self.rd(run)} {test})"
            return self.loop(f"(while {test}", [], body, bump)
        wire = self.uid("i")
        self.wires[s.target.id] = (wire, INT)
        bounds = f"(range {args[0]})" if len(args) == 1 else f"(range {args[0]} {args[1]})"
        return self.loop(f"(for {wire} {bounds}", [], s.body)

    def for_map(self, s: ast.For, source: ast.expr, mode: str) -> list[str]:
        code, t = self.expr(source)
        if t.k != "map":
            raise self.fail(f".{mode}() needs a map, not {t}", s)
        key_t, value_t = t.a
        target = s.target
        # The map's keys and values as arrays, taken once (Keys and Values run when the loop starts, in the same
        # order), then read by index. Blueprint's own For Each Loop (Map) would be the node to use, but the Graph
        # DSL wires the end of its loop body on to the statements after it, so it is not written here.
        if mode == "items":
            if not (isinstance(target, ast.Tuple) and len(target.elts) == 2):
                raise self.fail("items() needs `for key, value in`", s)
            key_node, value_node = target.elts
            assert isinstance(key_node, ast.Name) and isinstance(value_node, ast.Name)
            loop_vars = [(key_node.id, key_t, "Map_Keys"), (value_node.id, value_t, "Map_Values")]
        elif not isinstance(target, ast.Name):
            raise self.fail(f"a map loop over {mode}() needs one loop variable", s)
        elif mode == "values":
            loop_vars = [(target.id, value_t, "Map_Values")]
        else:
            loop_vars = [(target.id, key_t, "Map_Keys")]
        if self.native_loop_fits(s, [(name, item_t) for name, item_t, _ in loop_vars], source):
            key, value = self.uid("key"), self.uid("value")
            pins = {"Map_Keys": key, "Map_Values": value}
            wires = {name: (pins[function], item_t) for name, item_t, function in loop_vars}
            return self.native_loop(f"(bind ({key} {value}) (|MapForEach {code})", s, wires, source)
        arrays = []
        for _, _, function in loop_vars:
            wire = self.uid("keys" if function == "Map_Keys" else "values")
            self.emit(f"(bind {wire} (`{MAPL}.{function}` {code}))")
            arrays.append(wire)
        index = self.uid("i")
        first = []
        loop_wires = {}
        for (name, item_t, _), array in zip(loop_vars, arrays, strict=True):
            if by_ref(item_t) and self.only_read_in(name, s, item_t):
                loop_wires[name] = (self.array_item(array, index), item_t)
            else:
                self.declare(name, item_t, s)
                first.append(self.wr(self.local_name(name), self.array_item(array, index)))
        return self.wired_loop(f"(for ({self.uid('unread')} {index}) {arrays[0]}", first, s.body, loop_wires)

    def native_loop_fits(self, s: ast.For, loop_vars: list[tuple[str, T]], container: ast.expr) -> bool:
        """Whether a map or set loop can be Blueprint's own For Each Loop (Map) or (Set). Its loop body ends with
        a bare `(return)`, which in a graph without a result node (a function without outputs, an event) only
        ends the chain: the Graph DSL would otherwise wire the body's end on to the statements after the loop.
        Not with a `break` or `return` in the body, nor when the body changes the container (the node reads it
        by position at every turn), and only for variables read as they are: the node gives a key or value by
        calling a function each time a statement reads it, which copies a struct or a string."""
        if self.fn.returns or any(isinstance(n, (ast.Break, ast.Return)) for n in ast.walk(s)):
            return False
        path = dotted(container)
        if path is not None and any(overlaps(changed, path) for changed in changed_paths(s)
                                    if changed not in {name for name, _ in loop_vars}):
            return False
        return all(t.k not in ("struct", "str", "array", "map", "set", "any") and self.only_read_in(name, s, t)
                   for name, t in loop_vars)

    def calls_out(self, node: ast.AST) -> bool:
        """Whether code calls a function of the sources or an engine function with an exec pin: either may change
        any container of the game."""
        for sub in ast.walk(node):
            if not isinstance(sub, ast.Call):
                continue
            func = sub.func
            if isinstance(func, ast.Name) and (func.id in PURE_BUILTINS or self.p.struct(func.id) is not None):
                continue
            if isinstance(func, ast.Attribute) and (func.attr in READERS or (
                    isinstance(func.value, ast.Name) and func.value.id == "math")):
                continue
            ref = self.engine_ref(func)
            if ref is not None and self.api.get(ref).pure:
                continue
            return True
        return False

    def native_loop(self, head: str, s: ast.For, wires: dict[str, tuple[str, T]], container: ast.expr) -> list[str]:
        """A For Each Loop (Map) or (Set): the loop body in its Loop Body pin, ended there; what follows the loop
        goes on from Completed. When the body calls out, its key and value are kept in locals at the start of each
        turn, as Python binds them: a callee that changes the map would change what the node gives."""
        saved = dict(self.wires)
        first: list[str] = []
        if dotted(container) is not None and self.calls_out(s):
            for name, (pin, t) in wires.items():
                self.declare(name, t, s)
                first.append(self.wr(self.local_name(name), pin))
            wires = {}
        self.wires.update(wires)
        self.loop_depth += 1
        try:
            stmts = first + self.block(without_continue(s.body, []))
        finally:
            self.loop_depth -= 1
            self.wires = {k: v for k, v in self.wires.items() if k in saved}
            self.wires.update(saved)
        lines = [head, *self.indent([self.arm("then", [*stmts, "(return)"]), "(:`CompletedPin` _)"])]
        lines[-1] += ")"
        return ["\n".join(lines)]

    def wired_loop(self, head: str, first: list[str], body: list[ast.stmt], wires: dict[str, tuple[str, T]]
                   ) -> list[str]:
        """A loop whose variables read the loop's own pins: they exist only inside it."""
        saved = {name: self.wires[name] for name in wires if name in self.wires}
        self.wires.update(wires)
        try:
            return self.loop(head, first, body)
        finally:
            for name in wires:
                self.wires.pop(name, None)
            self.wires.update(saved)

    # -- assignment --------------------------------------------------------------------------------------------

    def assign(self, target: ast.AST, value: ast.expr, declared: T | None) -> list[str]:
        if isinstance(target, ast.Tuple):
            return self.assign_many(target, value)
        want = declared or self.target_type(target)
        empty_call = isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in (
            "set", "list", "dict") and not value.args
        if (empty_call or (isinstance(value, (ast.List, ast.Dict)) and not getattr(value, "elts", None) and not
                           getattr(value, "keys", None))) and want is not None and want.k in (
            "array", "map", "set") and isinstance(target, ast.Name) and target.id not in self.wires:
            # An emptied local container: cleared in place.
            name = target.id
            if self.is_local(name):
                self.declare(name, want)
                if self.starts_empty(target):
                    return []
                ref = {"array": f"{AL}.Array_Clear", "map": f"{MAPL}.Map_Clear", "set": f"{SETL}.Set_Clear"}[want.k]
                return [f"(`{ref}` {self.rd(self.local_name(name))})"]
        if isinstance(target, ast.Name) and isinstance(value, ast.Subscript) and not isinstance(value.slice, ast.Slice):
            alias = self.element_alias(target, value)
            if alias is not None:
                return alias
        code, have = self.expr(value, want)
        if (isinstance(target, ast.Name) and isinstance(value, ast.Constant) and not value.value
                and self.is_local(target.id) and self.starts_empty(target)):
            self.declare(target.id, want or have, target)
            return []
        return self.store(target, code, have)

    def element_alias(self, target: ast.Name, value: ast.Subscript) -> list[str] | None:
        """`x = data.items[i]` where `items` is the map's data (MapData, which nothing changes at run time) and x
        a struct only read afterwards, by the statements after this one in its block: x reads the element in
        place (Get (a ref)) instead of copying it into a local. The other bindings of x must each come before
        their own reads (x is then a local there). Nothing that the index or the array's owner reads may change
        before x is last read: no assignment to those variables or members, no call to a function that may
        change such a member (the last statement that reads x may assign them: it reads first)."""
        name = target.id
        if name in self.aliases and self.aliases[name] == id(target):
            # The same statement compiled again (a loop body is compiled twice): the wire is made anew, since
            # its index may read binds of this pass.
            self.wires.pop(name, None)
        if name in self.params or name in self.wires or name in self.shadow:
            return None
        allowed = (ast.Name, ast.Constant, ast.Attribute, ast.Subscript, ast.BinOp, ast.UnaryOp, ast.operator,
                   ast.unaryop, ast.expr_context)
        if (not all(isinstance(n, allowed) and not (isinstance(n, ast.Subscript) and dotted(n.value) is None)
                    for n in ast.walk(value.slice)) or dotted(value.value) is None
                or any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(value))):
            return None
        rest = self.rest
        reads = [k for k, st in enumerate(rest) if any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(st))]
        if not reads or any(name in changed_paths(st) for st in rest) or not self.bound_before_reads(name, target):
            return None
        # What the element depends on: the array's path, what its index reads, and what any element read in place
        # that the index reads depends on in turn.
        watched = read_paths(value.slice) | {dotted(value.value) or ""}
        for path in list(watched):
            watched |= self.alias_reads.get(path.split(".")[0], set())
        if self.changed_before_read(rest, name, watched, False)[0]:
            return None
        if any(isinstance(n, (ast.Assign, ast.AugAssign, ast.Call)) and self.rooted_at(n, name)
               for st in rest for n in ast.walk(st)):
            return None  # a member changed through it: the Python game's struct is a copy
        (pair, pre, _) = self.capture(lambda: (self.expr(value.value), self.expr(value.slice, INT)))
        (base, bt), _ = pair
        if (any(impure for _, impure in pre) or bt.k != "array" or bt.a[0].k != "struct"
                or f"`{ROOT}/MapData." not in base):
            return None
        # Compiled again for real: the pure binds it makes (a struct broken for the index) serve the statements
        # after this one too.
        base, _ = self.expr(value.value)
        index, _ = self.expr(value.slice, INT)
        self.wires[name] = (self.array_item(base, index), bt.a[0])
        self.aliases[name] = id(target)
        self.alias_reads[name] = watched
        return []

    def changed_before_read(self, stmts: list[ast.stmt], name: str, watched: set[str], changed: bool
                            ) -> tuple[bool, bool]:
        """Follows statements in the order they run: whether a name may be read after something it depends on
        may have changed, and whether that may have happened by their end. A loop's body is followed twice: what
        one turn changes reaches the reads of the next."""
        def reads(node: ast.AST) -> bool:
            return any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(node))

        for st in stmts:
            if isinstance(st, (ast.If, ast.While, ast.For)):
                head = st.iter if isinstance(st, ast.For) else st.test
                if changed and reads(head):
                    return True, True
                changed = changed or self.may_change(head, watched) or (isinstance(st, ast.For) and any(
                    overlaps(path, w) for path in changed_paths(ast.Assign([st.target], ast.Constant(0)))
                    for w in watched))
                body = st.body if isinstance(st, ast.If) else st.body + st.body
                bad, after_body = self.changed_before_read(body, name, watched, changed)
                bad_else, after_else = self.changed_before_read(st.orelse, name, watched, changed)
                if bad or bad_else:
                    return True, True
                changed = after_body or after_else
                if not isinstance(st, ast.If) and changed and reads(head):
                    return True, True  # the head runs again after a turn
                continue
            if reads(st) and (changed or (self.may_change(st, watched) and not (
                    # An assignment reads its value before it stores.
                    isinstance(st, (ast.Assign, ast.AugAssign, ast.AnnAssign)) and st.value is not None
                    and not self.may_change(st.value, watched)))):
                return True, True
            changed = changed or self.may_change(st, watched)
        return False, changed

    def may_change(self, node: ast.AST, watched: set[str]) -> bool:
        """Whether code may change a variable or member of these paths: by assigning it, or by calling a function
        that changes members of that name (or the engine, whose events may)."""
        if any(overlaps(changed, path) for changed in changed_paths(node) for path in watched):
            return True
        # A call can change the members of an object, not those of a local struct or an element read in place.
        members: set[str] = set()
        for path in watched:
            root, *parts = path.split(".")
            known = self.wires.get(root, (None, None))[1] or self.locals.get(root) or self.params.get(root)
            if root not in self.alias_reads and not (known is not None and known.k == "struct"):
                members.update(parts)
        if not members:
            return False
        writers = set().union(*(member_writers(self.p).get(m, set()) for m in members))
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                func = sub.func
                called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
                if called in writers:
                    return True
                if ENGINE in writers and (called == "spawn" or (
                        (ref := self.engine_ref(func)) is not None and not self.api.get(ref).pure)):
                    return True
        return False

    def bound_before_reads(self, name: str, target: ast.Name) -> bool:
        """Whether every read of a name outside the statements after `target` in its block comes after another
        binding of it, in the same block or one around it: then x is a local there, and the element read in
        place serves only the reads after `target`."""
        def mentions(node: ast.AST) -> bool:
            return any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(node))

        def binds_first(st: ast.stmt) -> bool:
            single = (st.targets[0] if len(st.targets) == 1 else None) if isinstance(st, ast.Assign) else (
                st.target if isinstance(st, ast.AnnAssign) else None)
            value = st.value if isinstance(st, (ast.Assign, ast.AnnAssign)) else None
            return (isinstance(single, ast.Name) and single.id == name and value is not None
                    and (single is target or not mentions(value)))

        def covered(stmts: list[ast.stmt]) -> bool:
            for st in stmts:
                if binds_first(st):
                    return True  # the statements after it in this block read this binding
                if not mentions(st):
                    continue
                if isinstance(st, ast.If) and not mentions(st.test):
                    if not (covered(st.body) and covered(st.orelse)):
                        return False
                elif isinstance(st, (ast.While, ast.For)) and not st.orelse and not mentions(
                        st.test if isinstance(st, ast.While) else ast.Tuple([st.target, st.iter], ast.Load())):
                    if not covered(st.body):
                        return False
                else:
                    return False
            return True

        return covered(self.fn.node.body)

    @staticmethod
    def rooted_at(node: ast.AST, name: str) -> bool:
        """Whether an assignment changes, or a call is made on, a member of the name (`x.a = 1`, `x.items.append`)."""
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AugAssign) \
            else [node.func.value] if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) else []
        for target in targets:
            root = target
            while isinstance(root, (ast.Attribute, ast.Subscript)):
                root = root.value
            if isinstance(root, ast.Name) and root.id == name and root is not target:
                return True
        return False

    def starts_empty(self, target: ast.Name) -> bool:
        """Whether assigning a zero value (0, false, "", None, an empty container) to this local can be left out:
        the virtual machine zeroes a function's locals when it is called, and this is the local's first mention,
        outside any loop (a loop's next turn would see the previous turn's value)."""
        name = target.id
        return (name not in self.params and name not in self.wires and self.loop_depth == 0
                and self.first_seen.get(name) == id(target))

    def is_local(self, name: str) -> bool:
        if name in self.locals or name in self.shadow:
            return True
        return not (name in self.params or self.find_global(name) is not None)

    def target_type(self, target: ast.AST) -> T | None:
        if isinstance(target, ast.Name):
            if target.id in self.locals:
                return self.locals[target.id]
            if target.id in self.shadow:
                return self.params[target.id]
            found = self.find_global(target.id)
            return found[1] if found else None
        try:
            (_, t), _, _ = self.capture(lambda: self.expr(self.load(target)))
            return None if t.k == "any" else t
        except SourceError:
            return None

    def assign_many(self, target: ast.Tuple, value: ast.expr) -> list[str]:
        names = target.elts
        if (isinstance(value, ast.IfExp) and isinstance(value.body, ast.Tuple) and isinstance(value.orelse, ast.Tuple)
                and len(value.body.elts) == len(value.orelse.elts) == len(names)):
            # `a, b = (x, y) if c else (z, w)`: one conditional expression per name.
            picks = [ast.copy_location(ast.IfExp(value.test, x, y), value)
                     for x, y in zip(value.body.elts, value.orelse.elts, strict=True)]
            value = ast.copy_location(ast.Tuple(picks, ast.Load()), value)
        if isinstance(value, ast.Tuple):
            if len(value.elts) != len(names):
                raise self.fail("unpacking count mismatch", value)
            # All right-hand sides are read before any target is written, as in Python.
            staged = []
            for item, name in zip(value.elts, names, strict=True):
                code, t = self.expr(item, self.target_type(name))
                if len(names) > 1 and not is_literal(code):
                    hold = self.temp(t if t.k != "any" else (self.target_type(name) or t), "swap")
                    self.emit(self.wr(hold, code))
                    code = self.rd(hold)
                staged.append((name, code, t))
            out: list[str] = []
            for name, code, t in staged:
                out += self.store(name, code, t)
            return out
        outs = self.outputs(value) if isinstance(value, ast.Call) else None
        if outs is None or len(outs) != len(names):
            # A struct of the sources unpacks into its fields, in order (what Python's tuples do).
            if outs is not None and len(outs) == 1:
                code, t = outs[0]
            else:
                (code, t), _, _ = self.capture(lambda: self.expr(value))
                if t.k == "struct":
                    code, t = self.expr(value)
            struct = self.p.struct(t.n) if t.k == "struct" else None
            if struct is None or len(struct.fields) != len(names):
                raise self.fail(f"cannot unpack {ast.unparse(value)} into {len(names)} names", value)
            hold = self.temp(t, "unpack")
            self.emit(self.wr(hold, code))
            outs = [self.struct_field(self.rd(hold), t, f.name, value) for f in struct.fields]
        out = []
        for name, (code, t) in zip(names, outs, strict=True):
            out += self.store(name, code, t)
        return out

    def store(self, target: ast.AST, code: str, have: T) -> list[str]:
        if isinstance(target, ast.Name):
            name = target.id
            if name in self.wires:
                raise self.fail(f"{name} is a loop counter and cannot be assigned", target)
            found = None if (name in self.locals or name in self.shadow) else self.find_global(name)
            if found is not None:
                return [self.set_global(found[0], name if found[2] is None else found[2], self.fit(code, have, found[1]))]
            self.declare(name, have, target)
            want = self.locals.get(name) or self.params.get(name)
            return [self.wr(self.local_name(name), self.fit(code, have, want))]
        if isinstance(target, ast.Attribute):
            return self.store_attribute(target, code, have)
        if isinstance(target, ast.Subscript) and not self.container_ref(target.value):
            # A container held inside a struct or another container: changed in a copy, then stored back.
            base, bt = self.expr(target.value)
            hold = self.temp(bt, "edit")
            inner = ast.Subscript(ast.Name(hold, ast.Load()), target.slice, ast.Store())
            ast.copy_location(inner, target)
            ast.fix_missing_locations(inner)
            return [self.wr(hold, base), *self.store(inner, code, have), *self.store(target.value, self.rd(hold), bt)]
        if isinstance(target, ast.Subscript):
            base, bt = self.expr(target.value)
            if bt.k == "array":
                index, _ = self.expr(target.slice, INT)
                return [f"(`{AL}.Array_Set` {base} {index} {self.fit(code, have, bt.a[0])} false)"]
            if bt.k == "map":
                key, kt = self.expr(target.slice, bt.a[0])
                return [f"(`{MAPL}.Map_Add` {base} {self.fit(key, kt, bt.a[0])} {self.fit(code, have, bt.a[1])})"]
            raise self.fail(f"cannot index-assign {bt}", target)
        raise self.fail(f"cannot assign to {ast.unparse(target)}", target)

    def store_attribute(self, target: ast.Attribute, code: str, have: T) -> list[str]:
        name = target.attr
        base_node = target.value
        if isinstance(base_node, ast.Name):
            module = self.module_named(base_node.id)
            if module is not None and name in module.globals:
                return [self.set_global(module, name, self.fit(code, have, module.globals[name][0]))]
            if base_node.id == "self" and self.cls is not None:
                found = self.p.field_of(self.cls.name, name)
                return [f"(set `self.{name}` {self.fit(code, have, found[1].type if found else None)})"]
        base, bt = self.expr(base_node)
        if bt.k == "object":
            found = self.p.field_of(bt.n, name)
            owner = f"{ROOT}/{found[0].name}" if found else self.path(bt)
            return [f"(set `{owner}.{name}` {self.fit(code, have, found[1].type if found else None)} {base})"]
        if bt.k == "struct":
            struct = self.p.struct(bt.n)
            if struct is None:
                # A member of an engine struct held in a local (`settings.AutoExposureBias = 1.0`): its type is
                # unknown to the translator, the value goes as it is.
                if not (isinstance(base_node, ast.Name) and base_node.id in self.locals):
                    raise self.fail(f"cannot set a member of the engine struct {bt.n} outside a local", target)
                return [f"(setmembers `{bt.n}` :`StructRef` {base} :`{name}` {code})"]
            index = struct.index(name)
            if index < 0:
                raise self.fail(f"{bt.n} has no field {name}", target)
            value = self.fit(code, have, struct.fields[index].type)
            if self.is_reference(base_node):
                return [f"(setmembers `{self.path(bt)}` :`StructRef` {base} :`{name}` {value})"]
            # A struct inside a container: changed in a copy, then stored back.
            copy = self.temp(bt, "edit")
            return [
                self.wr(copy, base),
                f"(setmembers `{self.path(bt)}` :`StructRef` {self.rd(copy)} :`{name}` {value})",
                *self.store(base_node, self.rd(copy), bt),
            ]
        raise self.fail(f"cannot set {name} on {bt}", target)

    def container_ref(self, node: ast.AST) -> bool:
        """Whether `node` reads a container in place: a variable, or a member of an object."""
        if isinstance(node, ast.Name):
            return True
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and (
                node.value.id == "self" or self.module_named(node.value.id) is not None
            ):
                return True
            (_, t), _, _ = self.capture(lambda: self.expr(node.value))
            return t.k == "object"
        return False

    def is_reference(self, node: ast.AST) -> bool:
        """Whether `node` reads a variable in place (a struct there can be modified by reference)."""
        if isinstance(node, ast.Name):
            return node.id not in self.wires and (node.id in self.locals or node.id in self.shadow)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
            return True
        return False

    # -- names -------------------------------------------------------------------------------------------------

    def module_named(self, name: str) -> Module | None:
        if name in self.locals or name in self.params or name in self.wires:
            return None
        if name in self.mod.imports:
            source, original = self.mod.imports[name]
            if not original:
                return self.p.modules.get(source)
            return None
        return self.p.modules.get(name) if name != self.mod.name else self.mod

    def lookup(self, name: str) -> tuple[Module, str] | None:
        """The module and name that a bare name refers to (its own module's, or an imported one)."""
        if name in self.mod.imports:
            source, original = self.mod.imports[name]
            if original and source in self.p.modules:
                return self.p.modules[source], original
        return (self.mod, name)

    def find_global(self, name: str) -> tuple[Module, T, str | None] | None:
        found = self.lookup(name)
        if found is not None and found[1] in found[0].globals:
            return found[0], found[0].globals[found[1]][0], found[1]
        return None

    def globals_object(self) -> str:
        if self.cls is not None and self.cls.name == "DoomGlobals":
            return "self"
        self.uses_globals = True
        return self.rd(GLOBALS_LOCAL)

    def get_global(self, module: Module, name: str) -> str:
        return f"(`{ROOT}/DoomGlobals.{module.name}_{name}` {self.globals_object()})"

    def set_global(self, module: Module, name: str, code: str) -> str:
        return f"(set `{ROOT}/DoomGlobals.{module.name}_{name}` {code} {self.globals_object()})"

    def literal(self, value: Any, t: T, want: T | None) -> tuple[str, T]:
        if isinstance(value, bool):
            return ("true" if value else "false"), BOOL
        if isinstance(value, int):
            return (f"{value}.0", FLOAT) if (want is not None and want.k == "float") or t.k == "float" else (
                str(value), INT)
        if isinstance(value, float):
            return number(value), FLOAT
        if isinstance(value, str):
            # A key of the keyboard or mouse is written as its name ("Enter"), as a pin's default value.
            literal_kind = want is not None and (want.k in ("name", "enum") or (want.k == "struct" and want.n == "Key"))
            return quote(value), (want if literal_kind else STR)
        raise self.fail(f"no literal for {value!r}")

    def name(self, node: ast.Name, want: T | None) -> tuple[str, T]:
        name = node.id
        if name == "self":
            if self.cls is None:
                raise self.fail("self outside a class", node)
            return "self", T("object", self.cls.name)
        if name in self.wires:
            return self.wires[name]
        if name in self.shadow:
            return self.rd(name + "_v"), self.params[name]
        if name in self.params:
            return name, self.params[name]
        if name in self.locals:
            return self.rd(name), self.locals[name]
        found = self.lookup(name)
        if found is not None:
            module, original = found
            if original in module.consts:
                t, value = module.consts[original]
                return self.literal(value, t, want)
            if original in module.globals:
                return self.get_global(module, original), module.globals[original][0]
        if self.p.cls(name) is not None:
            return quote(f"{ROOT}/{name}.{name}_C"), T("class", name)
        if name in ENGINE_CLASS_VALUES:
            return quote(f"/Script/Engine.{name}"), T("class", name)
        raise self.fail(f"unknown name {name}", node)

    # -- expressions -------------------------------------------------------------------------------------------

    def cond(self, node: ast.expr) -> str:
        if isinstance(node, ast.BoolOp):
            return self.boolop(node, True)[0]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return negate(self.cond(node.operand))
        code, t = self.expr(node)
        return self.truthy(code, t)

    def lift(self, code: str, t: T, impure: bool = True) -> str:
        """Run `code` as a statement before the current one; returns the name bound to its result."""
        name = self.uid("c")
        self.emit(f"(bind {name} {code})", impure)
        return name

    def expr(self, node: ast.expr, want: T | None = None) -> tuple[str, T]:
        try:
            return self.expression(node, want)
        except SyntaxError as exc:
            raise self.fail(str(exc), node) from None
        except KeyError as exc:
            raise self.fail(str(exc.args[0]) if exc.args else "unknown", node) from None

    def expression(self, node: ast.expr, want: T | None) -> tuple[str, T]:
        if isinstance(node, ast.Constant):
            if node.value is None:
                return "null", (want or ANY)
            return self.literal(node.value, ANY, want)
        if isinstance(node, ast.Name):
            return self.name(node, want)
        if isinstance(node, ast.Attribute):
            return self.attribute(node, want)
        if isinstance(node, ast.Subscript):
            return self.subscript(node)
        if isinstance(node, ast.Call):
            outs = self.outputs(node, want)
            if outs is None:
                raise self.fail(f"{ast.unparse(node.func)} gives no value", node)
            if not outs:
                return "", VOID
            return outs[0]
        if isinstance(node, (ast.BinOp, ast.UnaryOp)):
            try:
                value = self.p.const(self.mod, node)
                return self.literal(value, ANY, want)
            except (NotConst, TypeError, ZeroDivisionError):
                pass
            return self.binop(node, want) if isinstance(node, ast.BinOp) else self.unary(node, want)
        if isinstance(node, ast.BoolOp):
            return self.boolop(node, False)
        if isinstance(node, ast.Compare):
            return self.compare(node), BOOL
        if isinstance(node, ast.IfExp):
            return self.ifexp(node, want)
        if isinstance(node, ast.JoinedStr):
            return self.fstring(node), STR
        if isinstance(node, (ast.List, ast.Tuple)) and want is not None and want.k == "array":
            return self.array_literal(node, want)
        if isinstance(node, ast.Tuple) and want is not None and want.k == "struct":
            return self.make_struct(want, list(node.elts), {}, node)
        if isinstance(node, ast.List) or (isinstance(node, ast.Tuple) and (want is None or want.k == "any")):
            # A tuple of values is a list here (a Blueprint has no tuple values).
            if not node.elts:
                raise self.fail("an empty list needs a declared type", node)
            head = node.elts[0]
            if isinstance(head, ast.Starred):
                first = self.capture(lambda: self.expr(head.value))[0][1]
                return self.array_literal(node, first)
            first = self.capture(lambda: self.expr(head))[0][1]
            return self.array_literal(node, T("array", a=(first,)))
        if isinstance(node, ast.Dict) and want is not None and want.k == "map":
            if not node.keys:
                return self.empty(want), want
            hold = self.temp(want, "map")
            self.clear(hold, want)
            for key_node, value_node in zip(node.keys, node.values, strict=True):
                assert key_node is not None
                key, kt = self.expr(key_node, want.a[0])
                value, vt = self.expr(value_node, want.a[1])
                self.emit(f"(`{MAPL}.Map_Add` {self.rd(hold)} {self.fit(key, kt, want.a[0])} "
                          f"{self.fit(value, vt, want.a[1])})")
            return self.rd(hold), want
        if isinstance(node, (ast.Set, ast.Tuple, ast.List)) and want is not None and want.k == "set":
            if not node.elts:
                return self.empty(want), want
            hold = self.temp(want, "set")
            self.clear(hold, want)
            for item in node.elts:
                code, t = self.expr(item, want.a[0])
                self.emit(f"(`{SETL}.Set_Add` {self.rd(hold)} {self.fit(code, t, want.a[0])})")
            return self.rd(hold), want
        if isinstance(node, (ast.ListComp, ast.DictComp)):
            return self.comprehension(node, want)
        raise self.fail(f"unsupported expression {type(node).__name__}: {ast.unparse(node)}", node)

    def array_literal(self, node: ast.List | ast.Tuple, want: T) -> tuple[str, T]:
        if not node.elts:
            return self.empty(want), want
        if any(isinstance(item, ast.Starred) for item in node.elts):
            # `[*a, b]`: a new list that the parts are added to in order.
            hold = self.temp(want, "list")
            self.clear(hold, want)
            for item in node.elts:
                if isinstance(item, ast.Starred):
                    code, _ = self.expr(item.value, want)
                    self.emit(f"(`{AL}.Array_Append` {self.rd(hold)} {code})")
                else:
                    code, t = self.expr(item, want.a[0])
                    self.emit(f"(`{AL}.Array_Add` {self.rd(hold)} {self.fit(code, t, want.a[0])})")
            return self.rd(hold), want
        items = []
        for item in node.elts:
            code, t = self.expr(item, want.a[0])
            items.append(self.fit(code, t, want.a[0]))
        return f"(`|MakeArray` {' '.join(items)} :!type {quote(self.spell(want.a[0]))})", want

    def comprehension(self, node: ast.ListComp | ast.DictComp, want: T | None) -> tuple[str, T]:
        """[elt for x in xs if c], {k: v for ...}: a temporary list or map filled by a loop that runs before the
        statement."""
        if len(node.generators) != 1:
            raise self.fail("only one `for` in a comprehension", node)
        gen = node.generators[0]
        kind = "map" if isinstance(node, ast.DictComp) else "array"
        if want is None or want.k != kind:
            raise self.fail(f"a comprehension needs a declared {'dict' if kind == 'map' else 'list'} type "
                            "(annotate the target)", node)
        result = self.temp(want, "map" if kind == "map" else "list")
        if isinstance(node, ast.DictComp):
            store = ast.Subscript(ast.Name(result, ast.Load()), node.key, ast.Store())
            body: list[ast.stmt] = [ast.Assign([store], node.value)]
        else:
            body = [ast.Expr(ast.Call(ast.Attribute(ast.Name(result, ast.Load()), "append", ast.Load()), [node.elt],
                                      []))]
        for test in reversed(gen.ifs):
            body = [ast.If(test, body, [])]
        loop = ast.For(gen.target, gen.iter, body, [])
        ast.fix_missing_locations(ast.copy_location(loop, node))
        for sub in ast.walk(loop):
            ast.copy_location(sub, node)
        self.clear(result, want)
        for line in self.for_(loop):
            self.emit(line)
        return self.rd(result), want

    def fstring(self, node: ast.JoinedStr) -> str:
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant):
                parts.append(quote(str(value.value)))
            elif isinstance(value, ast.FormattedValue):
                inner = value.value
                if isinstance(inner, ast.IfExp) and value.format_spec is None:
                    # Each branch is formatted on its own, whatever its type.
                    as_text = [ast.copy_location(ast.Call(ast.Name("str", ast.Load()), [b], []), b)
                               for b in (inner.body, inner.orelse)]
                    inner = ast.copy_location(ast.IfExp(inner.test, *as_text), inner)
                code, t = self.expr(inner)
                if value.format_spec is not None:
                    parts.append(self.formatted(code, t, value.format_spec))
                else:
                    parts.append(self.to_str(code, t))
        if not parts:
            return '""'
        out = parts[0]
        for part in parts[1:]:
            out = f"(`{SL}.Concat_StrStr` {out} {part})"
        return out

    def to_str(self, code: str, t: T) -> str:
        if t.k == "str":
            return code
        conv = {"int": "Conv_IntToString", "float": "Conv_DoubleToString", "bool": "Conv_BoolToString",
                "name": "Conv_NameToString", "byte": "Conv_ByteToString"}.get(t.k)
        if conv is None:
            raise self.fail(f"cannot turn {t} into a string")
        return f"(`{SL}.{conv}` {code})"

    def engine_pure(self, ref: str, pins: dict[str, str]) -> str:
        """A pure engine node with its input pins given by name (checked against the node's schema)."""
        known = {pin.name for pin in self.api.get(ref).inputs}
        for name in pins:
            if name not in known:
                raise self.fail(f"{ref} has no input pin {name}")
        return f"(`{ref}` {' '.join(f':`{name}` {code}' for name, code in pins.items())})"

    def formatted(self, code: str, t: T, spec_node: ast.expr) -> str:
        """`{value:spec}` of an f-string: the engine's number-to-text conversions do the formatting.

        Supported: `+` (always a sign), `0<n>` (at least n digits; unlike Python the sign is not counted) and `d`
        or `.<n>f` (n decimals, rounded half to even). The text is formatted for the current culture, which
        for the game's numbers (no grouping) only matters in a culture whose decimal mark is not a point.
        """
        spec = "".join(str(v.value) for v in getattr(spec_node, "values", []) if isinstance(v, ast.Constant))
        match = FORMAT_SPEC.fullmatch(spec)
        if match is None or any(not isinstance(v, ast.Constant) for v in getattr(spec_node, "values", [])):
            raise self.fail(f"format spec {spec!r} is not supported (+, 0<digits>, d, .<places>f)", spec_node)
        sign = "true" if match["sign"] else "false"
        digits = match["width"] or "1"
        places = match["places"]
        if match["kind"] == "d" or (not match["kind"] and places is None and t.k == "int"):
            if t.k != "int":
                raise self.fail(f"format spec {spec!r} needs an integer, not {t}", spec_node)
            text = self.engine_pure(f"{TL}.Conv_IntToText", {
                "Value": code, "bAlwaysSign": sign, "bUseGrouping": "false",
                "MinimumIntegralDigits": digits, "MaximumIntegralDigits": "324"})
        else:
            places = places if places is not None else "6"
            text = self.engine_pure(f"{TL}.Conv_DoubleToText", {
                "Value": self.fit(code, t, FLOAT), "RoundingMode": quote("HalfToEven"), "bAlwaysSign": sign,
                "bUseGrouping": "false", "MinimumIntegralDigits": digits, "MaximumIntegralDigits": "324",
                "MinimumFractionalDigits": places, "MaximumFractionalDigits": places})
        return f"(`{TL}.Conv_TextToString` {text})"

    def ifexp(self, node: ast.IfExp, want: T | None) -> tuple[str, T]:
        test = self.cond(node.test)
        (a, at), pre_a, unsafe_a = self.capture(lambda: self.expr(node.body, want))
        (b, bt), pre_b, unsafe_b = self.capture(lambda: self.expr(node.orelse, want))
        t = at if at.k not in ("any", "void") else bt
        if at.k != bt.k and {at.k, bt.k} == {"int", "float"}:
            t = FLOAT
        # A Select node of literals gives strings: an enum is chosen by a branch into a typed local, and so is a
        # container (a Select node does not take one).
        # A Select evaluates both options: one that calls string, container search or engine functions is chosen
        # by a branch instead, which runs only the option Python's conditional runs.
        simple = not any(i for _, i in pre_a + pre_b) and not unsafe_a and not unsafe_b and t.k not in (
            "enum", "array", "map", "set") and not costly(a) and not costly(b)
        if simple:
            # Both options run: compiled again outside a capture, they share the Break nodes of the statement.
            a, at = self.expr(node.body, want)
            b, bt = self.expr(node.orelse, want)
            return f"(select `bool` {test} :`false` {self.fit(b, bt, t)} :`true` {self.fit(a, at, t)})", t
        if t.k == "any" and want is not None:
            t = want
        hold = self.temp(t, "pick")
        lines = [f"(if {test}", *self.indent([c for c, _ in pre_a] + [self.wr(hold, self.fit(a, at, t))]),
                 "  (else", *self.indent(self.indent([c for c, _ in pre_b] + [self.wr(hold, self.fit(b, bt, t))]))]
        lines[-1] += "))"
        self.emit("\n".join(lines))
        return self.rd(hold), t

    def boolop(self, node: ast.BoolOp, as_bool: bool) -> tuple[str, T]:
        is_and = isinstance(node.op, ast.And)
        first, ft = self.expr(node.values[0])
        logical = as_bool or ft.k == "bool"
        acc = self.truthy(first, ft) if logical else first
        t = BOOL if logical else ft
        joined = [acc]
        hold: str | None = None
        for value in node.values[1:]:
            (code, vt), pre, unsafe = self.capture(lambda value=value: self.expr(value, None if logical else t))
            code = self.truthy(code, vt) if logical else self.fit(code, vt, t)
            if logical and hold is None and not unsafe and not any(i for _, i in pre) and not costly(code):
                self.pre += pre
                joined.append(code)
                continue
            # The operand must not run unless the ones before it allow it: an explicit branch.
            if hold is None:
                hold = self.temp(t, "and" if is_and else "or")
                head = joined[0] if len(joined) == 1 else f"({'and' if is_and else 'or'} {' '.join(joined)})"
                self.emit(self.wr(hold, head))
            current = self.rd(hold)
            test = self.truthy(current, t) if is_and else negate(self.truthy(current, t))
            lines = [f"(if {test}", *self.indent([c for c, _ in pre] + [self.wr(hold, code)])]
            lines[-1] += ")"
            self.emit("\n".join(lines))
        if hold is not None:
            return self.rd(hold), t
        if len(joined) == 1:
            return joined[0], t
        return f"({'and' if is_and else 'or'} {' '.join(joined)})", t

    def compare(self, node: ast.Compare) -> str:
        parts = []
        left = node.left
        for i, (op, right) in enumerate(zip(node.ops, node.comparators, strict=True)):
            if i + 1 < len(node.ops):
                # `a < b < c` reads b twice: it is computed once.
                right = self.once(right)
            parts.append(self.compare_pair(left, op, right))
            left = right
        return parts[0] if len(parts) == 1 else f"(and {' '.join(parts)})"

    def once(self, node: ast.expr) -> ast.expr:
        """An operand that a statement reads more than once, computed once: a name for its value."""
        if isinstance(node, (ast.Constant, ast.Name)):
            return node
        code, t = self.expr(node)
        name = self.uid("once")
        self.wires[name] = (code if plain(code) else self.bound_once(code), t)
        return ast.copy_location(ast.Name(name, ast.Load()), node)

    def compare_pair(self, left: ast.expr, op: ast.cmpop, right: ast.expr) -> str:
        none = isinstance(right, ast.Constant) and right.value is None
        if isinstance(op, (ast.Is, ast.IsNot)) and not none:
            # Identity of two objects: their references are equal.
            op = ast.Eq() if isinstance(op, ast.Is) else ast.NotEq()
        if none and isinstance(op, (ast.Is, ast.IsNot, ast.Eq, ast.NotEq)):
            code, _ = self.expr(left)
            valid = f"(`{SYS}.IsValid` {code})"
            return valid if isinstance(op, (ast.IsNot, ast.NotEq)) else negate(valid)
        if isinstance(op, (ast.In, ast.NotIn)):
            inside = self.contains(left, right)
            return inside if isinstance(op, ast.In) else negate(inside)
        lc, lt = self.expr(left)
        rc, rt = self.expr(right, lt if lt.k in ("float", "enum", "name") else None)
        if {lt.k, rt.k} == {"int", "float"}:
            lc, rc = self.fit(lc, lt, FLOAT), self.fit(rc, rt, FLOAT)
        if isinstance(op, (ast.Eq, ast.NotEq)):
            if "str" in (lt.k, rt.k):
                ref = "EqualEqual_StrStr" if isinstance(op, ast.Eq) else "NotEqual_StrStr"
                return f"(`{SL}.{ref}` {self.fit(lc, lt, STR)} {self.fit(rc, rt, STR)})"
            return f"({'==' if isinstance(op, ast.Eq) else '!='} {lc} {rc})"
        symbol = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}[type(op)]
        return f"({symbol} {lc} {rc})"

    def contains(self, left: ast.expr, right: ast.expr) -> str:
        if isinstance(right, (ast.Tuple, ast.List, ast.Set)):
            if len(right.elts) > 1:
                left = self.once(left)
            tests = [self.compare_pair(left, ast.Eq(), item) for item in right.elts]
            return tests[0] if len(tests) == 1 else f"(or {' '.join(tests)})"
        if (isinstance(right, ast.Call) and isinstance(right.func, ast.Name) and right.func.id == "range"
                and 1 <= len(right.args) <= 2):
            # `x in range(a, b)`: a <= x < b.
            code, _ = self.expr(left, INT)
            if not plain(code):
                code = self.bound_once(code)
            bounds = [self.expr(a, INT)[0] for a in right.args]
            low, high = ("0", bounds[0]) if len(bounds) == 1 else bounds
            return f"(and (<= {low} {code}) (< {code} {high}))"
        rc, rt = self.expr(right)
        lc, lt = self.expr(left, rt.a[0] if rt.a else None)
        if rt.k == "array":
            return f"(`{AL}.Array_Contains` {rc} {self.fit(lc, lt, rt.a[0])})"
        if rt.k == "map":
            return f"(`{MAPL}.Map_Contains` {rc} {self.fit(lc, lt, rt.a[0])})"
        if rt.k == "set":
            return f"(`{SETL}.Set_Contains` {rc} {self.fit(lc, lt, rt.a[0])})"
        if rt.k == "str":
            return f"(`{SL}.Contains` {rc} {lc} false false)"
        raise self.fail(f"`in` needs a container, not {rt}", right)

    def unary(self, node: ast.UnaryOp, want: T | None) -> tuple[str, T]:
        if isinstance(node.op, ast.Not):
            return negate(self.cond(node.operand)), BOOL
        code, t = self.expr(node.operand, want)
        if isinstance(node.op, ast.USub):
            return f"(- {code})", t
        if isinstance(node.op, ast.Invert):
            return f"(`{ML}.Not_Int` {code})", INT
        return code, t

    def binop(self, node: ast.BinOp, want: T | None) -> tuple[str, T]:
        op = type(node.op)
        arithmetic = op in (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)
        hint = want if want is not None and want.k == "float" and arithmetic else None
        if op in (ast.BitAnd, ast.BitOr, ast.BitXor, ast.LShift, ast.RShift):
            hint = INT
        lc, lt = self.expr(node.left, hint)
        rc, rt = self.expr(node.right, hint if op is not ast.Pow else FLOAT)
        if op is ast.Add and "str" in (lt.k, rt.k):
            return f"(`{SL}.Concat_StrStr` {self.to_str(lc, lt)} {self.to_str(rc, rt)})", STR
        if arithmetic and {lt.k, rt.k} == {"int", "float"}:
            # An operator takes its type from what is wired to it: an integer next to a real is converted.
            lc, lt = self.fit(lc, lt, FLOAT), FLOAT
            rc, rt = self.fit(rc, rt, FLOAT), FLOAT
        kinds = {lt.k, rt.k}
        structs = [t for t in (lt, rt) if t.k == "struct"]
        result = structs[0] if structs else FLOAT if "float" in kinds else ANY if "any" in kinds else INT
        if op in (ast.Add, ast.Sub, ast.Mult):
            if result == INT and is_literal(lc) and is_literal(rc) and "." not in lc + rc:
                # Literal arithmetic (`key[5:6]`'s length) is one literal, not a node.
                value = {ast.Add: int(lc) + int(rc), ast.Sub: int(lc) - int(rc), ast.Mult: int(lc) * int(rc)}[op]
                return str(value), INT
            return f"({ {ast.Add: '+', ast.Sub: '-', ast.Mult: '*'}[op]} {lc} {rc})", result
        if op is ast.Div:
            if not (is_literal(rc) and float(rc) != 0):
                self.unsafe = True
            if structs:
                return f"(/ {lc} {rc})", result
            return f"(/ {self.fit(lc, lt, FLOAT)} {self.fit(rc, rt, FLOAT)})", FLOAT
        if op is ast.FloorDiv:
            self.unsafe = True
            if result == INT:
                return f"(/ {lc} {rc})", INT
            return f"(`{ML}.FFloor` (/ {lc} {rc}))", INT
        if op is ast.Mod:
            self.unsafe = True
            if result == INT:
                if is_literal(lc) and is_literal(rc):
                    return f"(mod {lc} {rc})", INT
                return f"(mod (+ (mod {lc} {rc}) {rc}) {rc})", INT
            # Python's sign rule (the result takes the divisor's sign), which fmod does not follow. Each operand
            # is written twice: one that is more than a variable or literal is bound once, so it runs once.
            lc, rc = self.fit(lc, lt, FLOAT), self.fit(rc, rt, FLOAT)
            if not plain(lc):
                lc = self.bound_once(lc)
            if not plain(rc):
                rc = self.bound_once(rc)
            return f"(- {lc} (* (`{ML}.FFloor` (/ {lc} {rc})) {rc}))", FLOAT
        if op is ast.Pow:
            return f"(`{ML}.MultiplyMultiply_FloatFloat` {self.fit(lc, lt, FLOAT)} {self.fit(rc, rt, FLOAT)})", FLOAT
        if op in (ast.BitAnd, ast.BitOr, ast.BitXor):
            if lt.k == "bool":
                return f"({'and' if op is ast.BitAnd else 'or'} {lc} {rc})", BOOL
            ref = {ast.BitAnd: "And_IntInt", ast.BitOr: "Or_IntInt", ast.BitXor: "Xor_IntInt"}[op]
            return f"(`{ML}.{ref}` {lc} {rc})", INT
        if op in (ast.LShift, ast.RShift):
            amount = self.p.const(self.mod, node.right)
            return (f"(* {lc} {2**amount})" if op is ast.LShift else f"(/ {lc} {2**amount})"), INT
        raise self.fail(f"unsupported operator {op.__name__}", node)

    # -- members -----------------------------------------------------------------------------------------------

    def attribute(self, node: ast.Attribute, want: T | None) -> tuple[str, T]:
        name = node.attr
        base_node = node.value
        if isinstance(base_node, ast.Name):
            if base_node.id == "math" and base_node.id not in self.locals:
                return self.literal(getattr(math, name), FLOAT, want)
            if self.p.reg.is_enum(base_node.id) and base_node.id not in self.locals:
                return quote(name.rstrip("_")), T("enum", base_node.id)
            module = self.module_named(base_node.id)
            if module is not None:
                if name in module.consts:
                    t, value = module.consts[name]
                    return self.literal(value, t, want)
                if name in module.globals:
                    return self.get_global(module, name), module.globals[name][0]
                raise self.fail(f"module {module.name} has no {name}", node)
            if base_node.id == "self" and self.cls is not None:
                found = self.p.field_of(self.cls.name, name)
                return f"(`self.{name}`)", (found[1].type if found else ANY)
        if isinstance(base_node, ast.Call):
            named = self.named_outputs(base_node)
            if named is not None and name in named:
                return named[name]
        base, bt = self.expr(base_node)
        if bt.k == "object":
            self.unsafe = True
            found = self.p.field_of(bt.n, name)
            if found is not None:
                return f"(`{ROOT}/{found[0].name}.{name}` {base})", found[1].type
            return f"(`{self.path(bt)}.{name}` {base})", ANY
        if bt.k == "struct":
            return self.struct_field(base, bt, name, node)
        raise self.fail(f"cannot read .{name} of {bt} ({ast.unparse(base_node)})", node)

    def struct_field(self, base: str, bt: T, name: str, node: ast.AST) -> tuple[str, T]:
        struct = self.p.struct(bt.n)
        if struct is not None:
            index = struct.index(name)
            if index < 0:
                raise self.fail(f"{bt.n} has no field {name}", node)
            names = self.breaks.get((bt.n, base))
            if names is None:
                names = self.breaks[(bt.n, base)] = [self.uid("b") for _ in struct.fields]
                self.emit(f"(bind ({' '.join(names)}) (break `{self.path(bt)}` {base}))", False)
            return names[index], struct.fields[index].type
        if bt.n == "Transform" and name in ("location", "rotation", "scale"):
            return f"(.{name} {base})", T("struct", "Rotator" if name == "rotation" else "Vector")
        # An engine struct is broken once for all the members a block reads, as a source struct is.
        breakers = {"Vector": f"{ML}.BreakVector", "Rotator": f"{ML}.BreakRotator",
                    "Vector2D": f"{ML}.BreakVector2D", "LinearColor": f"{ML}.BreakColor",
                    "HitResult": "GameplayStatics.BreakHitResult"}
        if bt.n in breakers:
            schema = self.api.get(breakers[bt.n])
            names = self.breaks.get((bt.n, base))
            if names is None:
                names = self.breaks[(bt.n, base)] = [self.uid("b") for _ in schema.outputs]
                self.emit(f"(bind ({' '.join(names)}) (`{breakers[bt.n]}` {base}))", False)
            for bound, pin in zip(names, schema.outputs, strict=True):
                if pin.name.lower() == name.lower():
                    return bound, pin.type
        raise self.fail(f"no field {name} on the engine struct {bt.n}", node)

    def subscript(self, node: ast.Subscript) -> tuple[str, T]:
        index = node.slice
        if isinstance(node.value, ast.Call) and isinstance(index, ast.Constant) and isinstance(index.value, int):
            # One value of a call that gives several (Python's tuple, indexed).
            outs, _, _ = self.capture(lambda: self.outputs(node.value))
            if outs is not None and len(outs) > 1:
                return self.outputs(node.value)[index.value]
        base, bt = self.expr(node.value)
        if bt.k == "array":
            if isinstance(index, ast.Slice):
                return self.array_slice(base, bt, index, node)
            self.unsafe = True
            if isinstance(index, ast.UnaryOp) and isinstance(index.op, ast.USub):
                back, _ = self.expr(index.operand, INT)
                return self.array_item(base, f"(- (`{AL}.Array_Length` {base}) {back})"), bt.a[0]
            code, _ = self.expr(index, INT)
            return self.array_item(base, code), bt.a[0]
        if bt.k == "map":
            key, kt = self.expr(index, bt.a[0])
            value, found = self.uid("v"), self.uid("f")
            self.emit(f"(bind ({value} {found}) (`{MAPL}.Map_Find` {base} {self.fit(key, kt, bt.a[0])}))", False)
            return value, bt.a[1]
        if bt.k == "str":
            if isinstance(index, ast.Slice):
                if index.step is not None:
                    raise self.fail("string steps are not supported", node)
                low, high = index.lower, index.upper
                if low is None and high is not None:
                    if self.negative(high):
                        return f"(`{SL}.LeftChop` {base} {self.expr(high.operand, INT)[0]})", STR
                    return f"(`{SL}.Left` {base} {self.expr(high, INT)[0]})", STR
                if low is not None and high is None:
                    if self.negative(low):
                        return f"(`{SL}.Right` {base} {self.expr(low.operand, INT)[0]})", STR
                    return f"(`{SL}.RightChop` {base} {self.expr(low, INT)[0]})", STR
                if low is not None and high is not None:
                    start, end = self.expr(low, INT)[0], self.expr(high, INT)[0]
                    if is_literal(start) and is_literal(end) and int(start) >= 0 and int(end) >= 0:
                        return f"(`{SL}.GetSubstring` {base} {start} (- {end} {start}))", STR
                    size = f"(`{SL}.Len` {base})"
                    start, end = self.bound(low, size), self.bound(high, size)
                    return f"(`{SL}.GetSubstring` {base} {start} (`{ML}.Max` (- {end} {start}) 0))", STR
                return base, STR
            if isinstance(index, ast.UnaryOp) and isinstance(index.op, ast.USub):
                return f"(`{SL}.Right` {base} {self.expr(index.operand, INT)[0]})", STR
            return f"(`{SL}.GetSubstring` {base} {self.expr(index, INT)[0]} 1)", STR
        raise self.fail(f"cannot index {bt}", node)

    def bound_once(self, code: str) -> str:
        """A pure expression read twice in one statement, as one node: the graph shares its output, and the
        statement runs it once."""
        wire = self.uid("v")
        self.emit(f"(bind {wire} {code})", False)
        return wire

    @staticmethod
    def array_item(base: str, index: str) -> str:
        """An element of an array by the palette's Get (a ref): read in place, never copied for the read."""
        return f"(|GetArrayItem {base} {index})"

    @staticmethod
    def negative(node: ast.expr) -> bool:
        """Whether a slice bound is written `-n` (counted from the end)."""
        return isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub)

    def bound(self, node: ast.expr, size: str) -> str:
        """A slice bound as Python reads it: a negative one counts from the end, then it is kept in [0, size]."""
        code, _ = self.expr(node, INT)
        if is_literal(code):
            value = int(code)
            return f"(`{ML}.Min` {value} {size})" if value >= 0 else f"(`{ML}.Max` (+ {size} {value}) 0)"
        picked = f"(select `bool` (< {code} 0) :`false` {code} :`true` (+ {code} {size}))"
        return f"(`{ML}.Clamp` {picked} 0 {size})"

    def array_slice(self, base: str, bt: T, index: ast.Slice, node: ast.AST) -> tuple[str, T]:
        """`items[a:b]`: a new list, filled by a loop before the statement (a Blueprint array has no slice)."""
        if index.step is not None:
            raise self.fail("list slices with a step are not supported", node)
        source = self.temp(bt, "sliced")
        self.emit(self.wr(source, base))
        size = f"(`{AL}.Array_Length` {self.rd(source)})"
        low = self.bound(index.lower, size) if index.lower is not None else "0"
        high = self.bound(index.upper, size) if index.upper is not None else size
        result = self.temp(bt, "slice")
        counter = self.uid("i")
        self.clear(result, bt)
        self.emit(f"(for {counter} (range {low} {high})\n"
                  f"  (`{AL}.Array_Add` {self.rd(result)} {self.array_item(self.rd(source), counter)}))")
        return self.rd(result), bt

    # -- calls -------------------------------------------------------------------------------------------------

    def named_outputs(self, node: ast.Call) -> dict[str, tuple[str, T]] | None:
        """The outputs of an engine call by pin name, when `node` is one with several."""
        ref = self.engine_ref(node.func)
        if ref is None:
            return None
        schema = self.api.get(ref)
        if len(schema.outputs) < 2:
            return None
        args = [*node.args, *(k.value for k in node.keywords)]
        if schema.pure and all(isinstance(a, (ast.Name, ast.Constant)) for a in args):
            # A pure node that breaks a value (`BreakHitResult(hit).Location`) is bound once for the block, as a
            # struct's Break is; it reads its input's current value wherever it is read.
            codes = [self.capture(lambda a=a: self.expr(a))[0][0] for a in node.args]
            codes += [f"{k.arg}={self.capture(lambda k=k: self.expr(k.value))[0][0]}" for k in node.keywords]
            key = " ".join([ref, *codes])
            outs = self.calls.get(key)
            if outs is None:
                outs = self.calls[key] = self.engine_call(schema, node)
        else:
            outs = self.engine_call(schema, node)
        return {pin.name: out for pin, out in zip(schema.outputs, outs, strict=True)}

    def engine_ref(self, func: ast.expr) -> str | None:
        """`Owner.Function` when `func` names an engine function that way."""
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            owner = func.value.id
            if owner[:1].isupper() and not self.known(owner):
                return f"{owner}.{func.attr}"
        return None

    def known(self, name: str) -> bool:
        return (
            name in self.locals or name in self.params or name in self.wires or self.p.cls(name) is not None
            or self.p.struct(name) is not None or name in self.p.modules or name in self.mod.imports
            or name in self.mod.consts or name in self.mod.globals
        )

    def outputs(self, node: ast.Call, want: T | None = None) -> list[tuple[str, T]] | None:
        """Compile a call; the (code, type) of each value it gives ([] for none)."""
        func = node.func
        ref = self.engine_ref(func)
        if ref is not None:
            return self.engine_call(self.api.get(ref), node, want)
        if isinstance(func, ast.Name):
            return self.call_name(func.id, node, want)
        if isinstance(func, ast.Attribute):
            return self.call_attribute(func, node, want)
        raise self.fail(f"cannot call {ast.unparse(func)}", node)

    def engine_call(self, schema: Schema, node: ast.Call, want: T | None = None) -> list[tuple[str, T]]:
        if any(pin.name == "self" for pin in schema.inputs):
            # A function of an engine object: called on None or on a destroyed object, it fails (Accessed None),
            # so an `and`/`or` operand or a conditional option that calls one goes behind a Branch.
            self.unsafe = True
        positional = list(node.args)
        keywords = {k.arg: k.value for k in node.keywords if k.arg}
        parts = [f"`{schema.ref}`"]
        first_type: T | None = None
        for pin in schema.inputs:
            if pin.name in keywords:
                value = keywords.pop(pin.name)
            elif pin.name == "WorldContextObject" or pin.name == "__WorldContext":
                continue
            elif positional:
                value = positional.pop(0)
            else:
                continue
            wanted = None if pin.type.k == "any" else pin.type
            if pin.type.k == "any" and first_type is not None and first_type.k == "array":
                wanted = first_type.a[0]
            code, t = self.expr(value, wanted)
            if first_type is None:
                first_type = t
            code = self.fit(code, t, wanted)
            parts.append(f":`{pin.name}` {code}")
        if positional or keywords:
            raise self.fail(f"{schema.ref}: unexpected arguments {list(keywords) or len(positional)}", node)
        code = f"({' '.join(parts)})"
        types = []
        for pin in schema.outputs:
            t = pin.type
            if t.k == "any" and want is not None:
                t = want
            elif t.k == "any" and first_type is not None and first_type.k == "array":
                t = first_type.a[0]
            elif t.k == "array" and t.a[0].k == "any" and first_type is not None and first_type.k == "array":
                t = first_type
            types.append(t)
        if not schema.outputs:
            if schema.pure:
                raise self.fail(f"{schema.ref} is pure and gives nothing", node)
            self.emit(code)
            return []
        if schema.pure and len(schema.outputs) == 1:
            return [(code, types[0])]
        names = [self.uid("o") for _ in schema.outputs]
        bound = names[0] if len(names) == 1 else f"({' '.join(names)})"
        self.emit(f"(bind {bound} {code})", not schema.pure)
        return list(zip(names, types, strict=True))

    def own_call(self, fn: Func, target: str | None, node: ast.Call) -> list[tuple[str, T]]:
        same = fn.asset == self.fn.asset
        if fn.cls is None:
            head = f"self.{fn.name}" if same else f"{fn.asset}.{fn.name}"
        elif target in (None, "self"):
            head = f"self.{fn.name}"
            target = None
        else:
            head = f"{fn.asset}.{fn.name}"
        parts = [f"`{head}`"]
        if target is not None:
            parts.append(f":`self` {target}")
        positional = list(node.args)
        keywords = {k.arg: k.value for k in node.keywords if k.arg}
        for param in fn.params:
            if positional:
                value: ast.expr | None = positional.pop(0)
            elif param.name in keywords:
                value = keywords.pop(param.name)
            else:
                value = param.default  # type: ignore[assignment]
                if value is None:
                    raise self.fail(f"{fn.name}: missing argument {param.name}", node)
            code, t = self.expr(value, param.type)
            parts.append(f":`{param.name}` {self.fit(code, t, param.type)}")
        if positional or keywords:
            raise self.fail(f"{fn.name}: unexpected arguments", node)
        code = f"({' '.join(parts)})"
        if not fn.returns:
            self.emit(code)
            return []
        names = [self.uid("r") for _ in fn.returns]
        bound = names[0] if len(names) == 1 else f"({' '.join(names)})"
        self.emit(f"(bind {bound} {code})")
        return list(zip(names, fn.returns, strict=True))

    def simple(self, ref: str, node: ast.Call, t: T, wants: list[T | None] | None = None) -> list[tuple[str, T]]:
        codes = []
        for i, arg in enumerate(node.args):
            want = wants[i] if wants and i < len(wants) else None
            code, have = self.expr(arg, want)
            codes.append(self.fit(code, have, want))
        return [(f"(`{ref}` {' '.join(codes)})", t)]

    def call_name(self, name: str, node: ast.Call, want: T | None) -> list[tuple[str, T]] | None:
        args = node.args
        if name not in self.locals and name not in self.params:
            found = self.lookup(name)
            if found is not None and found[1] in found[0].funcs:
                return self.own_call(found[0].funcs[found[1]], None, node)
        if name == "len":
            code, t = self.expr(args[0])
            ref = {"array": f"{AL}.Array_Length", "map": f"{MAPL}.Map_Length", "set": f"{SETL}.Set_Length",
                   "str": f"{SL}.Len"}.get(t.k)
            if ref is None:
                raise self.fail(f"len() of {t}", node)
            return [(f"(`{ref}` {code})", INT)]
        if name == "abs":
            code, t = self.expr(args[0])
            return [(f"(`{ML}.{'Abs_Int' if t.k == 'int' else 'Abs'}` {code})", t)]
        if name in ("min", "max"):
            if len(args) < 2:
                raise self.fail(f"{name}() needs two or more values (write a loop for a list)", node)
            compiled = [self.expr(a) for a in args]
            floats = any(t.k != "int" for _, t in compiled)
            ref = f"{ML}.{'F' if floats else ''}{name.capitalize()}"
            out = self.fit(compiled[0][0], compiled[0][1], FLOAT if floats else None)
            for code, t in compiled[1:]:
                out = f"(`{ref}` {out} {self.fit(code, t, FLOAT if floats else None)})"
            return [(out, FLOAT if floats else INT)]
        if name == "int":
            code, t = self.expr(args[0])
            if t.k == "int":
                return [(code, INT)]
            if t.k == "str":
                return [(f"(`{SL}.Conv_StringToInt` {code})", INT)]
            if t.k == "bool":
                return [(f"(`{ML}.Conv_BoolToInt` {code})", INT)]
            if t.k in ("byte", "enum"):
                return [(f"(`{ML}.Conv_ByteToInt` {code})", INT)]
            return [(f"(`{ML}.FTrunc` {code})", INT)]
        if name == "float":
            code, t = self.expr(args[0], FLOAT)
            if t.k == "str":
                return [(f"(`{SL}.Conv_StringToDouble` {code})", FLOAT)]
            if t.k == "bool":
                return [(f"(`{ML}.Conv_BoolToDouble` {code})", FLOAT)]
            return [(self.fit(code, t, FLOAT), FLOAT)]
        if name == "str":
            code, t = self.expr(args[0])
            return [(self.to_str(code, t), STR)]
        if name == "bool":
            code, t = self.expr(args[0])
            return [(self.truthy(code, t), BOOL)]
        if name == "round":
            return self.simple(f"{ML}.Round", node, INT, [FLOAT])
        if name == "reversed":
            code, t = self.expr(args[0])
            if t.k == "str":
                return [(f"(`{SL}.Reverse` {code})", STR)]
            if t.k != "array":
                raise self.fail(f"reversed() of {t}", node)
            hold = self.temp(t, "reversed")
            self.emit(self.wr(hold, code))
            self.emit(f"(`{AL}.Array_Reverse` {self.rd(hold)})")
            return [(self.rd(hold), t)]
        if name == "Name":
            code, t = self.expr(args[0], NAME)
            return [(self.fit(code, t, NAME), NAME)]
        if name == "valid":
            code, _ = self.expr(args[0])
            return [(f"(`{SYS}.IsValid` {code})", BOOL)]
        if name in ("cast", "isinstance"):
            kind_node, value_node = (args[0], args[1]) if name == "cast" else (args[1], args[0])
            kind = self.p.reg.parse(kind_node)
            code, _ = self.expr(value_node)
            value, ok = self.uid("cast"), self.uid("ok")
            self.emit(f"(bind ({value} {ok}) (cast `{self.path(kind)}` {code} :!pure true))", False)
            return [(value, kind)] if name == "cast" else [(ok, BOOL)]
        if name == "as_":
            code, _ = self.expr(args[1])
            return [(code, self.p.reg.parse(args[0]))]
        if name == "print":
            code, t = self.expr(args[0])
            self.emit(f"(`{SYS}.PrintString` :`InString` {self.to_str(code, t)})")
            return []
        if name == "spawn":
            return [self.spawn(node)]
        if name == "make":
            # make(EngineStruct, Member=value, ...): a struct of the engine, by its member names.
            kind = self.p.reg.parse(args[0])
            parts = [f"make `{kind.n}`"]
            for keyword in node.keywords:
                parts.append(f":`{keyword.arg}` {self.expr(keyword.value)[0]}")
            return [(f"({' '.join(parts)})", kind)]
        if name in ("any", "all", "sum"):
            return self.reduce(name, node)
        if name in ("list", "set", "dict") and not args:
            if want is None:
                raise self.fail(f"{name}() needs a declared type", node)
            return [(self.empty(want), want)]
        if name == "set" and args:
            code, t = self.expr(args[0], want if want is not None and want.k == "set" else None)
            if t.k == "set":
                return [(code, t)]
            if t.k != "array":
                raise self.fail(f"set() of {t}", node)
            hold = self.temp(T("set", a=t.a), "set")
            self.clear(hold, self.locals[hold])
            self.emit(f"(`{SETL}.Set_AddItems` {self.rd(hold)} {code})")
            return [(self.rd(hold), self.locals[hold])]
        if name == "list" and args:
            code, t = self.expr(args[0])
            if t.k == "set":
                return [(self.lift(f"(`{SETL}.Set_ToArray` {code})", t), T("array", a=t.a))]
            if t.k == "map":
                return [(self.lift(f"(`{MAPL}.Map_Keys` {code})", t), T("array", a=(t.a[0],)))]
            return [(code, t)]
        if self.p.struct(name) is not None:
            keywords = {k.arg: k.value for k in node.keywords if k.arg}
            return [self.make_struct(T("struct", name), list(args), keywords, node)]
        cls = self.p.cls(name)
        if cls is not None:
            t = T("object", name)
            # Its outer: the object whose method makes it, a library function's first object parameter, else
            # the game instance, which outlives every table filled at start.
            params = [p for p in self.fn.params if p.type.k == "object"]
            outer = "self" if self.cls is not None else (params[0].name if params else self.globals_object())
            keywords = {k.arg: k.value for k in node.keywords if k.arg}
            if "outer" in keywords:
                outer = self.expr(keywords.pop("outer"))[0]
            made = self.uid("new")
            self.emit(f"(bind {made} (`|GenericCreateObject` :`Class` {quote(f'{ROOT}/{name}.{name}_C')} "
                      f":`self` {outer}))")
            # Its fields given in order, or by name, as a struct's are: set on the new object.
            fields = list(cls.fields.values())
            if len(args) > len(fields) or any(k not in cls.fields for k in keywords):
                raise self.fail(f"{name} has fields {list(cls.fields)}", node)
            given = [(field, value) for field, value in zip(fields, args, strict=False)]
            given += [(cls.fields[k], value) for k, value in keywords.items()]
            for field, value_node in given:
                code, have = self.expr(value_node, field.type)
                self.emit(f"(set `{ROOT}/{name}.{field.name}` {self.fit(code, have, field.type)} {made})")
            return [(made, t)]
        raise self.fail(f"unknown function {name}", node)

    def spawn(self, node: ast.Call) -> tuple[str, T]:
        """spawn(Class, location, rotation): always spawns, as Doom places things even where they overlap.

        A function library has no world to spawn in: there the game instance does it.
        """
        args = node.args
        first = args[0]
        literal = isinstance(first, ast.Name) and self.p.cls(first.id) is not None and not (
            first.id in self.locals or first.id in self.params
        )
        if literal:
            assert isinstance(first, ast.Name)
            kind = T("object", first.id)
            cls_code = quote(f"{ROOT}/{first.id}.{first.id}_C")
        else:
            cls_code, ct = self.expr(first)
            kind = T("object", ct.n if ct.k == "class" and ct.n else "Actor")
        location = self.expr(args[1])[0] if len(args) > 1 else f"(`{ML}.MakeVector` 0.0 0.0 0.0)"
        rotation = self.expr(args[2])[0] if len(args) > 2 else f"(`{ML}.MakeRotator` 0.0 0.0 0.0)"
        made = self.uid("spawned")
        direct = self.cls is not None and self.p.engine_parent(self.cls.name) not in ("Object", "PrimaryDataAsset")
        if direct:
            self.emit(
                f"(bind {made} (`|SpawnActorFromClass` :`Class` {cls_code} :`SpawnTransform` "
                f"(`{ML}.MakeTransform` :`Location` {location} :`Rotation` {rotation}) "
                f":`CollisionHandlingOverride` {quote('AlwaysSpawn')}))"
            )
            if literal:
                return made, kind
        else:
            self.emit(
                f"(bind {made} (`{ROOT}/DoomGlobals.spawn_actor` :`self` {self.globals_object()} "
                f":`kind` {cls_code} :`location` {location} :`rotation` {rotation}))"
            )
        if kind.n == "Actor":
            return made, kind
        typed, ok = self.uid("cast"), self.uid("ok")
        self.emit(f"(bind ({typed} {ok}) (cast `{self.path(kind)}` {made} :!pure true))", False)
        return typed, kind

    def make_struct(self, t: T, args: list[ast.expr], keywords: dict[str, ast.expr], node: ast.AST) -> tuple[str, T]:
        struct = self.p.struct(t.n)
        if struct is None:
            raise self.fail(f"{t.n} is not a struct of the sources", node)
        if len(args) > len(struct.fields):
            raise self.fail(f"{t.n} has {len(struct.fields)} fields", node)
        given: dict[str, ast.expr] = {f.name: a for f, a in zip(struct.fields, args, strict=False)}
        given.update(keywords)
        parts = [f"make `{self.path(t)}`"]
        for f in struct.fields:
            if f.name in given:
                code, have = self.expr(given[f.name], f.type)
                parts.append(f":`{f.name}` {self.fit(code, have, f.type)}")
        return f"({' '.join(parts)})", t

    def reduce(self, name: str, node: ast.Call) -> list[tuple[str, T]]:
        """any/all/sum over a generator: a loop that runs before the statement."""
        gen = node.args[0]
        if not isinstance(gen, (ast.GeneratorExp, ast.ListComp)) or len(gen.generators) != 1:
            raise self.fail(f"{name}() needs one generator expression", node)
        comp = gen.generators[0]
        if name == "sum":
            (_, et), _, _ = self.capture(lambda: self.for_probe(comp, gen.elt))
            element = gen.elt
            if et.k == "bool":
                # A sum of truth values counts the true ones.
                et = INT
                element = ast.copy_location(ast.Call(ast.Name("int", ast.Load()), [gen.elt], []), gen.elt)
            hold = self.temp(et if et.k in ("int", "float") else FLOAT, "sum")
            if self.loop_depth:
                self.emit(self.wr(hold, "0.0" if self.locals[hold].k == "float" else "0"))
            body: list[ast.stmt] = [ast.AugAssign(ast.Name(hold, ast.Store()), ast.Add(), element)]
        else:
            hold = self.temp(BOOL, name)
            if name == "all" or self.loop_depth:
                self.emit(self.wr(hold, "false" if name == "any" else "true"))
            test = gen.elt if name == "any" else ast.UnaryOp(ast.Not(), gen.elt)
            body = [ast.If(test, [ast.Assign([ast.Name(hold, ast.Store())], ast.Constant(name == "any")),
                                  ast.Break()], [])]
        for test in reversed(comp.ifs):
            body = [ast.If(test, body, [])]
        loop = ast.For(comp.target, comp.iter, body, [])
        for sub in ast.walk(loop):
            ast.copy_location(sub, node)
        ast.fix_missing_locations(loop)
        for line in self.for_(loop):
            self.emit(line)
        return [(self.rd(hold), self.locals[hold])]

    def for_probe(self, comp: ast.comprehension, elt: ast.expr) -> tuple[str, T]:
        """The type of a generator's element expression (compiled on a scratch copy of the state)."""
        saved_locals, saved_wires, saved_count = dict(self.locals), dict(self.wires), self.count
        try:
            code, t = self.expr(comp.iter)
            if isinstance(comp.target, ast.Name):
                item = t.a[0] if t.k in ("array", "set") else INT
                self.locals[comp.target.id] = item
            return self.expr(elt)
        finally:
            self.locals, self.wires, self.count = saved_locals, saved_wires, saved_count

    def call_attribute(self, func: ast.Attribute, node: ast.Call, want: T | None) -> list[tuple[str, T]] | None:
        name = func.attr
        base_node = func.value
        if isinstance(base_node, ast.Name):
            if base_node.id == "math" and base_node.id not in self.locals:
                if name not in MATH:
                    raise self.fail(f"math.{name} is not supported", node)
                return self.simple(MATH[name], node, INT if name in MATH_INT else FLOAT, [FLOAT, FLOAT])
            module = self.module_named(base_node.id)
            if module is not None:
                if name not in module.funcs:
                    raise self.fail(f"module {module.name} has no function {name}", node)
                return self.own_call(module.funcs[name], None, node)
        if isinstance(base_node, ast.Call) and isinstance(base_node.func, ast.Name) and base_node.func.id == "super":
            assert self.cls is not None
            if name == "post_init" and self.fn.name == CONSTRUCTION_SCRIPT:
                return []  # the engine runs the parent's construction script before this one
            fn = self.p.method_of(self.cls.parent, name)
            args = " ".join(self.expr(a)[0] for a in node.args)
            self.emit(f"(`parent.{name}`{' ' if args else ''}{args})")
            return [] if fn is None or not fn.returns else None
        base, bt = self.expr(base_node)
        if bt.k == "object":
            fn = self.p.method_of(bt.n, name)
            if fn is not None:
                self.unsafe = True
                return self.own_call(fn, base, node)
            if self.p.cls(bt.n) is None:
                schema = self.api.get(f"{bt.n}.{name}")
                call = ast.Call(func, [base_node, *node.args], node.keywords)
                return self.engine_call(schema, ast.copy_location(call, node), want)
            raise self.fail(
                f"{bt.n} has no method {name}; call an engine function as Owner.{name}(object, ...)", node
            )
        if bt.k in MUTATORS and name in MUTATORS[bt.k] and not self.container_ref(base_node):
            # A container held inside a struct or another container: changed in a copy, then stored back.
            hold = self.temp(bt, "edit")
            self.emit(self.wr(hold, base))
            outs = self.container_method(self.rd(hold), bt, name, node)
            for line in self.store(base_node, self.rd(hold), bt):
                self.emit(line)
            return outs
        if bt.k in MUTATORS:
            return self.container_method(base, bt, name, node)
        if bt.k == "str":
            return self.str_method(base, name, node)
        raise self.fail(f"cannot call .{name} on {bt}", node)

    def container_method(self, base: str, bt: T, name: str, node: ast.Call) -> list[tuple[str, T]]:
        if bt.k == "array":
            return self.array_method(base, bt, name, node)
        if bt.k == "map":
            return self.map_method(base, bt, name, node)
        return self.set_method(base, bt, name, node)

    def array_method(self, base: str, bt: T, name: str, node: ast.Call) -> list[tuple[str, T]]:
        item = bt.a[0]
        args = node.args
        if name == "append":
            code, t = self.expr(args[0], item)
            self.emit(f"(`{AL}.Array_Add` {base} {self.fit(code, t, item)})")
            return []
        if name == "extend":
            code, _ = self.expr(args[0], bt)
            self.emit(f"(`{AL}.Array_Append` {base} {code})")
            return []
        if name == "clear":
            self.emit(f"(`{AL}.Array_Clear` {base})")
            return []
        if name == "insert":
            index, _ = self.expr(args[0], INT)
            code, t = self.expr(args[1], item)
            self.emit(f"(`{AL}.Array_Insert` {base} {self.fit(code, t, item)} {index})")
            return []
        if name == "remove":
            code, t = self.expr(args[0], item)
            self.emit(f"(`{AL}.Array_RemoveItem` {base} {self.fit(code, t, item)})")
            return []
        if name == "pop":
            index = self.expr(args[0], INT)[0] if args else f"(- (`{AL}.Array_Length` {base}) 1)"
            hold = self.temp(item, "pop")
            self.emit(self.wr(hold, self.array_item(base, index)))
            self.emit(f"(`{AL}.Array_Remove` {base} {index})")
            return [(self.rd(hold), item)]
        if name == "index":
            code, t = self.expr(args[0], item)
            return [(f"(`{AL}.Array_Find` {base} {self.fit(code, t, item)})", INT)]
        if name == "copy":
            return [(base, bt)]
        raise self.fail(f"list.{name} is not supported", node)

    def map_method(self, base: str, bt: T, name: str, node: ast.Call) -> list[tuple[str, T]]:
        key_t, value_t = bt.a
        args = node.args
        if name == "get":
            key, kt = self.expr(args[0], key_t)
            value, found = self.uid("v"), self.uid("f")
            self.emit(f"(bind ({value} {found}) (`{MAPL}.Map_Find` {base} {self.fit(key, kt, key_t)}))", False)
            if len(args) == 1:
                return [(value, value_t)]
            default, dt = self.expr(args[1], value_t)
            return [(f"(select `bool` {found} :`false` {self.fit(default, dt, value_t)} :`true` {value})", value_t)]
        if name in ("pop", "remove"):
            key, kt = self.expr(args[0], key_t)
            self.emit(f"(`{MAPL}.Map_Remove` {base} {self.fit(key, kt, key_t)})")
            return []
        if name == "clear":
            self.emit(f"(`{MAPL}.Map_Clear` {base})")
            return []
        if name == "find":
            key, kt = self.expr(args[0], key_t)
            value, found = self.uid("v"), self.uid("f")
            self.emit(f"(bind ({value} {found}) (`{MAPL}.Map_Find` {base} {self.fit(key, kt, key_t)}))", False)
            return [(value, value_t), (found, BOOL)]
        if name == "update":
            if args:
                other, _ = self.expr(args[0], bt)
                keys = self.uid("keys")
                self.emit(f"(bind {keys} (`{MAPL}.Map_Keys` {other}))")
                element, index, value, found = self.uid("e"), self.uid("i"), self.uid("v"), self.uid("f")
                self.emit(f"(for ({element} {index}) {keys}\n  (bind ({value} {found}) (`{MAPL}.Map_Find` {other} "
                          f"{element}))\n  (`{MAPL}.Map_Add` {base} {element} {value}))")
            for keyword in node.keywords:
                # update(name=value): the keyword's name is the (string) key.
                if keyword.arg is None or key_t.k != "str":
                    raise self.fail("dict.update(name=value) needs a dict with string keys", node)
                value, vt = self.expr(keyword.value, value_t)
                self.emit(f"(`{MAPL}.Map_Add` {base} {quote(keyword.arg)} {self.fit(value, vt, value_t)})")
            return []
        if name == "keys":
            return [(self.lift(f"(`{MAPL}.Map_Keys` {base})", bt), T("array", a=(key_t,)))]
        if name == "values":
            return [(self.lift(f"(`{MAPL}.Map_Values` {base})", bt), T("array", a=(value_t,)))]
        raise self.fail(f"dict.{name} is not supported", node)

    def set_method(self, base: str, bt: T, name: str, node: ast.Call) -> list[tuple[str, T]]:
        item = bt.a[0]
        if name == "add":
            code, t = self.expr(node.args[0], item)
            self.emit(f"(`{SETL}.Set_Add` {base} {self.fit(code, t, item)})")
            return []
        if name in ("discard", "remove"):
            code, t = self.expr(node.args[0], item)
            self.emit(f"(`{SETL}.Set_Remove` {base} {self.fit(code, t, item)})")
            return []
        if name == "clear":
            self.emit(f"(`{SETL}.Set_Clear` {base})")
            return []
        if name == "update":
            for arg in node.args:
                code, t = self.expr(arg, T("array", a=(item,)))
                if t.k == "set":
                    code = self.lift(f"(`{SETL}.Set_ToArray` {code})", t)
                self.emit(f"(`{SETL}.Set_AddItems` {base} {code})")
            return []
        raise self.fail(f"set.{name} is not supported", node)

    def str_method(self, base: str, name: str, node: ast.Call) -> list[tuple[str, T]]:
        args = [self.expr(a)[0] for a in node.args]
        if name in ("startswith", "endswith"):
            ref = STRING_METHODS[name][0]
            return [(f"(`{SL}.{ref}` {base} {args[0]} \"CaseSensitive\")", BOOL)]
        if name == "strip":
            return [(f"(`{SL}.TrimTrailing` (`{SL}.Trim` {base}))", STR)]
        if name == "isdigit":
            # True when there are characters and every one is a decimal digit (IsNumeric takes signs and points).
            chars = self.temp(T("array", a=(STR,)), "chars")
            digits = self.temp(BOOL, "digits")
            element, index = self.uid("e"), self.uid("i")
            self.emit(self.wr(chars, f"(`{SL}.GetCharacterArrayFromString` {base})"))
            self.emit(self.wr(digits, f"(> (`{AL}.Array_Length` {self.rd(chars)}) 0)"))
            self.emit(f"(for ({element} {index}) {self.rd(chars)}\n"
                      f"  (if (not (`{SL}.Contains` \"0123456789\" {element} false false))\n"
                      f"    {self.wr(digits, 'false')}))")
            return [(self.rd(digits), BOOL)]
        if name == "split":
            # Without a separator Python splits at runs of whitespace and drops the empty parts; here the
            # separator is a space.
            separator = args[0] if args else quote(" ")
            cull = "false" if args else "true"
            return [(f"(`{SL}.ParseIntoArray` {base} {separator} {cull})", T("array", a=(STR,)))]
        if name == "join":
            return [(f"(`{SL}.JoinStringArray` {args[0]} {base})", STR)]
        if name == "replace":
            return [(f"(`{SL}.Replace` {base} {args[0]} {args[1]} \"CaseSensitive\")", STR)]
        if name == "find":
            return [(f"(`{SL}.FindSubstring` {base} {args[0]} false false -1)", INT)]
        if name in STRING_METHODS:
            ref, t = STRING_METHODS[name]
            return [(f"(`{SL}.{ref}` {base})", t)]
        raise self.fail(f"str.{name} is not supported", node)


def signature_only(prog: Program, api: Api, fn: Func) -> str:
    return Fn(prog, api, fn).signature(with_locals=False) + ")"


def compile_function(prog: Program, api: Api, fn: Func) -> str:
    return Fn(prog, api, fn).compile()


__all__ = ["compile_function", "json", "signature_only"]
