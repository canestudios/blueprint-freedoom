"""Compare the Python and the Blueprint runs: the functions one by one, then whole frames.

    python bench/compare.py [--save]

Prints the report and writes Saved/bench/report.md; `--save` also keeps a dated copy in bench/results.

Per function, times are per call, net of the loop that drives the call (each benchmark names its baseline loop
in bench/benches.json). A checksum that differs means the two implementations disagree: the row is flagged and
the comparison fails. The frame comparison fails the same way when the scene ends differently on the two sides.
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


def micro_rows(spec: dict, python: dict, blueprint: dict) -> list[tuple]:
    rows = []
    for job in spec["benches"]:
        name, base = job["name"], job["base"]
        if name not in python or name not in blueprint:
            continue
        py, bp = per_call(python, name), per_call(blueprint, name)
        if base:
            py, bp = max(py - per_call(python, base), 1e-12), max(bp - per_call(blueprint, base), 1e-12)
        ok = same(python[name]["checksum"], blueprint[name]["checksum"])
        rows.append((job, py * 1e6, bp * 1e6, bp / py, ok))
    return rows


def number(us: float) -> str:
    return f"{us:,.3f}" if us < 100 else f"{us:,.1f}" if us < 10000 else f"{us:,.0f}"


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


def frame_section(spec: dict, python: dict, blueprint: dict) -> tuple[list[str], bool]:
    frame = spec["frame"]
    py_runs, bp_runs = python["_frame"]["runs"], blueprint["_frame"]["runs"]
    py_parts = [run_parts(run) for run in py_runs]
    bp_parts = [run_parts(run) for run in bp_runs]
    lines = [
        "## Whole frames",
        "",
        f"Freedoom {spec['map']}, skill 3, generator seed {frame['seed']}; every monster awake and hunting, the marine "
        f"standing at its start in god mode. {frame['frames']} frames of {frame['dt'] * 1e3:.3f} ms of game time each "
        f"(the engine steps by the same fixed time), after {frame['settle']} frames in which the engine runs while "
        f"the game's title menu holds it (the things settle on their floors). {len(py_runs)} runs on the Python "
        f"side, {len(bp_runs)} on the Blueprint side, each from a fresh load of the level.",
        "",
        "What is timed, the same way on both sides: the engine is paused, so that no actor of the game ticks by "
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
        "| Part | Python (ms) | Blueprint (ms) | Blueprint / Python |",
        "| --- | ---: | ---: | ---: |",
    ]
    for index, part in enumerate((*PARTS, "**total**")):
        py = [p[index] for p in py_parts]
        bp = [p[index] for p in bp_parts]
        ratio = statistics.median(bp) / statistics.median(py) if statistics.median(py) > 0 else float("nan")
        lines.append(f"| {part} | {spread(py)} | {spread(bp)} | {ratio:,.1f}x |")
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
    ticked = [sum(step[4] for step in run["steps"]) / len(run["steps"]) for run in py_runs]
    bp_ticked = [sum(step[4] for step in run["steps"]) / len(run["steps"]) for run in bp_runs]
    lines.append(f"Other actors ticked per frame on average: Python {spread(ticked)}, Blueprint {spread(bp_ticked)}.")
    lines.append("")
    # The scene's outcome: each side's runs must agree with each other and with the other side.
    ok = True
    lines += ["How the scene ended (the last run of each side):", "",
              "| | " + " | ".join(RESULT_FIELDS) + " |", "| --- |" + " ---: |" * len(RESULT_FIELDS)]
    for label, runs in (("Python", py_runs), ("Blueprint", bp_runs)):
        lines.append(f"| {label} | " + " | ".join(f"{v:g}" for v in runs[-1]["result"]) + " |")
        if any(run["result"] != runs[0]["result"] for run in runs):
            ok = False
            lines.append(f"\n**The {label} runs ended differently from each other.**\n")
    if not all(same(a, b) for a, b in zip(py_runs[-1]["result"], bp_runs[-1]["result"], strict=True)):
        ok = False
        lines += ["", "**The two sides ended the scene differently.**"]
    else:
        lines += ["", "Both sides ended the scene in the same state, in every run."]
    # Where the monsters are: at the end of each run, and after every frame when both sides were traced.
    end = max(apart(py["where"], bp["where"]) for py in py_runs for bp in bp_runs)
    lines += ["", f"Monster positions at the end: the same monster is at most {end:.3f} map units apart between any "
              "run of one side and any run of the other."]
    if all("trace" in run for run in py_runs + bp_runs):

        def traced(a: dict, b: dict) -> float:
            return max(apart(p, q) for p, q in zip(a["trace"], b["trace"], strict=True))

        within = max(traced(a, b) for runs in (py_runs, bp_runs) for a in runs for b in runs)
        closest = [min(traced(py, bp) for bp in bp_runs) for py in py_runs]
        exact = sum(1 for distance in closest if distance < 0.002)
        lines.append(
            f"After every frame (traced): runs of the same side differ by up to {within:.3f} map units (the engine "
            f"keeps some state from one run to the next); {exact} of the {len(py_runs)} Python runs have a Blueprint "
            f"run that matches them at every frame to within 0.002 map units, and every Python run is within "
            f"{max(closest):.3f} map units of some Blueprint run.")
    gaps = sorted({g for run in py_runs + bp_runs for g in run["gaps"]})
    deltas = sorted({d for run in bp_runs for d in run.get("deltas", [])})
    lines += ["", f"Engine frames between two timed frames: {gaps} (1 is one frame each); the editor's world "
              f"delta: {deltas}.", ""]
    return lines, ok


def main(argv: list[str]) -> int:
    spec = json.loads((REPO / "bench" / "benches.json").read_text(encoding="utf-8"))
    python = json.loads((OUT / "python.json").read_text(encoding="utf-8"))
    python = python.get("value", python)
    blueprint = json.loads((OUT / "blueprint.json").read_text(encoding="utf-8"))
    rows = micro_rows(spec, python, blueprint)
    today = datetime.date.today().isoformat()
    lines = [
        f"# Blueprint against Python: {today}",
        "",
        "## Conditions",
        "",
        f"- Engine {python.get('_engine', '?')} (Python side), {blueprint.get('_engine', '?')} (Blueprint side), "
        f"the launcher build, both run by `UnrealEditor-Cmd.exe` on one machine ({platform.processor() or '?'}, "
        f"{platform.platform()}).",
        f"- Python: {python.get('_python', '?').split()[0]}, "
        f"{'compiled' if python.get('_compiled') else 'interpreted'}, the unmodified Python game (unrealpy-freedoom) "
        "in `-game -nullrhi`, the engine stepping by a fixed 1/60 s. Its random numbers come from the Blueprint "
        "game's generator (installed by the benchmark), seeded the same. Lit mode supported: "
        f"{python.get('_lighting_supported', '?')} (when it is, the Python game also computes normals for every mesh "
        "section; the port never does).",
        "- Blueprint: the Blueprints are **uncooked and run by the Blueprint virtual machine of the editor**, in a "
        "Play-In-Editor session of a headless editor (`-nullrhi`); not a packaged game, no nativization.",
        f"- Map: Freedoom {spec['map']}; the second half of the functions run on that map loaded again at skill 3 "
        f"with generator seed {spec['seed']}. Each time is the best of three runs of `count` calls, per call, net of "
        "the loop named as its base.",
        f"- Command lines: Python `{python.get('_command_line', '?').strip()}`; Blueprint editor "
        f"`{blueprint.get('_command_line', '?').strip()}`.",
        "",
        "## Function by function",
        "",
    ]
    notes: list[str] = []
    for group in spec["groups"]:
        members = [row for row in rows if row[0]["group"] == group]
        if not members:
            continue
        lines += [f"### {group}", "", "| Function | Calls | Base | Python (us) | Blueprint (us) | Blueprint / Python "
                  "| Same result |", "| --- | ---: | --- | ---: | ---: | ---: | --- |"]
        for job, py, bp, ratio, ok in members:
            mark = ""
            if job.get("note"):
                notes.append(f"{len(notes) + 1}. `{job['name']}`: {job['note']}.")
                mark = f" [{len(notes)}]"
            base = f"`{job['base']}`" if job["base"] else ""
            lines.append(f"| `{job['name']}`{mark} | {job['count']:,} | {base} | {number(py)} | {number(bp)} | "
                         f"{ratio:,.1f}x | {'yes' if ok else '**NO**'} |")
        lines.append("")
    if notes:
        lines += ["Notes:", "", *notes, ""]
    ok = all(row[4] for row in rows)
    if "_frame" in python and "_frame" in blueprint:
        frame_lines, frame_ok = frame_section(spec, python, blueprint)
        lines += frame_lines
        ok = ok and frame_ok
    text = "\n".join(lines)
    print(text)
    (OUT / "report.md").write_text(text + "\n", encoding="utf-8")
    if "--save" in argv:
        (REPO / "bench" / "results" / f"{today}-game-editor.md").write_text(text + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
