"""Run the benchmarks inside the Python game (unrealpy-freedoom), which stays untouched.

    python bench/run_python.py [--micro | --frames] [--trace] [--source <unrealpy-freedoom checkout>]
                               [--iwad freedoom1]

Writes Saved/bench/python.json (`--micro` or `--frames` alone merge their part into the one there). `--trace`
keeps the monsters' positions after every frame of the frame comparison.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ENGINE = Path(os.environ.get("UE_ROOT", r"C:\Program Files\Epic Games\UE_5.8"))


def main(argv: list[str]) -> int:
    source = Path(argv[argv.index("--source") + 1]) if "--source" in argv else REPO.parent / "unrealpy-freedoom"
    iwad = argv[argv.index("--iwad") + 1] if "--iwad" in argv else "freedoom1"
    parts = [part for part in ("micro", "frames") if f"--{part}" in argv] or ["micro", "frames"]
    out = REPO / "Saved" / "bench"
    out.mkdir(parents=True, exist_ok=True)
    target = out / "python.json"
    previous = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    fresh = out / "python-run.json"
    tracing = ["trace"] if "--trace" in argv else []
    env = dict(
        os.environ, DOOM_IWAD=iwad, BENCH_SPEC=str(REPO / "bench" / "benches.json"),
        BENCH_PARTS=",".join(parts + tracing),
    )
    command = [
        str(ENGINE / "Engine" / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe"),
        str(source / "UnrealPyDoom.uproject"),
        "-game", "-nullrhi", "-unattended", "-nosplash", "-nopause",
        # Every frame advances the game by exactly 1/30 s, as on the other sides (a Shipping game takes no -FPS, so its fixed step stays the engine's 1/30 s).
        "-UseFixedTimeStep", "-FPS=30",
        f"-UnrealPyRun={REPO / 'bench' / 'python_bench.py'}:main",
        f"-UnrealPyResult={fresh}",
        f"-abslog={out / 'python.log'}",
    ]
    code = subprocess.run(command, cwd=source, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    result = json.loads(fresh.read_text(encoding="utf-8")) if fresh.exists() else {}
    value = result.get("value")
    if not isinstance(value, dict):
        print(f"exit {code}; no result: {json.dumps(result)[:2000]}")
        return code or 1
    merged = previous.get("value", previous) if len(parts) < 2 else {}
    if "frames" in parts:
        merged.pop("_frame", None)
    merged.update(value)
    target.write_text(json.dumps(merged, indent=1), encoding="utf-8")
    fresh.unlink()
    print(f"exit {code}; results in {target}")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
