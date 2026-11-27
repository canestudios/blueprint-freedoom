"""Compare two exports of the same assets (export_assets.py JSON), e.g. the 5.9 source and a re-export of the 5.8 result.

    python tools/downgrade/compare.py Saved/downgrade/export Saved/downgrade/roundtrip

Graphs are compared node by node (by name) and pin by pin (by name and direction): class, properties, pin types, default
values and links. Struct members, variables, components and class defaults are compared as text. Node positions and
the engine's own tooltips for its structs' members are left out. Exit code 1 if anything differs.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

NODE = re.compile(r'^Begin Object Class=(\S+) Name="([^"]+)"[^\n]*\n(.*?)^End Object', re.M | re.S)
PIN = re.compile(r"^\s*CustomProperties Pin \((.*)\)\s*$", re.M)
IGNORED_PROPERTIES = {"NodePosX", "NodePosY", "NodeWidth", "NodeHeight", "ErrorMsg", "ErrorType", "bHasCompilerMessage"}
# The engine's own tooltips for the members of its structs, which change between versions.
TOOLTIP = re.compile(r'PropertyTooltip=NSLOCTEXT\("UObjectToolTips", "[^"]*", "(?:[^"\\]|\\.)*"\),')


def pin_fields(text: str) -> dict[str, str]:
    """A pin's `Name=Value,` fields; a value may hold commas inside quotes or brackets (NSLOCTEXT("a", "b", "c"))."""
    fields: dict[str, str] = {}
    i = 0
    while i < len(text):
        equals = text.find("=", i)
        if equals < 0:
            break
        name, depth, quoted, j = text[i:equals].strip(), 0, False, equals + 1
        while j < len(text):
            char = text[j]
            if quoted:
                if char == "\\":
                    j += 1
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            elif char == "," and depth == 0:
                break
            j += 1
        fields[name] = text[equals + 1 : j]
        i = j + 1
    return fields


def parse_nodes(text: str) -> dict[str, dict]:
    """Nodes by name; their pins by name and direction, links as "node.pin" (pin ids may be new after a rebuild)."""
    nodes, pin_names = {}, {}
    for cls, name, body in NODE.findall(text.replace("\r", "")):
        pins = {}
        for pin in PIN.findall(body):
            fields = pin_fields(pin)
            pin_names[fields.get("PinId")] = fields.get("PinName", "").strip('"')
            pins[(fields.get("PinName"), fields.get("Direction", "EGPD_Input"))] = fields
        props = [line.strip() for line in PIN.sub("", body).splitlines() if line.strip()]
        props = [TOOLTIP.sub("", p) for p in props if p.split("=", 1)[0].split("(")[0] not in IGNORED_PROPERTIES]
        nodes[name] = {"class": cls, "props": props, "pins": pins}
    for node in nodes.values():
        for fields in node["pins"].values():
            fields.pop("PinId", None)
            if "LinkedTo" in fields:
                links = [link.split() for link in fields["LinkedTo"].strip("()").split(",") if link.strip()]
                fields["LinkedTo"] = " ".join(sorted(f"{n}.{pin_names.get(i, i)}" for n, i in links))
    return nodes


def compare_graph(where: str, a: str, b: str, out: list[str], kinds: Counter) -> None:
    left, right = parse_nodes(a), parse_nodes(b)
    for name in sorted(set(left) | set(right)):
        if name not in right or name not in left:
            out.append(f"{where}: node {name} only in {'source' if name in left else 'result'}")
            kinds["node missing"] += 1
            continue
        x, y = left[name], right[name]
        if x["class"] != y["class"]:
            out.append(f"{where}/{name}: class {x['class']} != {y['class']}")
            kinds["class"] += 1
        for prop in sorted(set(x["props"]) ^ set(y["props"])):
            side = "source" if prop in x["props"] else "result"
            out.append(f"{where}/{name}: property only in {side}: {prop[:300]}")
            kinds["property " + prop.split("=", 1)[0].split("(")[0]] += 1
        for pin in sorted(set(x["pins"]) | set(y["pins"])):
            p, q = x["pins"].get(pin), y["pins"].get(pin)
            if p is None or q is None:
                out.append(f"{where}/{name}: pin {pin[0]} only in {'source' if p else 'result'}")
                kinds["pin missing"] += 1
                continue
            for key in sorted(set(p) | set(q)):
                if p.get(key) != q.get(key):
                    out.append(f"{where}/{name}.{p.get('PinName')}: {key} {p.get(key)} != {q.get(key)}")
                    kinds["pin " + key] += 1


def compare(source: Path, result: Path) -> tuple[list[str], Counter]:
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    out: list[str] = []
    kinds: Counter = Counter()
    rebuilt = json.loads((result / "manifest.json").read_text(encoding="utf-8"))
    for extra in sorted({a["path"] for a in rebuilt["assets"]} - {a["path"] for a in manifest["assets"]}):
        out.append(f"{extra}: only in the result")
        kinds["asset not in the source"] += 1
    for item in manifest["assets"]:
        a = json.loads((source / item["file"]).read_text(encoding="utf-8"))
        path = result / item["file"]
        if not path.exists():
            out.append(f"{item['path']}: missing from the result")
            kinds["asset missing"] += 1
            continue
        b = json.loads(path.read_text(encoding="utf-8"))
        for key in sorted(set(a) | set(b)):
            if key != "graphs":
                if a.get(key) != b.get(key):
                    out.append(f"{item['path']}: {key} differs\n  source: {str(a.get(key))[:600]}\n"
                               f"  result: {str(b.get(key))[:600]}")
                    kinds[key] += 1
                continue
            ga = {(g["kind"], g["name"]): g for g in a["graphs"]}
            gb = {(g["kind"], g["name"]): g for g in b["graphs"]}
            for graph in sorted(set(ga) | set(gb)):
                if graph not in ga or graph not in gb:
                    out.append(f"{item['path']}: graph {graph} only in {'source' if graph in ga else 'result'}")
                    kinds["graph missing"] += 1
                    continue
                for flag in ("guid", "allow_deletion", "allow_renaming", "editable", "node_count", "entry_metadata"):
                    if ga[graph].get(flag) != gb[graph].get(flag):
                        out.append(f"{item['path']}:{graph[1]}: {flag} {ga[graph].get(flag)} != {gb[graph].get(flag)}")
                        kinds["graph " + flag] += 1
                compare_graph(f"{item['path']}:{graph[1]}", ga[graph]["nodes"], gb[graph]["nodes"], out, kinds)
    return out, kinds


def main(argv: list[str]) -> int:
    out, kinds = compare(Path(argv[1]), Path(argv[2]))
    print("\n".join(out))
    print("\ndifferences by kind:" if out else "no differences")
    for kind, count in kinds.most_common():
        print(f"  {count:6d}  {kind}")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
