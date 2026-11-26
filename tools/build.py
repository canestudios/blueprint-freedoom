"""Build the Blueprint assets from the sources in Blueprints/doom.

    python tools/build.py            translate, then create and compile the assets in the running editor
    python tools/build.py --check    translate only (no editor needed once tools/api_cache.json is filled)
    python tools/build.py --all      rewrite every function, changed or not

The editor must be serving MCP (python tools/ue_mcp.py start) and be UE 5.9, whose Blueprint toolsets write the
graphs: on main (UE 5.8) only --check runs; the assets are built on experiment/wasm and converted
(tools/downgrade/README.md).
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pybp.api import Api  # noqa: E402
from pybp.compile import ALL_MUTATORS, CONSTRUCTION_SCRIPT, Fn, flat_targets  # noqa: E402
from pybp.model import EVENTS, Func, NotConst, Program, SourceError  # noqa: E402
from pybp.types import ROOT, T  # noqa: E402
from ue_mcp import Client, McpError  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SOURCES = REPO / "Blueprints" / "doom"
OUT = REPO / "Saved" / "pybp"
BASIC = {"int": "int", "float": "double", "bool": "bool", "str": "string", "name": "name", "byte": "byte",
         "text": "text"}
BASIC_STRUCTS = ("Vector", "Rotator", "Transform", "Vector2D", "LinearColor")
# Engine parents of the source classes that are actors: theirs have a construction script.
ACTOR_PARENTS = {"Actor", "Character", "Pawn", "PlayerController", "PlayerState", "GameModeBase", "GameStateBase", "HUD"}
# The engine's function flags of a remote call (EFunctionFlags): FUNC_Net, FUNC_NetReliable and where it runs.
FUNC_NET, FUNC_RELIABLE = 0x40, 0x80
FUNC_WHERE = {"server": 0x200000, "client": 0x1000000, "multicast": 0x4000}


STOP_PLAY = """
les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
if les.is_in_play_in_editor():
    les.editor_request_end_play()
    for _ in range(100):
        await asyncio.sleep(0.05)
        if not les.is_in_play_in_editor():
            break
