"""Compare the runs of every side: the functions one by one, then whole frames.

    python bench/compare.py [--save] [--all]

The sides, each read from Saved/bench when its file is there:

| Side | File | Made by |
| --- | --- | --- |
| UnrealPy | python-shipping.json | bench/run_packaged_python.py (Shipping package, game modules as bytecode) |
| UnrealPy Native | python-native.json | bench/run_packaged_python.py --native (game modules compiled with Cython) |
| UnrealPy Native, typed | python-typed.json | bench/run_packaged_python.py --typed (all compiled, annotations typed) |
| Blueprints | blueprint-shipping.json | bench/run_cooked.py --shipping (Shipping package) |

With `--all`, also the sides that are not Shipping builds: the Blueprints in the editor (blueprint.json,
bench/blueprint_bench.py), the Python game in the editor's executable (python.json, bench/run_python.py) and the
Blueprints in a Development package (blueprint-cooked.json, bench/run_cooked.py). The first side found is
the reference. Prints the report and writes Saved/bench/report.md; `--save` also keeps a dated copy in
bench/results.

Per function, times are per call, net of the loop that drives the call (each benchmark names its baseline loop
in bench/benches.json). A checksum that differs from the reference's means two implementations disagree: the
row is flagged and the comparison fails. The frame comparison fails the same way when the scene ends differently
on two sides.
"""

from __future__ import annotations

import datetime
import json
import re
import statistics
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "Saved" / "bench"
MEMORY_TYPES = {26: "DDR4", 34: "DDR5"}  # Win32_PhysicalMemory.SMBIOSMemoryType
PARTS = ("game mode tick", "monster ticks", "other actors' ticks", "marine tick")
RESULT_FIELDS = ("kills", "monsters awake", "dead", "monster health", "objects", "generator state",
                 "monster positions", "game clock")
POSITIONS = RESULT_FIELDS.index("monster positions")
# The engine moves the monsters (character movement and its collisions), and at a step of 1/30 s it does not
# repeat itself exactly from one run to the next, on any side; the game's own state must match exactly.
POSITION_TOLERANCE = 16.0  # map units


@dataclass
class Side:
    label: str
    file: str
    how: str
    data: dict | None = None


SIDES = [
    Side("UnrealPy", "python-shipping.json",
         "the Python game (unrealpy-freedoom, unmodified) packaged in **Shipping** with UnrealPy's defaults: its "
         "modules ship as bytecode, UnrealPy's own `ue` package is compiled with Cython. A copy of the project "
         "carries the benchmarks as its StartupModule (`bench/run_packaged_python.py`)."),
    Side("UnrealPy Native", "python-native.json",
         "the same Shipping package with the game's modules (and the benchmarks) compiled with Cython, UnrealPy's "
         "**Native Modules** (`bench/run_packaged_python.py --native`)."),
    Side("UnrealPy Native, typed", "python-typed.json",
         "the same Shipping package with everything UnrealPy can compile compiled with Cython's annotation typing "
         "(**Native Annotation Typing**): the game's modules, the benchmarks, UnrealPy's `ue` package and "
         "`typing_extensions` (`bench/run_packaged_python.py --typed`)."),
    Side("Blueprints", "blueprint-shipping.json",
         "the Blueprints **cooked and packaged in Shipping** (`RunUAT BuildCookRun -clientconfig=Shipping`, the "
         "engine's precompiled `UnrealGame`); a Blueprint actor the game mode spawns (`BenchRunner`, "
         "`Blueprints/doom/benchrun.py`) drives the same functions, frame by frame (`bench/run_cooked.py --shipping`). It is the Blueprint "
         "virtual machine: UE 5 has no nativization."),
]
EARLIER = [
    Side("Blueprints in the editor", "blueprint.json",
         "the same Blueprints **uncooked, in the editor's Blueprint virtual machine**, in a Play-In-Editor session "
         "of a headless editor, driven by editor Python (`bench/blueprint_bench.py`). The editor compiles "
         "Blueprints with debugging data (tracepoints in the bytecode)."),
    Side("UnrealPy, editor executable", "python.json",
         "the Python game run by `UnrealEditor-Cmd.exe -game`, uncooked, its modules as source (`bench/run_python.py`)."),
    Side("Blueprints, Development package", "blueprint-cooked.json",
         "the Blueprints cooked and packaged in Development (`bench/run_cooked.py`)."),
]


