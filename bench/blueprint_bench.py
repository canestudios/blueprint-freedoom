"""Run the micro-benchmarks of the Blueprint game in a Play-In-Editor session of the running editor.

    python bench/blueprint_bench.py [name ...]

Writes Saved/bench/blueprint.json: per benchmark the seconds of `count` calls (best of three) and a checksum.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
from ue_mcp import Client  # noqa: E402

EDITOR = '''
import json
settings = unreal.get_default_object(unreal.GameMapsSettings)
settings.set_editor_property("game_instance_class", unreal.SoftClassPath("/Game/DoomBP/DoomGlobals.DoomGlobals_C"))
les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
ues = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
if not les.is_in_play_in_editor():
    les.editor_request_begin_play()
for _ in range(400):
    await asyncio.sleep(0.05)
    if les.is_in_play_in_editor() and ues.get_game_world() is not None:
        break
world = ues.get_game_world()
cls = unreal.load_object(None, "/Game/DoomBP/DoomHangarMode.DoomHangarMode_C")
modes = unreal.GameplayStatics.get_all_actors_of_class(world, cls)
lib = unreal.get_default_object(unreal.load_object(None, "/Game/DoomBP/bench.bench_C"))
mode = modes[0] if modes else lib.call_method("make_mode", args=(world,))
out = {}
if SETUP:
    out["setup"] = {"seconds": lib.call_method("setup", args=(mode, MAP, world)), "count": 1, "checksum": 0}
for job in JOBS:
    best, checksum = None, None
    for _ in range(3):
        seconds, checksum = lib.call_method("bench_" + job["name"], args=(mode, job["count"], world))
        best = seconds if best is None else min(best, seconds)
        await asyncio.sleep(0)
    out[job["name"]] = {"seconds": best, "count": job["count"], "checksum": checksum}
json.dumps(out)
'''


def main(argv: list[str]) -> int:
    spec = json.loads((REPO / "bench" / "benches.json").read_text(encoding="utf-8"))
    jobs = [b for b in spec["benches"] if not argv or b["name"] in argv]
    client = Client(timeout=1800)
    results: dict = {}
    first = True
    for job in jobs:  # one call per benchmark: a long script would hold the editor's game thread
        header = f"MAP = {spec['map']!r}\nSETUP = {first!r}\nJOBS = {[job]!r}\n"
        text = client.python(header + EDITOR)
        results.update(json.loads(text) if isinstance(text, str) else text)
        first = False
        entry = results[job["name"]]
        print(f"{job['name']:18} {entry['seconds'] / entry['count'] * 1e6:12.3f} us/call  checksum {entry['checksum']}")
    out = REPO / "Saved" / "bench"
    out.mkdir(parents=True, exist_ok=True)
    target = out / "blueprint.json"
    merged = json.loads(target.read_text()) if target.exists() and argv else {}
    merged.update(results)
    target.write_text(json.dumps(merged, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