'ok'
"""


def struct_field(prog: Program, name: str, t: T, default: str | None) -> dict:
    container = {"array": "Array", "set": "Set", "map": "Map"}.get(t.k, "None")
    inner = t.a[-1] if t.a else t
    reg = prog.reg
    # The struct tools report a member's type without the asset folder.
    element = reg.spell(inner).replace(f"{ROOT}/structs/", "").replace(f"{ROOT}/", "")
    field: dict = {"name": name, "container": container, "element": element, "default": default}
    if inner.k in BASIC:
        field.update(kind="basic", type=BASIC[inner.k])
    elif inner.k == "struct" and inner.n in BASIC_STRUCTS:
        field.update(kind="basic", type=inner.n)
    elif inner.k == "struct":
        path = reg.path(inner)
        field.update(kind="struct", type=f"{path}.{inner.n}" if path.startswith("/") else f"/Script/Engine.{inner.n}")
    else:
        field.update(kind="object", type=inner.n)
    return field


def struct_order(prog: Program) -> list[str]:
    """Structs with the ones they contain first."""
    done: list[str] = []

    def visit(name: str) -> None:
        if name in done:
            return
        struct = prog.struct(name)
        assert struct is not None
        for f in struct.fields:
            inner = f.type.a[-1] if f.type.a else f.type
            if inner.k == "struct" and prog.struct(inner.n) is not None and inner.n != name:
                visit(inner.n)
        done.append(name)

    for name in prog.reg.structs:
        visit(name)
    return done


def class_order(prog: Program) -> list[str]:
    done: list[str] = []

    def visit(name: str) -> None:
        cls = prog.cls(name)
        if cls is None or name in done:
            return
        visit(cls.parent)
        done.append(name)

    for name in prog.reg.classes:
        visit(name)
    return done


def module_order(prog: Program) -> list:
    """Modules with the ones they import first (a module's tables may be built from another's)."""
    done: list = []

    def visit(module, seen: tuple = ()) -> None:
        if module in done or module.name in seen:
            return
        for source, _ in module.imports.values():
            if source in prog.modules:
                visit(prog.modules[source], (*seen, module.name))
        done.append(module)

    for module in prog.modules.values():
        visit(module)
    return done


def default_value(prog: Program, module, node):
    """A class default as editor Python sets it (a number, string, bool or list of them), or None when the value
    is not a constant."""
    if isinstance(node, (ast.List, ast.Tuple)):
        items = [default_value(prog, module, item) for item in node.elts]
        return None if any(item is None for item in items) else items
    try:
        return prog.const(module, node)
    except NotConst:
        return None


def called_methods(prog: Program) -> set[str]:
    """The names of the methods some source calls (`x.name(...)`; `super().name()` is no call from outside)."""
    found = set()
    funcs = [f for m in prog.modules.values() for f in m.funcs.values()]
    funcs += [f for m in prog.modules.values() for c in m.classes.values() for f in c.methods.values()]
    for fn in funcs:
        for node in ast.walk(fn.node):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                base = node.func.value
                if not (isinstance(base, ast.Call) and isinstance(base.func, ast.Name) and base.func.id == "super"):
                    found.add(node.func.attr)
    return found


def const_methods(prog: Program) -> set[int]:
    """The methods a Blueprint can mark Const: they change nothing of `self` (no member assigned, no container of
    it changed or handed to a function, `self` handed to no call) and call only such methods of their own class. Not overrides or
    overridden methods (a Const function must match the function it overrides), not engine events or remote
    calls."""
    methods = {id(m): (c, m) for mod in prog.modules.values() for c in mod.classes.values() for m in c.methods.values()}

    def root(node: ast.AST) -> ast.AST:
        while isinstance(node, (ast.Attribute, ast.Subscript)):
            node = node.value
        return node

    candidates: dict[int, set[str]] = {}
    for key, (cls, m) in methods.items():
        if m.rpc or m.name in EVENTS or m.name == "post_init" or prog.method_of(cls.parent, m.name) is not None:
            continue
        if any(m.name in other.methods for mod in prog.modules.values() for other in mod.classes.values()
               if other is not cls and cls in prog.chain(other.name)):
            continue
        calls: set[str] = set()
        clean = True
        for node in ast.walk(m.node):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
                node, (ast.AugAssign, ast.AnnAssign)) else node.targets if isinstance(node, ast.Delete) else []
            targets = [part for t in targets for part in flat_targets(t)]  # `self.a, self.b = ...` too
            if any(isinstance(root(t), ast.Name) and root(t).id == "self" and t is not root(t) for t in targets):
                clean = False
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and isinstance(root(func.value), ast.Name) and root(func.value).id == "self":
                    if func.value is root(func.value):
                        calls.add(func.attr)  # self.method(...)
                    elif func.attr in ALL_MUTATORS:
                        clean = False  # self.items.append(...)
                for arg in [*node.args, *(k.value for k in node.keywords)]:
                    if isinstance(arg, ast.Name) and arg.id == "self":
                        clean = False
                    # A container member handed to a function goes by reference, which may change it.
                    member = prog.field_of(cls.name, arg.attr) if (
                        isinstance(arg, ast.Attribute) and isinstance(arg.value, ast.Name) and arg.value.id == "self"
                    ) else None
                    if member is not None and member[1].type.k in ("array", "map", "set"):
                        clean = False
        if clean:
            candidates[key] = calls
    const: set[int] = set(candidates)
    changed = True
    while changed:
        changed = False
        for key in list(const):
            cls, _ = methods[key]
            for name in candidates[key]:
                callee = prog.method_of(cls.name, name)
                if callee is None or id(callee) not in const:
                    const.discard(key)
                    changed = True
                    break
    return const


def called_from_outside(prog: Program) -> set[int]:
    """The `_name` functions that something outside their own Blueprint calls: a class's method called on another
    object, from another class or a child class (`super()` too); a library function called from a class or
    another module. A Private function may be called from its own Blueprint only."""
    outside: set[int] = set()
    for mod in prog.modules.values():
        owners = [(None, f) for f in mod.funcs.values()]
        owners += [(c, m) for c in mod.classes.values() for m in c.methods.values()]
        for owner, fn in owners:
            for node in ast.walk(fn.node):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if isinstance(func, ast.Name) and func.id.startswith("_"):
                    for other in prog.modules.values():
                        if func.id in other.funcs and (other is not mod or owner is not None):
                            outside.add(id(other.funcs[func.id]))
                elif isinstance(func, ast.Attribute) and func.attr.startswith("_"):
                    own_call = isinstance(func.value, ast.Name) and func.value.id == "self" and owner is not None
                    if own_call and func.attr in owner.methods:
                        continue
                    for other in prog.modules.values():
                        if func.attr in other.funcs and not (other is mod and owner is None):
                            outside.add(id(other.funcs[func.attr]))
                        for c in other.classes.values():
                            if func.attr in c.methods:
                                outside.add(id(c.methods[func.attr]))
    return outside


def default_text(prog: Program, module, node) -> str | None:
    if node is None:
        return None
    try:
        value = prog.const(module, node)
    except Exception:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def variable_tooltip(module, line: int) -> str:
    """A variable's tooltip: the comment at the end of its declaration, else the comment lines above it."""
    if not line:
        return ""
    return module.comment_on(line) or " ".join(module.comment_above(line))


