"""Bring a data set imported by unrealpy-freedoom into this project.

    python tools/bake.py [freedoom1|doom] [--source <unrealpy-freedoom checkout>] [--manifest] [E1M1 ...]

`--manifest` bakes the data set's manifest only (with `--no-copy`, nothing is copied either).

Copies the imported Unreal assets (textures, sprites, sounds, music, materials) and bakes every map's JSON
into a `MapData` asset, plus the data set's `ManifestData`. The editor must be serving MCP and the Blueprint
assets must be built (python tools/build.py). Nothing this writes is committed: it is Doom data.
"""

from __future__ import annotations

import ast
import fnmatch
import functools
import json
import shutil
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import STOP_PLAY  # noqa: E402
from ue_mcp import Client  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SETS = {"freedoom1": ("doom_local_freedoom1", "FreedoomLocal"), "doom": ("doom_local", "DoomLocal")}


def png_top_colour(path: Path) -> tuple[float, float, float]:
    """Average colour of an 8-bit RGB(A) PNG's top row, as linear floats (what the sky fades to)."""
    data = path.read_bytes()
    width, height, depth, kind = struct.unpack(">IIBB", data[16:26])
    channels = {2: 3, 6: 4}[kind]
    raw, offset = b"", 8
    while offset < len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        if data[offset + 4 : offset + 8] == b"IDAT":
            raw += data[offset + 8 : offset + 8 + length]
        offset += 12 + length
    row = zlib.decompress(raw)[1 : 1 + width * channels]  # the first row's filter is None or Sub
    pixels = [list(row[i : i + channels]) for i in range(0, len(row), channels)]
    if zlib.decompress(raw)[0] == 1:
        for i in range(1, len(pixels)):
            pixels[i] = [(pixels[i][c] + pixels[i - 1][c]) & 255 for c in range(channels)]
    return tuple((sum(p[c] for p in pixels) / len(pixels) / 255) ** 2.2 for c in range(3))  # type: ignore[return-value]


