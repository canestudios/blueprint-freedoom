"""Run the Blueprint benchmarks in a packaged (cooked) Win64 Development build of this project.

    python bench/run_cooked.py [--package | --package-only] [--micro | --frames] [name ...]

Packages the project into Saved/StagedBuilds (RunUAT BuildCookRun: cook, stage, pak; the engine's precompiled
UnrealGame, no C++ is compiled) when there is no package yet, when an asset or a config file is newer than the
package, or with `--package` (`--package-only` stops there). Then starts the packaged game without a renderer, stepping by a fixed 1/60 s, with the
game mode `BenchGame` (Blueprints/doom/benchrun.py), which runs the benchmarks of bench/benches.json as
bench/blueprint_bench.py runs them in the editor and writes its results to the log.

Writes Saved/bench/blueprint-cooked.json in the form of blueprint.json; names, `--micro` or `--frames` merge their
part into the file already there. The game's log is Saved/bench/cooked.log.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ENGINE = Path(os.environ.get("UE_ROOT", r"C:\Program Files\Epic Games\UE_5.9"))
STAGE = REPO / "Saved" / "StagedBuilds"
GAME = STAGE / "Windows" / "BlueprintDoom.exe"
PAK = STAGE / "Windows" / "BlueprintDoom" / "Content" / "Paks" / "BlueprintDoom-Windows.utoc"
OUT = REPO / "Saved" / "bench"
GAME_MODE = "/Game/DoomBP/BenchGame.BenchGame_C"
TAG = "DOOMBENCH "
# What a Blueprint prints when it goes wrong at run time (as in tests/smoke.py).
SCRIPT_ERRORS = re.compile(r"LogScript: (Warning|Error)|LogBlueprint: Error|Accessed None|Runaway loop|Infinite loop")


def stale() -> bool:
    """Whether the package is missing or older than an asset or a config file it is made from."""
    if not PAK.exists() or not GAME.exists():
        return True
    built = PAK.stat().st_mtime
    sources = [REPO / "BlueprintDoom.uproject", *(REPO / "Config").glob("*.ini"),
               *(REPO / "Content" / "DoomBP").rglob("*.uasset")]
    return any(path.stat().st_mtime > built for path in sources)


def package() -> int:
    log = OUT / "package.log"
    command = [
        str(ENGINE / "Engine" / "Build" / "BatchFiles" / "RunUAT.bat"), "BuildCookRun",
        f"-project={REPO / 'BlueprintDoom.uproject'}", "-noP4", "-platform=Win64", "-clientconfig=Development",
        "-cook", "-stage", "-pak", "-unattended", "-utf8output", "-nocompileeditor", f"-stagingdirectory={STAGE}",
    ]
    print("packaging (log in", log, ")")
    with log.open("w", encoding="utf-8", errors="replace") as out:
        code = subprocess.run(command, stdout=out, stderr=subprocess.STDOUT).returncode
    if code != 0:
        print(f"packaging failed: exit {code}; see {log}")
    return code


def job_list(spec: dict, names: list[str]) -> str:
    """`name:count[:scene];...` for the game. A benchmark runs on the scene its latest `prepare` above it set up,
    even when that one is not chosen (as in bench/blueprint_bench.py)."""
    jobs, scene, prepared = [], "", set()
    for bench in spec["benches"]:
        scene = bench.get("prepare", scene)
        if names and bench["name"] not in names:
            continue
        item = f"{bench['name']}:{bench['count']}"
        if scene and scene not in prepared:
            item += f":{scene}"
            prepared.add(scene)
        jobs.append(item)
    return ";".join(jobs)


def parse(log: Path) -> tuple[dict, list[str]]:
    """The results the game wrote to its log, and what went wrong (benchmark errors, Blueprint script errors)."""
    out: dict = {}
    runs: dict[int, dict] = {}
    problems: list[str] = []
    done = False
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if SCRIPT_ERRORS.search(line):
            problems.append(line.strip())
        at = line.find(TAG)
        if at < 0:
            continue
        kind, _, rest = line[at + len(TAG):].strip().partition(" ")
        words = rest.split()
        if kind == "engine":
            out["_engine"] = rest
        elif kind == "command_line":
            out["_command_line"] = rest
        elif kind == "job":
            out[words[0]] = {"seconds": float(words[2]), "count": int(words[1]), "checksum": float(words[3])}
        elif kind == "step":
            run = runs.setdefault(int(words[0]), {"steps": [], "gaps": [], "deltas": []})
            run["gaps"].append(int(words[1]))
            run["deltas"].append(float(words[2]))
            run["steps"].append([float(w) for w in words[3:8]])
        elif kind == "result":
            runs[int(words[0])]["result"] = [float(w) for w in words[1:]]
        elif kind == "where":
            values = [float(w) for w in words[1:]]
            runs[int(words[0])]["where"] = [[round(values[i], 3), round(values[i + 1], 3)]
                                            for i in range(0, len(values), 2)]
        elif kind == "error":
            problems.append(rest)
        elif kind == "done":
            done = True
    for run in runs.values():
        run["deltas"] = [min(run["deltas"]), max(run["deltas"])]
    if runs:
        out["_frame"] = {"runs": [runs[index] for index in sorted(runs)]}
    if not done:
        problems.append("the game did not finish the benchmarks")
    return out, problems


def main(argv: list[str]) -> int:
    spec = json.loads((REPO / "bench" / "benches.json").read_text(encoding="utf-8"))
    names = [a for a in argv if not a.startswith("--")]
    parts = [part for part in ("micro", "frames") if f"--{part}" in argv] or (["micro"] if names else ["micro", "frames"])
    OUT.mkdir(parents=True, exist_ok=True)
    if "--package" in argv or "--package-only" in argv or stale():
        code = package()
        if code != 0 or "--package-only" in argv:
            return code
    log = OUT / "cooked.log"
    log.unlink(missing_ok=True)
    command = [
        str(GAME), f"/Engine/Maps/Entry?game={GAME_MODE}",
        "-nullrhi", "-unattended", "-nosplash", "-nopause",
        # Every frame advances the game by exactly 1/60 s, as in the editor and the Python game.
        "-UseFixedTimeStep", "-FPS=60",
        f"-abslog={log}", f"-BenchMap={spec['map']}", f"-BenchSeed={spec['seed']}",
    ]
    if "micro" in parts:
        command.append(f"-BenchJobs={job_list(spec, names)}")
    if "frames" in parts:
        frame = spec["frame"]
        command.append(f"-BenchFrame={frame['seed']}:{frame['dt']!r}:{frame['settle']}:{frame['frames']}:{frame['runs']}")
    print("running the packaged game (log in", log, ")")
    try:
        code = subprocess.run(command, cwd=GAME.parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=3 * 3600).returncode
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/F", "/IM", "UnrealGame.exe"], capture_output=True)
        print("the game did not finish within three hours")
        return 1
    result, problems = parse(log) if log.exists() else ({}, ["no log"])
    for problem in problems:
        print("PROBLEM", problem)
    target = OUT / "blueprint-cooked.json"
    merged = json.loads(target.read_text()) if target.exists() and (names or len(parts) < 2) else {}
    if "frames" in parts:
        merged.pop("_frame", None)
    merged.update(result)
    target.write_text(json.dumps(merged, indent=1), encoding="utf-8")
    for job in spec["benches"]:
        entry = result.get(job["name"])
        if entry:
            print(f"{job['name']:18} {entry['seconds'] / entry['count'] * 1e6:14.3f} us/call  checksum {entry['checksum']}")
    for index, run in enumerate(result.get("_frame", {}).get("runs", [])):
        total = sum(sum(step[:4]) for step in run["steps"]) / len(run["steps"])
        print(f"frame run {index + 1}: {total * 1e3:.3f} ms/frame, frame gaps {sorted(set(run['gaps']))}, "
              f"world delta {run['deltas']}, result {run.get('result')}")
    print(f"exit {code}; results in {target}")
    return 1 if problems or code != 0 else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