def translate(prog: Program, api: Api) -> dict:
    reg = prog.reg
    plan: dict = {"blueprints": [], "structs": [], "signatures": [], "bodies": [], "class_paths": {}}
    const = const_methods(prog)
    outside = called_from_outside(prog)

    def function_flags(fn: Func) -> dict:
        """A function's details: its module as category, its docstring as tooltip, Private for a `_name` that only
        its own Blueprint calls, Const for a method that changes nothing of its object."""
        flags: dict = {"category": fn.module.name, "tooltip": ast.get_docstring(fn.node) or ""}
        same = [fn, fn.cls.methods.get(fn.name) if fn.cls else fn.module.funcs.get(fn.name)]
        if fn.name.startswith("_") and not any(id(f) in outside for f in same if f):
            flags["access"] = "Private"
        if any(id(f) in const for f in same if f):
            flags["bIsConst"] = True
        return flags

    dsl_dir = OUT / "dsl"
    dsl_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []

    for name in struct_order(prog):
        struct = prog.struct(name)
        assert struct is not None
        plan["structs"].append({
            "path": f"{ROOT}/structs/{name}",
            "fields": [struct_field(prog, f.name, f.type, default_text(prog, struct.module, f.default))
                       for f in struct.fields],
        })

    def blueprint(path: str, parent: str, variables: list[dict], functions: list[Func]) -> None:
        # A method a parent class of the sources also has is an override: its graph is made from the parent's.
        overrides = [
            f.name for f in functions
            if f.cls is not None and (parent_fn := prog.method_of(f.cls.parent, f.name)) is not None
            and inline_body(parent_fn) is None  # a parent's method written into its event graph is no function
        ]
        plan["blueprints"].append({"path": path, "parent": parent, "variables": variables,
                                   "functions": [f.name for f in functions if f.name not in overrides],
                                   "overrides": overrides,
                                   "function_flags": {f.name: function_flags(f) for f in functions
                                                      if f.name not in overrides and f.name != CONSTRUCTION_SCRIPT}})
        plan["class_paths"][path.rsplit("/", 1)[-1]] = path
        if not functions:
            return
        asset_dir = dsl_dir / path.rsplit("/", 1)[-1]
        asset_dir.mkdir(exist_ok=True)
        signatures = []
        entry = plan["blueprints"][-1]
        entry["signature_hashes"] = {}
        for fn in functions:
            compiler = Fn(prog, api, fn)
            if fn.name not in overrides:
                text = compiler.signature(with_locals=False) + ")"
                signatures.append(text)
                entry["signature_hashes"][fn.name] = hashlib.sha256(text.encode()).hexdigest()
            try:
                body = compiler.compile()
            except SourceError as exc:
                errors.append(str(exc))
                continue
            file = asset_dir / f"{fn.name}.dsl"
            file.write_text(body, encoding="utf-8")
            plan["bodies"].append({"asset": path, "scope": "", "file": str(file), "label": f"{path}.{fn.name}",
                                   "hash": hashlib.sha256(body.encode()).hexdigest()})
        file = asset_dir / "_signatures.dsl"
        file.write_text("\n".join(signatures), encoding="utf-8")
        plan["signatures"].append({"asset": path, "scope": "", "file": str(file), "label": f"{path} signatures",
                                   "hash": hashlib.sha256("\n".join(signatures).encode()).hexdigest()})

    # Globals live on the game instance; tables are the class defaults of a data class per module.
    global_vars = [
        {"name": f"{module.name}_{name}", "type": reg.spell(t)}
        for module in prog.modules.values() for name, (t, _) in module.globals.items()
    ]
    if prog.cls("DoomGlobals") is None:
        blueprint(f"{ROOT}/DoomGlobals", "GameInstance", global_vars, [])
    inits = [m for m in module_order(prog) if "init_tables" in m.funcs]
    file = dsl_dir / "DoomGlobals_events.dsl"
    calls = "\n".join(f"  (`{ROOT}/{m.name}.init_tables`)" for m in inits)
    text = f"(event `self.ReceiveInit`\n{calls or '  _'})"
    file.write_text(text, encoding="utf-8")
    plan["bodies"].append({"asset": f"{ROOT}/DoomGlobals", "scope": "", "file": str(file),
                           "label": f"{ROOT}/DoomGlobals events", "hash": hashlib.sha256(text.encode()).hexdigest()})
    for module in prog.modules.values():
        if module.funcs:
            blueprint(f"{ROOT}/{module.name}", "BlueprintFunctionLibrary", [], list(module.funcs.values()))
    called = called_methods(prog)
    inline_bodies: dict[int, list[str] | None] = {}

    def inline_body(method: Func) -> list[str] | None:
        """The statements of an engine event's method when they go into the event graph itself: the method is
        never called from the sources (the benchmarks call `tick`) and its body needs no local variables."""
        if id(method) not in inline_bodies:
            body = None
            if method.name in EVENTS and method.name not in called and not method.rpc:
                try:
                    body = Fn(prog, api, method).event_body(EVENTS[method.name][1])
                except SourceError:
                    body = None
            inline_bodies[id(method)] = body
        return inline_bodies[id(method)]

    for name in class_order(prog):
        cls = prog.cls(name)
        assert cls is not None
        components = {c[0] for c in cls.components}
        variables = [
            {"name": v.name, "type": reg.spell(v.type), "rep": v.rep}
            for v in cls.fields.values() if v.name not in components
        ]
        if name == "DoomGlobals":
            variables += global_vars
        # A remote call is a custom event with the engine's net flags; an event has no local variables, so the
        # method's body is the function `<name>_body`, which the event calls.
        remote = [m for m in cls.methods.values() if m.rpc]
        inline = {m.name: body for m in cls.methods.values() if (body := inline_body(m)) is not None}
        functions = [m for m in cls.methods.values() if not m.rpc and m.name not in inline]
        removed = list(inline)
        # `post_init` is the class's construction script itself. The engine runs the parents' construction
        # scripts first, which is where Python's post_init calls `super().post_init()`.
        construction = cls.methods.get("post_init")
        actor = prog.engine_parent(name) in ACTOR_PARENTS
        if construction is None and actor:
            removed.append("post_init")  # one whose values all moved to the Class Defaults
        if construction is not None and actor:
            if prog.method_of(cls.parent, "post_init") is not None and not any(
                isinstance(n, ast.Attribute) and n.attr == "post_init" and isinstance(n.value, ast.Call)
                for n in ast.walk(construction.node)
            ):
                errors.append(f"{cls.module.file}: {name}.post_init must call super().post_init() first: the "
                              "engine runs the parent's construction script anyway")
            functions = [dataclasses.replace(m, name=CONSTRUCTION_SCRIPT) if m is construction else m
                         for m in functions]
            removed.append("post_init")
        for m in remote:
            if m.returns:
                errors.append(f"{cls.module.file}: {m.name}: a remote call returns nothing")
            functions.append(dataclasses.replace(m, name=m.name + "_body", rpc=""))
        blueprint(f"{ROOT}/{name}", cls.parent, variables, functions)
        entry = plan["blueprints"][-1]
        entry["remove"] = removed
        entry["variable_meta"] = {
            v.name: {"category": cls.module.name, "tooltip": variable_tooltip(cls.module, v.line)}
            for v in cls.fields.values() if v.name not in components
        }
        if name == "DoomGlobals":
            entry["variable_meta"].update({
                f"{m.name}_{g}": {"category": m.name, "tooltip": variable_tooltip(m, m.global_lines.get(g, 0))}
                for m in prog.modules.values() for g in m.globals
            })
        entry["remote"] = [
            {"name": m.name, "flags": FUNC_NET | FUNC_WHERE[m.rpc] | (FUNC_RELIABLE if m.reliable else 0)}
            for m in remote
        ]
        entry["components"] = [
            {"name": c[0], "class": c[1], "parent": c[2], "values": cls.component_values.get(c[0], {})}
            for c in cls.components
        ]
        # Class Defaults: the values a class body gives (engine properties: `hud_class = DoomHUD`) and the
        # values its variables are declared with (`health: int = replicated(100)`).
        entry["defaults"] = {
            key: {"class": value.id} if isinstance(value, ast.Name) and prog.cls(value.id) else
            {"value": default_value(prog, cls.module, value)}
            for key, value in cls.defaults.items()
        }
        for var in cls.fields.values():
            if var.name not in components and var.default is not None:
                value = default_value(prog, cls.module, var.default)
                if value is None:
                    errors.append(f"{cls.module.file}: {name}.{var.name}: the declared value is no constant")
                else:
                    entry["defaults"][var.name] = {"value": value}
        if name == "DoomGlobals":
            # The module tables written out as constants (init_tables fills the others).
            for module in prog.modules.values():
                for global_name, table in module.global_defaults.items():
                    # A map goes as its pairs: JSON would make its keys strings.
                    value = {"pairs": [[k, v] for k, v in table.items()]} if isinstance(table, dict) else {"value": table}
                    entry["defaults"][f"{module.name}_{global_name}"] = value
        events = []
        for method in cls.methods.values():
            if method.name in inline:
                event, names = EVENTS[method.name]
                params = f" (params {' '.join(f'({n})' for n in names)})" if names else ""
                body = "\n".join("  " + line for chunk in inline[method.name] for line in chunk.split("\n"))
                events.append(f"(event `{event}`{params}\n{body or '  _'})")
                continue
            ancestor = prog.method_of(cls.parent, method.name)
            if ancestor is not None and inline_body(ancestor) is None:
                continue  # the parent's event graph already calls this method: the override runs
            if method.name in EVENTS:
                event, names = EVENTS[method.name]
                args = " ".join(f":`{p.name}` {n}" for p, n in zip(method.params, names, strict=False))
                params = f" (params {' '.join(f'({n})' for n in names)})" if names else ""
                events.append(f"(event `{event}`{params}\n  (`self.{method.name}`{' ' if args else ''}{args}))")
        if construction is None and actor:
            events.append(f"(fn `{CONSTRUCTION_SCRIPT}`\n  _)")  # nothing left to construct: an empty script
        for method in remote:
            params = " ".join(f"({p.name} :type {json.dumps(reg.spell(p.type))})" for p in method.params)
            args = "".join(f" :`{p.name}` {p.name}" for p in method.params)
            events.append(f"(event `{method.name}`\n  (params {params})\n  (`self.{method.name}_body`{args}))"
                          if params else f"(event `{method.name}`\n  (`self.{method.name}_body`))")
        # A variable with a RepNotify calls `OnRep_<name>` (the editor's name for it) when it changes; that calls
        # the source's callback on a client only, as the engine does for a native property (a Blueprint also
        # calls it where the variable is set, the server included).
        for var in cls.fields.values():
            if var.rep != "notify":
                continue
            callback = prog.method_of(name, var.notify)
            if callback is None or callback.params or callback.returns:
                errors.append(f"{cls.module.file}: {var.name}: {var.notify!r} is no method without parameters")
                continue
            events.append(f"(fn `OnRep_{var.name}`\n  (if (not (`Actor.HasAuthority` :`self` self))\n"
                          f"    (`self.{var.notify}`)))")
        if events:
            file = dsl_dir / name / "_events.dsl"
            file.parent.mkdir(exist_ok=True)  # a class whose methods all went into its event graph has no functions
            file.write_text("\n".join(events), encoding="utf-8")
            entry["events_file"] = str(file)
            plan["bodies"].append({"asset": f"{ROOT}/{name}", "scope": "", "file": str(file),
                                   "label": f"{ROOT}/{name} events",
                                   "hash": hashlib.sha256(("\n".join(events) + json.dumps(entry["remote"]))
                                                          .encode()).hexdigest()})
    api.save()
    plan["errors"] = errors
    return plan