def plain(name: str) -> str:
    """A hardware name without its (R) and (TM) marks."""
    return " ".join(re.sub(r"\((R|TM)\)", "", name).split())


def machine() -> str:
    """The CPU and RAM of this machine, the one that takes the timings (Windows). No GPU takes part: the runs
    draw nothing (`-nullrhi`)."""
    query = (
        "$c = Get-CimInstance Win32_Processor | Select-Object -First 1 Name, NumberOfCores, NumberOfLogicalProcessors; "
        "$m = @(Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity, ConfiguredClockSpeed, SMBIOSMemoryType); "
        "@{cpu = $c; memory = $m} | ConvertTo-Json -Depth 3 -Compress"
    )
    try:
        found = json.loads(subprocess.run(["powershell", "-NoProfile", "-Command", query], check=True,
                                          capture_output=True, text=True).stdout)
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError):
        return "unknown"
    cpu = found["cpu"]
    name = plain(cpu["Name"])
    memory = found["memory"]
    gigabytes = round(sum(int(stick["Capacity"]) for stick in memory) / 2**30)
    kind = MEMORY_TYPES.get(memory[0]["SMBIOSMemoryType"], "")
    speed = memory[0]["ConfiguredClockSpeed"]
    ram = f"{gigabytes} GB {kind}-{speed}" if kind else f"{gigabytes} GB at {speed} MT/s"
    return f"{name} ({cpu['NumberOfCores']} cores, {cpu['NumberOfLogicalProcessors']} threads), {ram} RAM"


def load(sides: list[Side]) -> list[Side]:
    found = []
    for side in sides:
        path = OUT / side.file
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            side.data = data.get("value", data)
            found.append(side)
    return found


def per_call(result: dict, name: str) -> float:
    return result[name]["seconds"] / result[name]["count"]


