"""Compare the Python and the Blueprint runs: the functions one by one, then whole frames.

    python bench/compare.py [--save]

Reads Saved/bench/python.json, blueprint.json (the Blueprints in the editor) and, when it is there,
blueprint-cooked.json (the Blueprints in a packaged game, bench/run_cooked.py). Prints the report and writes
Saved/bench/report.md; `--save` also keeps a dated copy in bench/results.

Per function, times are per call, net of the loop that drives the call (each benchmark names its baseline loop
in bench/benches.json). A checksum that differs from Python's means the two implementations disagree: the row is
flagged and the comparison fails, for the editor and the cooked Blueprints alike. The frame comparison fails the
same way when the scene ends differently on two sides.
"""

from __future__ import annotations

import datetime
import json
import platform
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "Saved" / "bench"
PARTS = ("game mode tick", "monster ticks", "other actors' ticks", "marine tick")
RESULT_FIELDS = ("kills", "monsters awake", "dead", "monster health", "objects", "generator state",
                 "monster positions", "game clock")


def per_call(result: dict, name: str) -> float:
    return result[name]["seconds"] / result[name]["count"]


def same(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def net(result: dict, name: str, base: str) -> float:
    """Seconds per call, net of the base loop."""
    seconds = per_call(result, name)
    return max(seconds - per_call(result, base), 1e-12) if base else seconds


def micro_rows(spec: dict, python: dict, sides: list[dict]) -> list[tuple]:
    """Per benchmark: the job, microseconds per call on Python and on each Blueprint side (None where that side
    did not run it), and the sides whose checksum differs from Python's."""
    rows = []
    for job in spec["benches"]:
        name, base = job["name"], job["base"]
        if name not in python or name not in sides[0]:
            continue
        times = [net(python, name, base) * 1e6]
        wrong = []
        for index, side in enumerate(sides):
            if name not in side:
                times.append(None)
                continue
            times.append(net(side, name, base) * 1e6)
            if not same(python[name]["checksum"], side[name]["checksum"]):
                wrong.append(index)
        rows.append((job, times, wrong))
    return rows


def number(us: float | None) -> str:
    if us is None:
        return "-"
    return f"{us:,.3f}" if us < 100 else f"{us:,.1f}" if us < 10000 else f"{us:,.0f}"


def ratio(a: float | None, b: float | None) -> str:
    return "-" if a is None or b is None or b <= 0 else f"{a / b:,.1f}x"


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


def frame_section(spec: dict, python: dict, sides: list[tuple[str, dict]]) -> tuple[list[str], bool]:
    frame = spec["frame"]
    py_runs = python["_frame"]["runs"]
    side_runs = [(label, side["_frame"]["runs"]) for label, side in sides]
    counts = ", ".join(f"{len(runs)} {label}" for label, runs in side_runs)
    lines = [
        "## Whole frames",
        "",
        f"Freedoom {spec['map']}, skill 3, generator seed {frame['seed']}; every monster awake and hunting, the marine "
        f"standing at its start in god mode. {frame['frames']} frames of {frame['dt'] * 1e3:.3f} ms of game time each "
        f"(the engine steps by the same fixed time), after {frame['settle']} frames in which the engine runs while "
        f"the game's title menu holds it (the things settle on their floors). Runs: {len(py_runs)} Python, {counts}; "
        "each from a fresh load of the level.",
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
    py_parts = [run_parts(run) for run in py_runs]
    parts_of = [[run_parts(run) for run in runs] for _, runs in side_runs]
    header = "| Part | Python (ms) | " + " | ".join(f"Blueprint {label} (ms)" for label, _ in side_runs)
    header += " | " + " | ".join(f"{label.capitalize()} / Python" for label, _ in side_runs)
    if len(side_runs) == 2:
        header += f" | {side_runs[0][0].capitalize()} / {side_runs[1][0]}"
    lines += [header + " |", "| --- |" + " ---: |" * (header.count("|") - 1)]
    for index, part in enumerate((*PARTS, "**total**")):
        py = statistics.median(p[index] for p in py_parts)
        medians = [statistics.median(p[index] for p in parts) for parts in parts_of]
        cells = [spread([p[index] for p in py_parts])]
        cells += [spread([p[index] for p in parts]) for parts in parts_of]
        cells += [ratio(m, py) for m in medians]
        if len(medians) == 2:
            cells.append(ratio(medians[0], medians[1]))
        lines.append(f"| {part} | " + " | ".join(cells) + " |")
    unported = [run["unported"] / len(run["steps"]) * 1e3 for run in py_runs]
    mode_only = [parts[0] - extra for parts, extra in zip(py_parts, unported, strict=True)]
    lines += [
        "",
        f"The Python game mode's tick does work the port does not have yet: it mirrors the level into the replicated "
        f"game state (`publish`), encodes the player state for replication (`sync`) and updates the "
        f"invulnerability tint (`update_view`). Those took {spread(unported)} ms per frame of the Python figure "
        f"above; the Python game mode's tick without them is {spread(mode_only)} ms per frame.",
        "",
    ]

    def ticked(runs: list[dict]) -> str:
        return spread([sum(step[4] for step in run["steps"]) / len(run["steps"]) for run in runs])

    lines.append("Other actors ticked per frame on average: Python " + ticked(py_runs) + "".join(
        f", Blueprint {label} {ticked(runs)}" for label, runs in side_runs) + ".")
    lines.append("")
    # The scene's outcome: each side's runs must agree with each other and with Python's.
    ok = True
    lines += ["How the scene ended (the last run of each side):", "",
              "| | " + " | ".join(RESULT_FIELDS) + " |", "| --- |" + " ---: |" * len(RESULT_FIELDS)]
    for label, runs in (("Python", py_runs), *((f"Blueprint {label}", runs) for label, runs in side_runs)):
        lines.append(f"| {label} | " + " | ".join(f"{v:g}" for v in runs[-1]["result"]) + " |")
        if any(run["result"] != runs[0]["result"] for run in runs):
            ok = False
            lines.append(f"\n**The {label} runs ended differently from each other.**\n")
    lines.append("")
    for label, runs in side_runs:
        if not all(same(a, b) for a, b in zip(py_runs[-1]["result"], runs[-1]["result"], strict=True)):
            ok = False
            lines.append(f"**Python and Blueprint {label} ended the scene differently.**")
        else:
            lines.append(f"Python and Blueprint {label} ended the scene in the same state, in every run.")
    # Where the monsters are: at the end of each run, and after every frame when the sides were traced.
    lines.append("")
    for label, runs in side_runs:
        end = max(apart(py["where"], bp["where"]) for py in py_runs for bp in runs)
        lines.append(f"Monster positions at the end, Python against Blueprint {label}: the same monster is at most "
                     f"{end:.3f} map units apart between any run of one side and any run of the other.")
    if len(side_runs) == 2:
        (a_label, a_runs), (b_label, b_runs) = side_runs
        end = max(apart(a["where"], b["where"]) for a in a_runs for b in b_runs)
        lines.append(f"Blueprint {a_label} against Blueprint {b_label}: at most {end:.3f} map units.")
    for label, runs in side_runs:
        if not all("trace" in run for run in py_runs + runs):
            continue

        def traced(a: dict, b: dict) -> float:
            return max(apart(p, q) for p, q in zip(a["trace"], b["trace"], strict=True))

        within = max(traced(a, b) for group in (py_runs, runs) for a in group for b in group)
        closest = [min(traced(py, bp) for bp in runs) for py in py_runs]
        exact = sum(1 for distance in closest if distance < 0.002)
        lines.append(
            f"After every frame (traced, Blueprint {label}): runs of the same side differ by up to {within:.3f} map "
            f"units (the engine keeps some state from one run to the next); {exact} of the {len(py_runs)} Python "
            f"runs have a Blueprint run that matches them at every frame to within 0.002 map units, and every Python "
            f"run is within {max(closest):.3f} map units of some Blueprint run.")
    lines.append("")
    for label, runs in (("Python", py_runs), *((f"Blueprint {label}", runs) for label, runs in side_runs)):
        gaps = sorted({g for run in runs for g in run["gaps"]})
        deltas = sorted({d for run in runs for d in run.get("deltas", [])})
        lines.append(f"- {label}: engine frames between two timed frames {gaps} (1 is one frame each)"
                     + (f"; world delta {deltas}" if deltas else "") + ".")
    lines.append("")
    return lines, ok


def main(argv: list[str]) -> int:
    spec = json.loads((REPO / "bench" / "benches.json").read_text(encoding="utf-8"))
    python = json.loads((OUT / "python.json").read_text(encoding="utf-8"))
    python = python.get("value", python)
    editor = json.loads((OUT / "blueprint.json").read_text(encoding="utf-8"))
    cooked_file = OUT / "blueprint-cooked.json"
    cooked = json.loads(cooked_file.read_text(encoding="utf-8")) if cooked_file.exists() else None
    sides: list[tuple[str, dict]] = [("editor", editor)] + ([("cooked", cooked)] if cooked else [])
    rows = micro_rows(spec, python, [side for _, side in sides])
    today = datetime.date.today().isoformat()
    lines = [
        f"# Blueprint against Python: {today}",
        "",
        "## Conditions",
        "",
        f"- Engine {python.get('_engine', '?')} (Python side), {editor.get('_engine', '?')} (Blueprint editor side)"
        + (f", {cooked.get('_engine', '?')} (Blueprint cooked side)" if cooked else "")
        + f", the launcher build, on one machine ({platform.processor() or '?'}, {platform.platform()}).",
        f"- Python: {python.get('_python', '?').split()[0]}, "
        f"{'compiled' if python.get('_compiled') else 'interpreted'}, the unmodified Python game (unrealpy-freedoom) "
        "run by `UnrealEditor-Cmd.exe` in `-game -nullrhi`, the engine stepping by a fixed 1/60 s. Its random "
        "numbers come from the Blueprint game's generator (installed by the benchmark), seeded the same. Lit mode "
        f"supported: {python.get('_lighting_supported', '?')} (when it is, the Python game also computes normals "
        "for every mesh section; the port never does).",
        "- Blueprint editor: the Blueprints are **uncooked and run by the Blueprint virtual machine of the editor**, "
        "in a Play-In-Editor session of a headless editor (`UnrealEditor-Cmd.exe -nullrhi`), driven by editor "
        "Python (`bench/blueprint_bench.py`). The editor compiles Blueprints with debugging data (tracepoints "
        "in the bytecode).",
    ]
    if cooked:
        lines.append(
            "- Blueprint cooked: the same Blueprints, **cooked and packaged** (`RunUAT BuildCookRun -cook -stage -pak "
            "-clientconfig=Development`, Win64), run by the packaged game (the engine's precompiled Development "
            "`UnrealGame.exe`) without a renderer, the engine stepping by a fixed 1/60 s; the cook compiles "
            "Blueprints without debugging data. A Blueprint game mode (`BenchGame`, `Blueprints/doom/benchrun.py`) "
            "drives the same benchmark functions as the editor side, frame by frame (`bench/run_cooked.py`). Still "
            "the Blueprint virtual machine: there is no nativization in UE 5.")
    lines += [
        f"- Map: Freedoom {spec['map']}; the second half of the functions run on that map loaded again at skill 3 "
        f"with generator seed {spec['seed']}. Each time is the best of three runs of `count` calls, per call, net of "
        "the loop named as its base.",
        f"- Command lines: Python `{python.get('_command_line', '?').strip()}`; Blueprint editor "
        f"`{editor.get('_command_line', '?').strip()}`"
        + (f"; Blueprint cooked `{cooked.get('_command_line', '?').strip()}`" if cooked else "") + ".",
        "",
        "## Function by function",
        "",
    ]
    if cooked:
        header = ("| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python "
                  "| Cooked / Python | Editor / cooked | Same result |")
    else:
        header = "| Function | Calls | Base | Python (us) | Blueprint (us) | Blueprint / Python | Same result |"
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
            if cooked:
                cells.append(ratio(times[1], times[2]))
            verdict = "yes" if not wrong else "**NO** (" + ", ".join(sides[i][0] for i in wrong) + ")"
            lines.append(f"| `{job['name']}`{mark} | {job['count']:,} | {base} | " + " | ".join(cells)
                         + f" | {verdict} |")
        lines.append("")
    if notes:
        lines += ["Notes:", "", *notes, ""]
    ok = all(not row[2] for row in rows)
    if "_frame" in python and all("_frame" in side for _, side in sides):
        frame_lines, frame_ok = frame_section(spec, python, sides)
        lines += frame_lines
        ok = ok and frame_ok
    text = "\n".join(lines)
    print(text)
    (OUT / "report.md").write_text(text + "\n", encoding="utf-8")
    if "--save" in argv:
        kind = "cooked" if cooked else "editor"
        (REPO / "bench" / "results" / f"{today}-game-{kind}.md").write_text(text + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
