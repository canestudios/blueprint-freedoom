"""Run the micro-benchmarks inside the Python game (unrealpy-freedoom), which stays untouched.

    python bench/run_python.py [--source <unrealpy-freedoom checkout>] [--iwad freedoom1]

Writes Saved/bench/python.json.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ENGINE = Path(os.environ.get("UE_ROOT", r"C:\Program Files\Epic Games\UE_5.9"))


def main(argv: list[str]) -> int:
    source = Path(argv[argv.index("--source") + 1]) if "--source" in argv else REPO.parent / "unrealpy-freedoom"
    iwad = argv[argv.index("--iwad") + 1] if "--iwad" in argv else "freedoom1"
    out = REPO / "Saved" / "bench"
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, DOOM_IWAD=iwad, BENCH_SPEC=str(REPO / "bench" / "benches.json"))
    command = [
        str(ENGINE / "Engine" / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe"),
        str(source / "UnrealPyDoom.uproject"),
        "-game", "-nullrhi", "-unattended", "-nosplash", "-nopause",
        f"-UnrealPyRun={REPO / 'bench' / 'python_bench.py'}:main",
        f"-UnrealPyResult={out / 'python.json'}",
        f"-abslog={out / 'python.log'}",
    ]
    code = subprocess.run(command, cwd=source, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    print(f"exit {code}; results in {out / 'python.json'}")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
