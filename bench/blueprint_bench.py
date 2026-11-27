"""Run the benchmarks of the Blueprint game in a Play-In-Editor session of the running editor.

    python bench/blueprint_bench.py [--micro | --frames] [--trace] [name ...]

Writes Saved/bench/blueprint.json: per benchmark the seconds of `count` calls (best of three) and a checksum,
and under `_frame` the frame comparison (see `frame` in bench/benches.json). Names, `--micro` or `--frames`
merge their part into the file already there (a benchmark that changes the level, such as `think`, gives
another checksum when the ones before it did not run). `--trace` keeps the monsters' positions after every frame.

The frame comparison needs an editor that steps by a fixed 1/30 s, as every side does (a Shipping game takes no -FPS, so its fixed step stays the engine's 1/30 s):
    python tools/ue_mcp.py start -nullrhi -UseFixedTimeStep -FPS=30
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
from ue_mcp import Client, McpError  # noqa: E402

PRELUDE = '''
import json
settings = unreal.get_default_object(unreal.GameMapsSettings)
settings.set_editor_property("game_instance_class", unreal.SoftClassPath("/Game/DoomBP/DoomGlobals.DoomGlobals_C"))
# A single-player session, whatever tests/net.py or the editor's own settings left (a network game never pauses
# for its menus, and the frame comparison relies on the title menu holding the game).
# UE 5.8's editor Python has no type for the play settings: the engine's JSON reader sets them.
if not unreal.ToolsetLibrary.set_object_properties(
        unreal.find_object(None, "/Script/UnrealEd.Default__LevelEditorPlaySettings"),
        '{"PlayNetMode": "PIE_Standalone", "PlayNumberOfClients": 1}'):
    raise RuntimeError("could not set the play settings")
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
for _ in range(1200):
    modes = unreal.GameplayStatics.get_all_actors_of_class(world, cls)
    if modes and modes[0].get_editor_property("loaded_map"):
        break
    await asyncio.sleep(0.05)
lib = unreal.get_default_object(unreal.load_object(None, "/Game/DoomBP/bench.bench_C"))
mode = modes[0] if modes else lib.call_method("make_mode", args=(world,))
out = {}


async def frames(n):
    """Wait for n more engine frames."""
    target = unreal.SystemLibrary.get_frame_count() + n
    while unreal.SystemLibrary.get_frame_count() < target:
        await asyncio.sleep(0)
'''

MICRO = '''
if SETUP:
    out["setup"] = {"seconds": lib.call_method("setup", args=(mode, MAP, world)), "count": 1, "checksum": 0}
    out["_engine"] = str(unreal.SystemLibrary.get_engine_version())
    out["_command_line"] = str(unreal.SystemLibrary.get_command_line())
for job in JOBS:
    if job.get("prepare"):
        lib.call_method("prepare_" + job["prepare"], args=(mode, SEED, world))
        await frames(30)  # the things drop onto their floors
    best, checksum = None, None
    for _ in range(3):
        seconds, checksum = lib.call_method("bench_" + job["name"], args=(mode, job["count"], world))
        best = seconds if best is None else min(best, seconds)
        await asyncio.sleep(0)
    out[job["name"]] = {"seconds": best, "count": job["count"], "checksum": checksum}
json.dumps(out)
'''

FRAMES = '''
def positions():
    """Every monster's map position, to a thousandth of a unit."""
    found = []
    for enemy in mode.get_editor_property("enemies"):
        p = enemy.get_actor_location()
        found.append([round(p.x / 2.0, 3), round(-p.y / 2.0, 3)])
    return found


lib.call_method("frame_setup", args=(mode, FRAME["seed"], world))
await frames(FRAME["settle"])
lib.call_method("frame_begin", args=(mode, world))
steps, gaps, deltas, trace = [], [], [], []
last = unreal.SystemLibrary.get_frame_count()
for _ in range(FRAME["frames"]):
    while unreal.SystemLibrary.get_frame_count() == last:
        await asyncio.sleep(0)
    now = unreal.SystemLibrary.get_frame_count()
    gaps.append(now - last)
    last = now
    deltas.append(unreal.GameplayStatics.get_world_delta_seconds(world))
    steps.append(list(lib.call_method("frame_step", args=(mode, FRAME["dt"], world))))
    if TRACE:
        trace.append(positions())
result = list(lib.call_method("frame_result", args=(mode, world)))
run = {"steps": steps, "gaps": gaps, "deltas": [min(deltas), max(deltas)], "result": result, "where": positions()}
if TRACE:
    run["trace"] = trace
lib.call_method("frame_end", args=(mode, world))
json.dumps(run)
'''


def run(client: Client, header: str, body: str) -> dict:
    for attempt in range(30):
        try:
            text = client.python(header + PRELUDE + body)
            break
        except McpError as exc:
            # A freshly started editor runs a slow task for a minute or so; nothing ran.
            if "slow task" not in str(exc) or attempt == 29:
                raise
            time.sleep(10)
    return json.loads(text) if isinstance(text, str) else text


def main(argv: list[str]) -> int:
    spec = json.loads((REPO / "bench" / "benches.json").read_text(encoding="utf-8"))
    names = [a for a in argv if not a.startswith("--")]
    parts = [part for part in ("micro", "frames") if f"--{part}" in argv] or (["micro"] if names else ["micro", "frames"])
    client = Client(timeout=3600)
    out = REPO / "Saved" / "bench"
    out.mkdir(parents=True, exist_ok=True)
    target = out / "blueprint.json"
    merged = json.loads(target.read_text()) if target.exists() and (names or len(parts) < 2) else {}
    if "micro" in parts:
        # A benchmark runs on the scene its latest `prepare` above it set up, even when that one is not chosen.
        jobs, scene, prepared = [], "", set()
        for bench in spec["benches"]:
            scene = bench.get("prepare", scene)
            if names and bench["name"] not in names:
                continue
            job = dict(bench)
            job.pop("prepare", None)
            if scene and scene not in prepared:
                job["prepare"] = scene
                prepared.add(scene)
            jobs.append(job)
        first = True
        for job in jobs:  # one call per benchmark: a long script would hold the editor's game thread
            header = f"MAP = {spec['map']!r}\nSEED = {spec['seed']!r}\nSETUP = {first!r}\nJOBS = {[job]!r}\n"
            merged.update(run(client, header, MICRO))
            first = False
            entry = merged[job["name"]]
            print(f"{job['name']:18} {entry['seconds'] / entry['count'] * 1e6:14.3f} us/call  checksum {entry['checksum']}")
    if "frames" in parts:
        frame = spec["frame"]
        runs = []
        for index in range(frame["runs"]):  # one call per run
            header = f"MAP = {spec['map']!r}\nFRAME = {frame!r}\nTRACE = {'--trace' in argv!r}\n"
            result = run(client, header, FRAMES)
            runs.append(result)
            total = sum(sum(step[:4]) for step in result["steps"]) / len(result["steps"])
            print(f"frame run {index + 1}: {total * 1e3:.3f} ms/frame, frame gaps {sorted(set(result['gaps']))}, "
                  f"world delta {result['deltas']}, result {result['result']}")
            if result["deltas"][0] != result["deltas"][1]:
                print("  the editor does not step by a fixed time: start it with -UseFixedTimeStep -FPS=30")
        merged["_frame"] = {"runs": runs}
    target.write_text(json.dumps(merged, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
