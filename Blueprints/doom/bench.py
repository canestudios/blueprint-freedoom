"""Micro-benchmarks: each one runs a game function `count` times and returns (seconds, checksum).

bench/python_bench.py runs the same loops over the Python game's functions; the checksums must agree, which
also checks that both implementations compute the same thing.
"""

from doom import animation, common, geometry, specials, visual
from doom.animation import WALK_STATES
from doom.mode import DoomHangarMode

xs: list[float] = []
ys: list[float] = []


def clock() -> float:
    seconds, partial = GameplayStatics.GetAccurateRealTime()
    return seconds + partial


def make_mode() -> DoomHangarMode:
    """A game mode of its own for the benchmarks (the engine makes the real one)."""
    return spawn(DoomHangarMode)


def setup(mode: DoomHangarMode, marker: str) -> float:
    """Load a map and what the queries need (movers, portals), as the game does at level start."""
    started = clock()
    mode.load_data(marker)
    mode.plan_movers()
    mode.build_portals()
    xs.clear()
    ys.clear()
    width = int(mode.data.bounds[2] - mode.data.bounds[0])
    height = int(mode.data.bounds[3] - mode.data.bounds[1])
    for i in range(256):
        xs.append(mode.data.bounds[0] + (i * 37) % width)
        ys.append(mode.data.bounds[1] + (i * 53) % height)
    return clock() - started


def bench_empty(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += i & 127
    return clock() - started, total


def bench_base_xy(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += xs[i & 255] + ys[i & 255]
    return clock() - started, total


def bench_locate_sector(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += mode.locate_sector(xs[i & 255], ys[i & 255])
    return clock() - started, total


def bench_sector_at(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += mode.sector_at(xs[i & 255], ys[i & 255])
    return clock() - started, total


def bench_floor(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += mode.floor(xs[i & 255], ys[i & 255])
    return clock() - started, total


def bench_sector_floor(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += mode.sector_floor(i & 127)
    return clock() - started, total


def bench_ceiling(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += geometry.ceiling(mode, i & 127)
    return clock() - started, total


def bench_neighbours(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += len(mode.neighbours(i & 127))
    return clock() - started, total


def bench_state_frame(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        if animation.state_frame(WALK_STATES["POSS"].frames, (i & 255) * 0.01, True) == "A":
            total += 1
    return clock() - started, total


def bench_weapon_frame(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        if common.weapon_frame("shotgun", (i & 63) * 0.02) == "SHTGA0":
            total += 1
    return clock() - started, total


def bench_view_rotation(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += visual.view_rotation(0.0, 0.0, (i & 255) - 128.0, 64.0, (i & 7) * 45.0)
    return clock() - started, total


def bench_sprite_view(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        key, flipped = visual.sprite_view(mode.data, "TROOA", (i & 7) + 1)
        total += len(key)
    return clock() - started, total


def bench_find_sprite_view(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        key, flipped = visual.find_sprite_view(mode.data, "TROOA", (i & 7) + 1)
        total += len(key)
    return clock() - started, total


def bench_segments_cross(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        if common.segments_cross(
            KismetMathLibrary.MakeVector2D(0.0, 0.0),
            KismetMathLibrary.MakeVector2D(64.0, (i & 63) - 32.0),
            KismetMathLibrary.MakeVector2D(32.0, -16.0),
            KismetMathLibrary.MakeVector2D(32.0, 16.0),
        ):
            total += 1
    return clock() - started, total


def bench_portal_open(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        if mode.portal_open(i & 127, (i + 1) & 127):
            total += 1
    return clock() - started, total


def bench_search_portals(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    sectors = len(mode.data.sectors)
    start = KismetMathLibrary.MakeVector2D(0.0, 0.0)
    started = clock()
    for i in range(count):
        found, path = mode.search_portals((i * 7) % sectors, (i * 13 + 5) % sectors, start, start)
        total += len(path)
    return clock() - started, total


def bench_route(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += len(mode.route(
            KismetMathLibrary.MakeVector2D(xs[i & 31], ys[i & 31]),
            KismetMathLibrary.MakeVector2D(xs[(i + 7) & 31], ys[(i + 7) & 31]),
        ))
    return clock() - started, total


def bench_noise_alert(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        mode.sound_targets.clear()
        mode.noise_alert(mode)
        total += len(mode.sound_targets)
    return clock() - started, total


def bench_targets(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    lines = len(mode.data.lines)
    started = clock()
    for i in range(count):
        total += len(specials.targets(mode, mode.data.lines[(i * 7) % lines]))
    return clock() - started, total


def bench_plan_movers(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    started = clock()
    for i in range(count):
        mode.movers.clear()
        mode.doors.clear()
        mode.ceilings.clear()
        mode.plan_movers()
    return clock() - started, len(mode.movers) + len(mode.doors) + len(mode.ceilings)


def bench_build_portals(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    started = clock()
    for i in range(count):
        mode.build_portals()
    return clock() - started, len(mode.portals)
