"""Pins of engine nodes, asked from the editor (the DSL's Schema tool) and kept in tools/api_cache.json."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .types import T, from_text

CACHE = Path(__file__).resolve().parents[1] / "api_cache.json"
# Any Blueprint works as the context a node is looked up in; the build creates this one first.
CONTEXT = "/Game/DoomBP/api_context.api_context"
ENSURE_CONTEXT = """
if not unreal.EditorAssetLibrary.does_asset_exist('/Game/DoomBP/api_context'):
    made = unreal.BlueprintEditorLibrary.create_blueprint_asset_with_parent(
        '/Game/DoomBP/api_context', unreal.BlueprintFunctionLibrary.static_class())
    unreal.BlueprintEditorLibrary.add_function_graph(made, 'lookup')
'ok'
"""


@dataclass
class Pin:
    name: str
    type: T
    text: str


@dataclass
class Schema:
    ref: str
    inputs: list[Pin]
    outputs: list[Pin]
    pure: bool
    target: bool  # has a `self` pin: a member function called on an object


def _groups(text: str) -> list[str]:
    """Top-level parenthesised groups of `text`."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "(":
            if depth == 0:
                start = i
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                out.append(text[start + 1 : i])
    return out


def parse(ref: str, text: str) -> Schema:
    body = text.strip()
    if not body.startswith("(node"):
        raise KeyError(f"no node `{ref}`: {text.strip()[:300]}")
    inputs: list[Pin] = []
    outputs: list[Pin] = []
    for section in _groups(body[1:-1]):
        head, _, rest = section.partition(" ")
        if head not in ("in", "out"):
            continue
        for pin in _groups(rest):
            match = re.match(r"`((?:[^`\\]|\\.)*)`\s*(.*)", pin, re.S)
            if match:
                (inputs if head == "in" else outputs).append(Pin(match[1], from_text(match[2]), match[2].strip()))
    pure = not any(p.type.k == "exec" for p in inputs)
    return Schema(
        ref,
        [p for p in inputs if p.type.k != "exec"],
        [p for p in outputs if p.type.k != "exec"],
        pure,
        any(p.name == "self" for p in inputs),
    )


class Api:
    def __init__(self) -> None:
        self.raw: dict[str, str] = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
        self.parsed: dict[str, Schema] = {}
        self.client = None
        self.dirty = False

    def get(self, ref: str) -> Schema:
        if ref not in self.parsed:
            if ref not in self.raw:
                self.raw[ref] = self.fetch(ref)
                self.dirty = True
            self.parsed[ref] = parse(ref, self.raw[ref])
        return self.parsed[ref]

    def fetch(self, ref: str) -> str:
        if self.client is None:
            import sys

            sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
            from ue_mcp import Client

            self.client = Client()
            # The context Blueprint must exist before the first lookup.
            self.client.python(ENSURE_CONTEXT)
        try:
            return str(self.client.call(
                "BlueprintToolsets.BlueprintDslToolset", "Schema", assetPath=CONTEXT, nodeType=ref
            ))
        except Exception as exc:  # the editor names what it could not find
            return f"ERROR {exc}"

    def save(self) -> None:
        if self.dirty:
            good = {k: v for k, v in sorted(self.raw.items()) if not v.startswith("ERROR")}
            CACHE.write_text(json.dumps(good, indent=1), encoding="utf-8")
            self.dirty = False