def same(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def net(result: dict, name: str, base: str) -> float:
    """Seconds per call, net of the base loop."""
    seconds = per_call(result, name)
    return max(seconds - per_call(result, base), 1e-12) if base else seconds


def micro_rows(spec: dict, sides: list[Side]) -> list[tuple]:
    """Per benchmark: the job, microseconds per call on each side (None where that side did not run it), and the
    sides whose checksum differs from the reference's."""
    reference = sides[0].data
    rows = []
    for job in spec["benches"]:
        name, base = job["name"], job["base"]
        if name not in reference:
            continue
        times: list[float | None] = []
        wrong = []
        for side in sides:
            if name not in side.data:
                times.append(None)
                continue
            times.append(net(side.data, name, base) * 1e6)
            if not same(reference[name]["checksum"], side.data[name]["checksum"]):
                wrong.append(side.label)
        rows.append((job, times, wrong))
    return rows


def number(us: float | None) -> str:
    if us is None:
        return "-"
    return f"{us:,.3f}" if us < 100 else f"{us:,.1f}" if us < 10000 else f"{us:,.0f}"


def ratio(a: float | None, b: float | None) -> str:
    return "-" if a is None or b is None or b <= 0 else f"{a / b:,.2f}x"


def apart(a: list[list[float]], b: list[list[float]]) -> float:
    """The largest distance between the same monster in two lists of positions."""
    return max(((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2) ** 0.5 for p, q in zip(a, b, strict=True))


def run_parts(run: dict) -> list[float]:
    """Mean milliseconds per frame of each part, and of their total."""
    steps = run["steps"]
    means = [sum(step[i] for step in steps) / len(steps) * 1e3 for i in range(4)]
    return [*means, sum(means)]


def spread(values: list[float]) -> str:
    return f"{statistics.median(values):.3f} ({min(values):.3f} to {max(values):.3f})"


def logic(result: list[float]) -> list[float]:
    """The scene's outcome without the monsters' positions, which the engine decides."""
    return result[:POSITIONS] + result[POSITIONS + 1:]


def frame_section(spec: dict, sides: list[Side]) -> tuple[list[str], bool]:
    frame = spec["frame"]
    runs_of = [(side.label, side.data["_frame"]["runs"]) for side in sides]
    counts = ", ".join(f"{len(runs)} {label}" for label, runs in runs_of)
    reference_label, reference_runs = runs_of[0]
    lines = [
        "## Whole frames",
        "",
        f"Freedoom {spec['map']}, skill 3, generator seed {frame['seed']}; every monster awake and hunting, the marine "
        f"standing at its start in god mode. {frame['frames']} frames of {frame['dt'] * 1e3:.3f} ms of game time each "
        f"(the engine steps by the same fixed time), after {frame['settle']} frames in which the engine runs while "
        f"the game's title menu holds it (the things settle on their floors). Runs: {counts}; each from a fresh "
        "load of the level.",
        "",
        "What is timed, the same way on every side: the engine is paused, so that no actor of the game ticks by "
        "itself, and the benchmark calls in each frame the game mode's `tick`, then the `tick` of every monster, "
        "then that of every other object of the level whose tick is enabled (items, barrels, effects, missiles; "
        "one with a tick interval only when it is due), then the marine's. Only the character movement of the "
        "monsters and the marine keeps ticking on its own (`SetTickableWhenPaused`), as engine work outside the "
        "timing. Not included: the engine's frame (movement, physics, rendering), the player controller (it ticks "
        "while paused, and returns at once: input is off), the HUD and the player state. The other actors' time "
        "is the sum of their tick calls; the monsters', the game mode's and the marine's are timed around their "
        "loops.",
        "",
        "Milliseconds per frame, the median of the runs' means (lowest to highest run in brackets):",
        "",
    ]
    parts_of = [[run_parts(run) for run in runs] for _, runs in runs_of]
    header = "| Part | " + " | ".join(f"{label} (ms)" for label, _ in runs_of)
    header += "".join(f" | {label} / {reference_label}" for label, _ in runs_of[1:])
    lines += [header + " |", "| --- |" + " ---: |" * (header.count("|") - 1)]
    for index, part in enumerate((*PARTS, "**total**")):
        medians = [statistics.median(p[index] for p in parts) for parts in parts_of]
        cells = [spread([p[index] for p in parts]) for parts in parts_of]
        cells += [ratio(m, medians[0]) for m in medians[1:]]
        lines.append(f"| {part} | " + " | ".join(cells) + " |")
    lines.append("")

    def ticked(runs: list[dict]) -> str:
        return spread([sum(step[4] for step in run["steps"]) / len(run["steps"]) for run in runs])

    lines.append("Other actors ticked per frame on average: "
                 + ", ".join(f"{label} {ticked(runs)}" for label, runs in runs_of) + ".")
    lines.append("")
    # The scene's outcome: the game's state must be the same in every run of every side; the monsters'
    # positions, which the engine decides, within POSITION_TOLERANCE.
    ok = True
    lines += ["How the scene ended (the last run of each side):", "",
              "| | " + " | ".join(RESULT_FIELDS) + " |", "| --- |" + " ---: |" * len(RESULT_FIELDS)]
    for label, runs in runs_of:
        lines.append(f"| {label} | " + " | ".join(f"{v:g}" for v in runs[-1]["result"]) + " |")
    lines.append("")
    for label, runs in runs_of:
        if any(logic(run["result"]) != logic(runs[0]["result"]) for run in runs):
            ok = False
            lines.append(f"**The {label} runs ended the game differently from each other.**")
    for label, runs in runs_of[1:]:
        if not all(same(a, b) for a, b in zip(logic(reference_runs[-1]["result"]), logic(runs[-1]["result"]),
                                                 strict=True)):
            ok = False
            lines.append(f"**{reference_label} and {label} ended the game differently.**")
        else:
            lines.append(f"{reference_label} and {label} ended the game in the same state in every run: kills, "
                         "monsters awake and dead, their health, the objects, the generator's state, the clock.")
    lines.append("")
    lines.append(f"Monster positions at the end (the engine moves the monsters; allowed {POSITION_TOLERANCE:g} map "
                 "units):")
    lines.append("")
    for index, (label, runs) in enumerate(runs_of):
        within = max(apart(a["where"], b["where"]) for a in runs for b in runs)
        lines.append(f"- {label}, its own runs: the same monster at most {within:.3f} map units apart.")
        if within > POSITION_TOLERANCE:
            ok = False
        for other, other_runs in runs_of[index + 1:]:
            end = max(apart(a["where"], b["where"]) for a in runs for b in other_runs)
            lines.append(f"- {label} against {other}: at most {end:.3f} map units apart.")
            if end > POSITION_TOLERANCE:
                ok = False
    lines.append("")
    for label, runs in runs_of:
        gaps = sorted({g for run in runs for g in run["gaps"]})
        deltas = sorted({d for run in runs for d in run.get("deltas", [])})
        lines.append(f"- {label}: engine frames between two timed frames {gaps} (1 is one frame each)"
                     + (f"; world delta {deltas}" if deltas else "") + ".")
    lines.append("")
    return lines, ok


def main(argv: list[str]) -> int:
    spec = json.loads((REPO / "bench" / "benches.json").read_text(encoding="utf-8"))
    sides = load(SIDES + (EARLIER if "--all" in argv else []))
    if len(sides) < 2:
        print("fewer than two sides in Saved/bench: nothing to compare")
        return 1
    reference = sides[0]
    rows = micro_rows(spec, sides)
    today = datetime.date.today().isoformat()
    first = sides[0].data
    lines = [
        f"# UnrealPy against Blueprints: {today}",
        "",
        "## Conditions",
        "",
        f"- Machine: {machine()}.",
        f"- Engine {first.get('_engine', '?')}, the launcher build, on that one machine, without a renderer "
        "(`-nullrhi`), the engine stepping by a fixed 1/30 s "
        "(`-UseFixedTimeStep`, and `-FPS=30` outside Shipping: a Shipping game takes no -FPS, so its fixed step stays the engine's 1/30 s). Every side runs alone on an otherwise idle machine.",
    ]
    for side in sides:
        extra = ""
        if "_python" in side.data:
            extra = (f" Python {side.data['_python'].split()[0]}; the game's modules loaded from "
                     f"`{Path(side.data.get('_loaded_from', '?')).name}` (compiled: {side.data.get('_compiled')}).")
        lines.append(f"- {side.label}: {side.how}{extra}")
    lines += [
        "- The Python game draws its random numbers from the Blueprint game's generator (installed by the "
        "benchmark), seeded the same, so every side computes the same thing.",
        f"- Map: Freedoom {spec['map']}; the second half of the functions run on that map loaded again at skill 3 "
        f"with generator seed {spec['seed']}. Each time is the best of three runs of `count` calls, per call, net of "
        "the loop named as its base.",
        "",
        "## Function by function",
        "",
        f"Microseconds per call; the ratios are each side's time over {reference.label}'s (below 1, faster).",
        "",
    ]
    header = ("| Function | Calls | Base | " + " | ".join(f"{side.label} (us)" for side in sides)
              + "".join(f" | {side.label} / {reference.label}" for side in sides[1:]) + " | Same result |")
    rule = "| --- | ---: | --- |" + " ---: |" * (header.count("|") - 5) + " --- |"
    notes: list[str] = []
    for group in spec["groups"]:
        members = [row for row in rows if row[0]["group"] == group]
        if not members:
            continue
        lines += [f"### {group}", "", header, rule]
        for job, times, wrong in members:
            mark = ""
            if job.get("note"):
                notes.append(f"{len(notes) + 1}. `{job['name']}`: {job['note']}.")
                mark = f" [{len(notes)}]"
            base = f"`{job['base']}`" if job["base"] else ""
            cells = [number(t) for t in times] + [ratio(t, times[0]) for t in times[1:]]
            verdict = "yes" if not wrong else "**NO** (" + ", ".join(wrong) + ")"
            lines.append(f"| `{job['name']}`{mark} | {job['count']:,} | {base} | " + " | ".join(cells)
                         + f" | {verdict} |")
        lines.append("")
    if notes:
        lines += ["Notes:", "", *notes, ""]
    ok = all(not row[2] for row in rows)
    framed = [side for side in sides if "_frame" in side.data]
    if len(framed) >= 2 and framed[0] is reference:
        frame_lines, frame_ok = frame_section(spec, framed)
        lines += frame_lines
        ok = ok and frame_ok
    text = "\n".join(lines)
    print(text)
    (OUT / "report.md").write_text(text + "\n", encoding="utf-8")
    if "--save" in argv:
        (REPO / "bench" / "results" / f"{today}-shipping.md").write_text(text + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
