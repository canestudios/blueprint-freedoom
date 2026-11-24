"""The benchmarks of bench/python_bench.py in a packaged game, which runs no -UnrealPyRun (Shipping compiles it
out): bench/run_packaged_python.py stages this package as the game's StartupModule (`doombench:main`), with
python_bench.py beside it. The results go to the file BENCH_RESULT names, as -UnrealPyResult writes them, and
the game quits. A Shipping game writes no log, so BENCH_RESULT holds the progress until then, and the error if
there is one."""

from __future__ import annotations

import json
import os
import traceback
from pathlib import Path

RESULT = Path(os.environ["BENCH_RESULT"])


def write(result: dict) -> None:
    RESULT.write_text(json.dumps(result), encoding="utf-8")


write({"ok": False, "progress": "doombench imported"})


async def main(_args: list[str]) -> None:  # UnrealPy passes the startup arguments
    write({"ok": False, "progress": "main started"})
    try:
        import ue
        from doombench import python_bench

        write({"ok": False, "progress": "benchmarks imported"})
        result = {"ok": True, "value": await python_bench.main([])}
    except BaseException:
        result = {"ok": False, "error": traceback.format_exc()}
    write(result)
    import ue

    ue.KismetSystemLibrary.quit_game(None, ue.EQuitPreference.Quit, False)
