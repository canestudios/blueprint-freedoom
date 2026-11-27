"""Run the Blueprint benchmarks in a packaged (cooked) Win64 build of this project.

    python bench/run_cooked.py [--shipping] [--package | --package-only] [--micro | --frames] [name ...]

Packages the project (RunUAT BuildCookRun: cook, stage, pak; the engine's precompiled UnrealGame, no C++ is
compiled), Development into Saved/StagedBuilds or, with `--shipping`, Shipping into Saved/StagedBuilds-Shipping,
when there is no package yet, when an asset or a config file is newer than the package, or with `--package`
(`--package-only` stops there). Then starts the packaged game without a renderer, stepping by a fixed 1/30 s, with
the benchmark runner (Blueprints/doom/benchrun.py, which the game mode spawns when the command line asks for
benchmarks: a Shipping game takes no map URL from the command line), which runs the benchmarks of bench/benches.json as
bench/blueprint_bench.py runs them in the editor. A Development game writes its results to the log; a Shipping
game writes no log, so they are read from the save slot the runner writes when it is done.

Writes Saved/bench/blueprint-cooked.json (Development) or blueprint-shipping.json (Shipping) in the form of
blueprint.json; names, `--micro` or `--frames` merge their part into the file already there. A Development game's
log is Saved/bench/cooked.log.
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
OUT = REPO / "Saved" / "bench"
TAG = "DOOMBENCH "
# What a Blueprint prints when it goes wrong at run time (as in tests/smoke.py).
SCRIPT_ERRORS = re.compile(r"LogScript: (Warning|Error)|LogBlueprint: Error|Accessed None|Runaway loop|Infinite loop")


class Build:
    """Where a configuration's package is staged and its results go."""

    def __init__(self, config: str) -> None:
        self.config = config
        self.stage = REPO / "Saved" / ("StagedBuilds" if config == "Development" else f"StagedBuilds-{config}")
        self.game = self.stage / "Windows" / "BlueprintDoom.exe"
        self.pak = self.stage / "Windows" / "BlueprintDoom" / "Content" / "Paks" / "BlueprintDoom-Windows.utoc"
        self.result = OUT / ("blueprint-cooked.json" if config == "Development" else f"blueprint-{config.lower()}.json")
        self.process = "UnrealGame.exe" if config == "Development" else f"UnrealGame-Win64-{config}.exe"

    def saves(self) -> list[Path]:
        """Where the runner's save slot can land: beside the game, or in the user's folder (a Shipping game on
        Windows saves under %LOCALAPPDATA%)."""
        name = Path("BlueprintDoom") / "Saved" / "SaveGames" / "DoomBench.sav"
        return [self.stage / "Windows" / name, Path(os.environ.get("LOCALAPPDATA", "")) / name]


def stale(build: Build) -> bool:
    """Whether the package is missing or older than an asset or a config file it is made from."""
    if not build.pak.exists() or not build.game.exists():
        return True
    built = build.pak.stat().st_mtime
    sources = [REPO / "BlueprintDoom.uproject", *(REPO / "Config").glob("*.ini"),
               *(REPO / "Content" / "DoomBP").rglob("*.uasset")]
    return any(path.stat().st_mtime > built for path in sources)


def package(build: Build) -> int:
    log = OUT / f"package-{build.config.lower()}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(ENGINE / "Engine" / "Build" / "BatchFiles" / "RunUAT.bat"), "BuildCookRun",
        f"-project={REPO / 'BlueprintDoom.uproject'}", "-noP4", "-platform=Win64", f"-clientconfig={build.config}",
        "-cook", "-stage", "-pak", "-unattended", "-utf8output", "-nocompileeditor",
        f"-stagingdirectory={build.stage}",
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


def saved_lines(path: Path, prefix: str = TAG) -> list[str]:
    """The report lines in a runner's save slot: each one an FString of the SaveGame (its int32 length with the
    terminator, then the characters), found by the tag it starts with."""
    data = path.read_bytes()
    tag = prefix.encode()
    lines = []
    at = data.find(tag)
    while at >= 4:
        size = int.from_bytes(data[at - 4:at], "little", signed=True)
        lines.append(data[at:at + size - 1].decode("utf-8", errors="replace"))
        at = data.find(tag, at + max(size, 1))
    return lines


def parse(lines: list[str]) -> tuple[dict, list[str]]:
    """The results the game reported, and what went wrong (benchmark errors, Blueprint script errors)."""
    out: dict = {}
    runs: dict[int, dict] = {}
    problems: list[str] = []
    done = False
    for line in lines:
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
    build = Build("Shipping" if "--shipping" in argv else "Development")
    OUT.mkdir(parents=True, exist_ok=True)
    if "--package" in argv or "--package-only" in argv or stale(build):
        code = package(build)
        if code != 0 or "--package-only" in argv:
            return code
    log = OUT / "cooked.log"
    log.unlink(missing_ok=True)
    for save in build.saves():
        save.unlink(missing_ok=True)
    command = [
        str(build.game),
        "-nullrhi", "-unattended", "-nosplash", "-nopause",
        # Every frame advances the game by exactly 1/30 s, as on the other sides (a Shipping game takes no -FPS, so its fixed step stays the engine's 1/30 s).
        "-UseFixedTimeStep", "-FPS=30",
        f"-abslog={log}", f"-BenchMap={spec['map']}", f"-BenchSeed={spec['seed']}",
    ]
    if "micro" in parts:
        command.append(f"-BenchJobs={job_list(spec, names)}")
    if "frames" in parts:
        frame = spec["frame"]
        command.append(f"-BenchFrame={frame['seed']}:{frame['dt']!r}:{frame['settle']}:{frame['frames']}:{frame['runs']}")
    print(f"running the packaged {build.config} game")
    try:
        code = subprocess.run(command, cwd=build.game.parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=3 * 3600).returncode
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/F", "/IM", build.process], capture_output=True)
        print("the game did not finish within three hours")
        return 1
    saved = next((save for save in build.saves() if save.exists()), None)
    if log.exists():
        result, problems = parse(log.read_text(encoding="utf-8", errors="replace").splitlines())
    elif saved is not None:
        result, problems = parse(saved_lines(saved))
    else:
        result, problems = {}, ["no log and no saved report"]
    for problem in problems:
        print("PROBLEM", problem)
    target = build.result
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
