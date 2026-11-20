"""The types the Blueprint sources use, and how Unreal spells them."""

from __future__ import annotations

import ast
from dataclasses import dataclass

ROOT = "/Game/DoomBP"


@dataclass(frozen=True)
class T:
    k: str  # int float bool str name struct object class enum array map set any void
    n: str = ""  # the struct, class or enum name
    a: tuple["T", ...] = ()

    def __str__(self) -> str:
        if self.k in ("array", "set"):
            return f"{self.k}[{self.a[0]}]"
        if self.k == "map":
            return f"map[{self.a[0]}, {self.a[1]}]"
        return self.n or self.k


INT, FLOAT, BOOL, STR, NAME, ANY, VOID = (T(k) for k in ("int", "float", "bool", "str", "name", "any", "void"))
BYTE = T("byte")
TEXT = T("text")


def array(of: T) -> T:
    return T("array", a=(of,))


# Engine structs the sources may name (everything else capitalised is taken as an engine class).
ENGINE_STRUCTS = {
    "Vector", "Vector2D", "Rotator", "LinearColor", "Transform", "HitResult", "Key", "Color", "IntPoint",
    "MaterialSpriteElement", "ProcMeshTangent", "Box2D", "Guid", "DateTime", "TimerHandle", "JsonObjectWrapper",
    "PostProcessSettings", "WeightedBlendable", "WeightedBlendables", "Vector4", "IntVector", "Quat",
}
ENGINE_ENUMS: set[str] = set()


class Registry:
    """Names declared by the sources: structs, classes, enums."""

    def __init__(self) -> None:
        self.structs: dict[str, object] = {}
        self.classes: dict[str, object] = {}
        self.enums: dict[str, list[str]] = {}

    def is_enum(self, name: str) -> bool:
        return name in self.enums or name in ENGINE_ENUMS or (
            len(name) > 2 and name[0] == "E" and name[1].isupper() and name not in self.classes
        )

    def parse(self, node: ast.AST | None) -> T:
        if node is None:
            return VOID
        if isinstance(node, ast.Constant):
            if node.value is None:
                return VOID
            if isinstance(node.value, str):
                return self.parse(ast.parse(node.value, mode="eval").body)
        if isinstance(node, ast.Name):
            return self.named(node.id)
        if isinstance(node, ast.Attribute):
            return self.named(node.attr)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            left, right = self.parse(node.left), self.parse(node.right)
            return right if left == VOID else left
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            head = node.value.id
            args = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            if head == "list":
                return T("array", a=(self.parse(args[0]),))
            if head == "set":
                return T("set", a=(self.parse(args[0]),))
            if head == "dict":
                return T("map", a=(self.parse(args[0]), self.parse(args[1])))
            if head == "tuple":
                return T("tuple", a=tuple(self.parse(a) for a in args))
            if head in ("Class", "type"):
                return T("class", self.parse(args[0]).n)
            if head in ("Optional", "Global", "Ref"):
                return self.parse(args[0])
        raise SyntaxError(f"unsupported type: {ast.unparse(node)}")

    def named(self, name: str) -> T:
        simple = {"int": INT, "float": FLOAT, "bool": BOOL, "str": STR, "Name": NAME, "Any": ANY, "None": VOID,
                  "Byte": BYTE, "Text": TEXT}
        if name in simple:
            return simple[name]
        if name in self.structs or name in ENGINE_STRUCTS:
            return T("struct", name)
        if self.is_enum(name):
            return T("enum", name)
        return T("object", name)

    def path(self, t: T) -> str:
        """The asset path of a declared struct or class; an engine one keeps its bare name."""
        if t.k == "struct" and t.n in self.structs:
            return f"{ROOT}/structs/{t.n}"
        if t.k == "enum" and t.n in self.enums:
            return f"{ROOT}/structs/{t.n}"
        if t.k in ("object", "class") and t.n in self.classes:
            return f"{ROOT}/{t.n}"
        return t.n

    def spell(self, t: T) -> str:
        """The pin type as the editor words it (what the DSL's :type and pin_type_from_text read)."""
        if t.k == "int":
            return "Integer"
        if t.k == "float":
            return "Float (double-precision)"
        if t.k == "bool":
            return "Boolean"
        if t.k == "str":
            return "String"
        if t.k == "name":
            return "Name"
        if t.k == "byte":
            return "Byte"
        if t.k == "text":
            return "Text"
        if t.k == "struct":
            return f"{self.path(t)} Structure"
        if t.k == "enum":
            return f"{self.path(t)} Enum"
        if t.k == "object":
            return f"{self.path(t)} Object Reference"
        if t.k == "class":
            return f"{self.path(t)} Class Reference"
        if t.k == "array":
            return f"Array of {self.spell(t.a[0])}"
        if t.k == "set":
            return f"Set of {self.spell(t.a[0])}"
        if t.k == "map":
            return f"Map of {self.spell(t.a[0])} to {self.spell(t.a[1])}"
        raise SyntaxError(f"type {t} has no pin spelling")


def from_text(text: str) -> T:
    """A pin type from the words a node schema uses."""
    text = text.strip()
    for suffix in (" (by ref)", " (const)"):
        text = text.replace(suffix, "")
    if text.startswith("Array of "):
        return T("array", a=(from_text(text[9:]),))
    if text.startswith("Set of "):
        return T("set", a=(from_text(text[7:]),))
    if text.startswith("Map of "):
        key, _, value = text[7:].partition(" to ")
        return T("map", a=(from_text(key), from_text(value)))
    simple = {"Integer": INT, "Integer64": INT, "Boolean": BOOL, "String": STR, "Name": NAME, "Wildcard": ANY,
              "Byte": BYTE, "Text": TEXT, "Exec": T("exec")}
    if text in simple:
        return simple[text]
    if text.startswith("Float"):
        return FLOAT
    for suffix, kind in ((" Structure", "struct"), (" Object Reference", "object"), (" Class Reference", "class"),
                         (" Enum", "enum"), (" Soft Object Reference", "object"), (" Interface", "object")):
        if text.endswith(suffix):
            name = text[: -len(suffix)]
            return T(kind, name.rsplit("/", 1)[-1])
    return ANY
