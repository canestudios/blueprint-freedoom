"""The micro-benchmarks of Blueprints/doom/bench.py, over the Python game's own functions.

Runs inside unrealpy-freedoom (nothing in that repository changes):

    UnrealEditor-Cmd.exe <unrealpy-freedoom>.uproject -game -nullrhi -unattended -nosplash -nopause
        -UnrealPyRun=<this file>:main -UnrealPyResult=<result.json>

with BENCH_SPEC naming bench/benches.json. `python bench/run.py` does all of it.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import ue
from doom import animation, common, geometry, specials, visual
from doom.common import mode_now
from doom.game import play
from ue import agent

clock = time.perf_counter
xs: list[float] = []
ys: list[float] = []


def setup(mode: Any) -> None:
    x0, y0, x1, y1 = mode.data["bounds"]
    width, height = int(x1 - x0), int(y1 - y0)
    for i in range(256):
        xs.append(x0 + (i * 37) % width)
        ys.append(y0 + (i * 53) % height)


def bench_empty(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += i & 127
    return clock() - started, total


def bench_base_xy(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += xs[i & 255] + ys[i & 255]
    return clock() - started, total


def bench_locate_sector(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += mode.locate_sector(xs[i & 255], ys[i & 255])
    return clock() - started, total


def bench_sector_at(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += mode.sector_at(xs[i & 255], ys[i & 255])
    return clock() - started, total


def bench_floor(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += mode.floor(xs[i & 255], ys[i & 255])
    return clock() - started, total


def bench_sector_floor(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += mode.sector_floor(i & 127)
    return clock() - started, total


def bench_ceiling(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += geometry.ceiling(mode, i & 127)
    return clock() - started, total


def bench_neighbours(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += len(mode.neighbours(i & 127))
    return clock() - started, total


def bench_state_frame(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        if animation.state_frame(animation.WALK_STATES["POSS"], (i & 255) * 0.01, True) == "A":
            total += 1
    return clock() - started, total


def bench_weapon_frame(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        if common.weapon_frame("shotgun", (i & 63) * 0.02) == "SHTGA0":
            total += 1
    return clock() - started, total


def bench_view_rotation(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += visual.view_rotation(0.0, 0.0, (i & 255) - 128.0, 64.0, (i & 7) * 45.0)
    return clock() - started, total


def bench_sprite_view(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        key, flipped = visual.sprite_view(mode.data["sprites"], "TROOA", (i & 7) + 1)
        total += len(key)
    return clock() - started, total


def bench_find_sprite_view(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        key, flipped = visual._sprite_view(mode.data["sprites"], "TROOA", (i & 7) + 1)
        total += len(key)
    return clock() - started, total


def bench_segments_cross(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        if common.segments_cross((0.0, 0.0), (64.0, (i & 63) - 32.0), (32.0, -16.0), (32.0, 16.0)):
            total += 1
    return clock() - started, total


def bench_portal_open(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        if mode.portal_open(i & 127, (i + 1) & 127):
            total += 1
    return clock() - started, total


def bench_search_portals(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    sectors = len(mode.data["sectors"])
    start = (0.0, 0.0)
    started = clock()
    for i in range(count):
        path = mode.search_portals((i * 7) % sectors, (i * 13 + 5) % sectors, start, start)
        total += len(path) if path else 0
    return clock() - started, total


def bench_route(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += len(mode.route((xs[i & 31], ys[i & 31]), (xs[(i + 7) & 31], ys[(i + 7) & 31])))
    return clock() - started, total


def bench_noise_alert(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        mode.sound_targets.clear()
        mode.noise_alert(mode)
        total += len(mode.sound_targets)
    return clock() - started, total


def bench_targets(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    lines = len(mode.data["lines"])
    started = clock()
    for i in range(count):
        total += len(specials.targets(mode, mode.data["lines"][(i * 7) % lines]))
    return clock() - started, total


def bench_plan_movers(mode: Any, count: int) -> tuple[float, float]:
    started = clock()
    for i in range(count):
        mode.movers.clear()
        mode.doors.clear()
        mode.ceilings.clear()
        mode.plan_movers()
    return clock() - started, len(mode.movers) + len(mode.doors) + len(mode.ceilings)


def bench_build_portals(mode: Any, count: int) -> tuple[float, float]:
    started = clock()
    for i in range(count):
        mode.build_portals()
    return clock() - started, len(mode.portals)


async def main(_args: list[str]) -> dict[str, Any]:
    spec = json.loads(Path(os.environ["BENCH_SPEC"]).read_text(encoding="utf-8"))
    play([])
    mode: Any = None
    for _ in range(1200):
        await agent.frames(1)
        mode = mode_now()
        if mode is not None and getattr(mode, "loaded_map", False):
            break
    else:
        raise AssertionError("the game did not start")
    mode.testing = True
    if mode.marker != spec["map"]:
        from doom import campaign

        campaign.load_level(mode, spec["map"], 3)
        await agent.frames(5)
    setup(mode)
    results: dict[str, Any] = {
        "_python": sys.version,
        "_compiled": not str(getattr(sys.modules["doom.level"], "__file__", "")).endswith(".py"),
        "_engine": str(ue.KismetSystemLibrary.get_engine_version()),
    }
    here = sys.modules[__name__] if __name__ in sys.modules else None
    for job in spec["benches"]:
        function = globals()["bench_" + job["name"]] if here is None else getattr(here, "bench_" + job["name"])
        best, checksum = None, 0.0
        for _ in range(3):
            seconds, checksum = function(mode, job["count"])
            best = seconds if best is None else min(best, seconds)
        results[job["name"]] = {"seconds": best, "count": job["count"], "checksum": checksum}
    return results