def run_phase(client: Client, phase: str, plan_file: Path, args: list[str]) -> dict:
    template = (Path(__file__).parent / "pybp" / "apply_editor.py").read_text(encoding="utf-8")
    header = f"PLAN = {str(plan_file)!r}\nPHASE = {phase!r}\nARGS = {args!r}\n"
    text = client.python(header + template)
    return json.loads(text) if isinstance(text, str) else text


def main(argv: list[str]) -> int:
    prog = Program()
    api = Api()
    try:
        prog.load(SOURCES)
        plan = translate(prog, api)
    except SourceError as exc:
        print("ERROR", exc)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    plan_file = OUT / "plan.json"
    for error in plan["errors"]:
        print("ERROR", error)
    print(f"{len(plan['structs'])} structs, {len(plan['blueprints'])} blueprints, {len(plan['bodies'])} functions")
    if plan["errors"] or "--check" in argv:
        return 1 if plan["errors"] else 0

    # Only what changed since the last build is written again; a changed signature rewrites every caller.
    state_file = OUT / "state.json"
    state = json.loads(state_file.read_text()) if state_file.exists() and "--all" not in argv else {}
    sig_changed = any(state.get(s["label"]) != s["hash"] for s in plan["signatures"])
    full = dict(plan)
    if not sig_changed:
        plan["signatures"] = []
        plan["bodies"] = [b for b in plan["bodies"] if state.get(b["label"]) != b["hash"]]
    # A function whose signature changed loses its old body before the new signature is written: the old body
    # may not fit it (a parameter of another type, a local that is now a parameter), and the write would fail.
    for item in plan["blueprints"]:
        item["clear"] = [name for name, digest in item.get("signature_hashes", {}).items()
                         if state.get(f"signature {item['path']}.{name}") != digest]
    plan_file.write_text(json.dumps(plan), encoding="utf-8")
    client = Client(timeout=3600)  # a phase of a full rebuild can take more than ten minutes
    # The graphs are written with UE 5.9's Blueprint toolsets, which UE 5.8 does not have: this branch's assets are
    # built on experiment/wasm and converted (tools/downgrade/README.md).
    if "BlueprintToolsets" not in client.tool("list_toolsets", {}):
        print("this editor has no BlueprintToolsets (UE 5.9): build on experiment/wasm, then convert the assets with "
              "tools/downgrade/convert.py")
        return 1
    # Assets cannot be rebuilt while a Play-In-Editor session uses them.
    client.python(STOP_PLAY)
    failed = False
    phases = ["assets", "clear", "signatures", "overrides", "remote", "bodies", "metadata", "compile", "defaults",
              "save"] if (sig_changed or "--all" in argv) else ["remote", "bodies", "metadata", "compile", "defaults",
                                                                "save"]
    if "--assets" in argv and "assets" not in phases:
        phases.insert(0, "assets")
    for phase in phases:
        try:
            report = run_phase(client, phase, plan_file, [])
        except McpError as exc:
            print(f"{phase}: FAILED\n{exc}")
            return 1
        for error in report["errors"]:
            print(f"{phase}: {error}")
        print(f"{phase}: {len(report['done'])} done, {len(report['errors'])} problems")
        if phase in ("signatures", "bodies"):
            done = set(report["done"])
            for item in full["signatures" if phase == "signatures" else "bodies"]:
                if item["label"] in done:
                    state[item["label"]] = item["hash"]
                elif phase == "bodies" and sig_changed:
                    state.pop(item["label"], None)
            if phase == "signatures":
                for item in plan["blueprints"]:
                    if f"{item['path']} signatures" in done:
                        for name, digest in item.get("signature_hashes", {}).items():
                            state[f"signature {item['path']}.{name}"] = digest
        failed = failed or bool(report["errors"])
        if failed and phase in ("assets", "signatures"):
            break
    state_file.write_text(json.dumps(state), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