@functools.cache
def glow_classes() -> list[tuple[str, float, float, float, float, list[str]]]:
    """`lighting.GLOW_CLASSES` of the Blueprint sources, read from the source (it is never run)."""
    tree = ast.parse((REPO / "Blueprints" / "doom" / "lighting.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "GLOW_CLASSES":
            assert isinstance(node.value, ast.List)
            return [tuple(ast.literal_eval(arg) for arg in call.args) for call in node.value.elts]  # type: ignore[misc]
    raise RuntimeError("no GLOW_CLASSES in Blueprints/doom/lighting.py")


def panel_colour(path: Path) -> tuple[float, float, float] | None:
    """The Python game's `lighting.panel_colour`: the mean colour of a glowing texture's glowing pixels, its
    brightest channel scaled to 1 (None when the texture is not in a glow class or has no glowing pixel). The
    texture's PNG is the importer's: RGBA8 rows without filtering (`wad.png_rows`)."""
    key = path.stem
    spec = next((g for g in glow_classes() if any(fnmatch.fnmatchcase(key, p) for p in g[5])), None)
    if spec is None:
        return None
    _, _, chroma, threshold, band, _ = spec
    data = path.read_bytes()
    width, height = struct.unpack(">II", data[16:24])
    pos, idat = 8, b""
    while pos < len(data):
        size, kind = struct.unpack(">I4s", data[pos : pos + 8])
        if kind == b"IDAT":
            idat += data[pos + 8 : pos + 8 + size]
        pos += 12 + size
    raw = zlib.decompress(idat)
    stride = width * 4 + 1
    total, weight = [0.0, 0.0, 0.0], 0.0
    for y in range(height):
        line = raw[y * stride + 1 : (y + 1) * stride]
        for x in range(width):
            if line[x * 4 + 3] < 128:
                continue
            rgb = [line[x * 4 + c] / 255 for c in range(3)]
            high = max(rgb)
            t = min(1.0, max(0.0, (high + chroma * (high - min(rgb)) - threshold) / band))
            t = t * t * (3 - 2 * t)
            weight += t
            for c in range(3):
                total[c] += rgb[c] * t
    if weight > 0 and max(total) > 0:
        peak = max(total)
        return total[0] / peak, total[1] / peak, total[2] / peak
    return None


def shape_map(data: dict) -> dict:
    """The map JSON as the properties of a MapData asset."""
    return {
        "marker": data["marker"],
        "sectors": data["sectors"],
        "sides": data["sides"],
        "lines": data["lines"],
        "vertices": [{"X": v[0], "Y": v[1]} for v in data["vertices"]],
        "nodes": [{"x": n[0], "y": n[1], "dx": n[2], "dy": n[3], "right": n[12], "left": n[13]}
                  for n in data["nodes"]],
        "segs": [dict(zip(("a", "b", "angle", "line", "side", "offset"), s, strict=True)) for s in data["segs"]],
        "leaves": [{"count": leaf[0], "first": leaf[1]} for leaf in data["leaves"]],
        "polygons": [{"sector": p["sector"], "points": [{"X": x, "Y": y} for x, y in p["points"]]}
                     for p in data["polygons"]],
        "things": [dict(zip(("x", "y", "angle", "kind", "flags"), t, strict=True)) for t in data["things"]],
        "bounds": [float(v) for v in data["bounds"]],
        "textures": {k: {"w": v[0], "h": v[1]} for k, v in data["textures"].items()},
        "sprites": {k: dict(zip(("width", "height", "left", "top"), v, strict=True))
                    for k, v in data["sprites"].items()},
        "source_sha256": data["source_sha256"],
    }


# The struct each list or map of a MapData holds (a vertex or a polygon point is a Vector2D).
MAP_STRUCTS = {"sectors": "Sector", "sides": "Side", "lines": "Line", "nodes": "Node", "segs": "Seg",
               "leaves": "Leaf", "polygons": "Polygon", "things": "Thing", "textures": "TexSize",
               "sprites": "SpriteInfo"}

EDITOR = '''
import json
with open(FILE, encoding="utf-8") as handle:
    jobs = json.load(handle)
EAL = unreal.EditorAssetLibrary
types = {}


def struct_value(item, name):
    """A struct of the sources made from its JSON object; {"X", "Y"} is a Vector2D."""
    if set(item) == {"X", "Y"}:
        return unreal.Vector2D(item["X"], item["Y"])
    if name not in types:
        uds = unreal.load_object(None, "/Game/DoomBP/structs/" + name + "." + name)
        types[name] = unreal.get_type_from_struct(uds)
    made = types[name]()
    for key, field in item.items():
        if isinstance(field, list) and field and isinstance(field[0], dict):
            field = [struct_value(v, "") for v in field]
        made.set_editor_property(key, field)
    return made


done = []
for job in jobs:
    path = job["folder"] + "/" + job["name"]
    if not EAL.does_asset_exist(path):
        cls = unreal.load_object(None, job["class"])
        await call_tool("EditorToolset.DataAssetToolset.Create", folderPath=job["folder"], assetName=job["name"],
                        assetType={"refPath": cls.get_path_name()})
    ref = {"refPath": path + "." + job["name"]}
    with open(job["values"], encoding="utf-8") as handle:
        values = handle.read()
    if job.get("structs"):
        # Set from editor Python: the object tool takes minutes for a large map.
        asset = unreal.load_asset(path)
        for key, field in json.loads(values).items():
            kind = job["structs"].get(key, "")
            if isinstance(field, list) and field and isinstance(field[0], dict):
                field = [struct_value(v, kind) for v in field]
            elif isinstance(field, dict) and kind:
                field = {k: struct_value(v, kind) for k, v in field.items()}
            asset.set_editor_property(key, field)
            await asyncio.sleep(0)
    else:
        await call_tool("EditorToolset.ObjectToolset.SetProperties", instance=ref, values=values)
    EAL.save_asset(path, only_if_is_dirty=False)
    done.append(job["name"])
    await asyncio.sleep(0)
json.dumps(done)
'''


def main(argv: list[str]) -> int:
    name = next((a for a in argv if a in SETS), "freedoom1")
    source = Path(argv[argv.index("--source") + 1]) if "--source" in argv else REPO.parent / "unrealpy-freedoom"
    folder, content = SETS[name]
    assets = source / "Content/Python/unrealpy" / folder
    if not (assets / "manifest.json").exists():
        print(f"no extracted data set in {assets}: import it in unrealpy-freedoom first")
        return 1
    imported = source / "Content" / content
    target = REPO / "Content" / content
    if "--no-copy" not in argv:
        for item in imported.iterdir():
            if item.name == "bp":
                continue
            if item.is_dir():
                shutil.copytree(item, target / item.name, dirs_exist_ok=True)
            else:
                target.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target / item.name)
        print(f"copied {imported} to {target}")
    manifest = json.loads((assets / "manifest.json").read_text(encoding="utf-8"))
    names = json.loads((assets / "names.json").read_text(encoding="utf-8")) if (assets / "names.json").exists() else {}
    out = REPO / "Saved" / "bake"
    out.mkdir(parents=True, exist_ok=True)
    jobs = []
    sky = {}
    for episode in "1234":
        png = assets / "textures" / f"SKY{episode}.png"
        if png.exists():
            r, g, b = png_top_colour(png)
            sky[f"SKY{episode}"] = {"R": r, "G": g, "B": b, "A": 1.0}
    pars = {k: int(v) for k, v in (names.get("par_times") or {}).items() if isinstance(v, (int, float)) and v > 0}
    panels = {}
    for png in sorted((assets / "textures").glob("*.png")):
        colour = panel_colour(png)
        if colour is not None:
            panels[png.stem] = {"R": colour[0], "G": colour[1], "B": colour[2], "A": 1.0}
    values = {
        "maps": manifest["maps"],
        "map_names": {k: str(v) for k, v in (names.get("map_names") or {}).items()},
        "par_times": pars,
        "sky_top": sky,
        "panel_colours": panels,
        "source_sha256": manifest["source_sha256"],
    }
    file = out / "manifest.json"
    file.write_text(json.dumps(values), encoding="utf-8")
    jobs.append({"folder": f"/Game/{content}/bp", "name": "manifest",
                 "class": "/Game/DoomBP/ManifestData.ManifestData_C", "values": str(file)})
    only = [a for a in argv if a[:1] == "E" and len(a) == 4]
    for marker in ([] if "--manifest" in argv else only or manifest["maps"]):
        data = json.loads((assets / f"{marker}.json").read_text(encoding="utf-8"))
        file = out / f"{marker}.json"
        file.write_text(json.dumps(shape_map(data)), encoding="utf-8")
        jobs.append({"folder": f"/Game/{content}/bp", "name": marker,
                     "class": "/Game/DoomBP/MapData.MapData_C", "values": str(file), "structs": MAP_STRUCTS})
    client = Client()
    # During Play-In-Editor `does_asset_exist` misses the assets already baked, and creating them again fails.
    client.python(STOP_PLAY)
    for start in range(0, len(jobs), 4):
        batch = out / "jobs.json"
        batch.write_text(json.dumps(jobs[start : start + 4]), encoding="utf-8")
        print(client.python(f"FILE = {str(batch)!r}\n" + EDITOR))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
