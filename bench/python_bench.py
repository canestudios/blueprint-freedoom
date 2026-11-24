"""The benchmarks of Blueprints/doom/bench.py, over the Python game's own functions.

Runs inside unrealpy-freedoom (nothing in that repository changes):

    UnrealEditor-Cmd.exe <unrealpy-freedoom>.uproject -game -nullrhi -unattended -nosplash -nopause
        -UseFixedTimeStep -FPS=30 -UnrealPyRun=<this file>:main -UnrealPyResult=<result.json>

with BENCH_SPEC naming bench/benches.json and BENCH_PARTS what to run (`micro`, `frames`, and `trace` to
keep the monsters' positions after every frame). `python bench/run_python.py` does all of it. With BENCH_KEEP_GOING
set, a benchmark that raises records its traceback (`error`) and the next one runs: how a build whose code
behaves differently (compiled with annotation typing, say) shows every function that fails in one run.

The Python game draws from the `random` module; the Blueprint game from its own small generator
(Blueprints/doom/rng.py). `install_rng` puts that generator in place of the module's functions, so that both
games draw the same numbers from the same seed.
"""

from __future__ import annotations

import json
import os
import traceback
import random
import sys
import time
from pathlib import Path
from typing import Any

import ue
from doom import animation, campaign, common, console, geometry, lighting, specials, visual, world
from doom.common import mode_now, xy
from doom.game import play
from doom.mode import DoomHangarMode
from doom.monsters import DoomDemon
from doom.state import DoomPlayerState
from doom.world import DoomBarrel, DoomSprite
from ue import agent

clock = time.perf_counter
xs: list[float] = []
ys: list[float] = []
WEAPON_NAMES = ["fist", "chainsaw", "pistol", "shotgun", "chaingun", "rocket", "plasma", "bfg"]
SPRITE_KEYS = ["BAR1A0", "MEDIA0", "CLIPA0", "SHOTA0", "STIMA0", "SHELA0", "ARM1A0", "BON1A0"]
PICKUP_KINDS = [2012, 2011, 2007, 2008, 2018, 2014, 2015, 2001]
TIC_SECONDS = 1 / 35
start: list[float] = [0.0, 0.0]
waited: dict[Any, float] = {}


class Generator:
    """Blueprints/doom/rng.py: state = (state * 75 + 74) % 65537, and 15 bits of it per draw."""

    def __init__(self) -> None:
        self.state = 12345

    def seed(self, value: int) -> None:
        self.state = value % 65537

    def next_value(self) -> int:
        self.state = (self.state * 75 + 74) % 65537
        return self.state % 32768

    def random(self) -> float:
        return self.next_value() / 32768

    def randrange(self, stop: int) -> int:
        return self.next_value() % stop

    def randint(self, low: int, high: int) -> int:
        return low + self.next_value() % (high - low + 1)

    def uniform(self, low: float, high: float) -> float:
        return low + (high - low) * self.random()

    def choice(self, items: Any) -> Any:
        return items[self.next_value() % len(items)]


rng = Generator()


def install_rng() -> None:
    random.random = rng.random
    random.randrange = rng.randrange
    random.randint = rng.randint
    random.uniform = rng.uniform
    random.choice = rng.choice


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


# -- the game on a seeded level -------------------------------------------------------------------------------


def marine_now() -> Any:
    return ue.GameplayStatics.get_player_pawn(0)


async def prepare_scene(mode: Any, seed: int) -> None:
    """A fresh E1M1 at skill 3 from a seeded generator, held by the title menu, the marine in god mode."""
    rng.seed(seed)
    campaign.load_level(mode, "E1M1", 3)
    mode.menu = "main"
    mode.testing = False
    mode.primary().god_mode = True
    ue.GameplayStatics.get_player_controller(0).automated = True
    start[0], start[1] = xy(marine_now())
    await agent.frames(30)  # the things drop onto their floors


def scene_sum(mode: Any) -> float:
    """A checksum of the monsters' state, the number of objects and the generator's state."""
    total = 0.0
    for enemy in mode.enemies:
        total += enemy.health + 3 * enemy.reactiontime
        if enemy.awake:
            total += 1000
        if enemy.dead:
            total += 30000
    return float(rng.state) + 65537.0 * (len(mode.objects) + 1000.0 * total)


def first_item(mode: Any) -> Any:
    return next(obj for obj in mode.objects if isinstance(obj, DoomSprite))


def lift_sector(mode: Any) -> int:
    """The first sector tagged by a walk-over lift line (special 88)."""
    for line in mode.data["lines"]:
        if line["special"] == 88:
            found = specials.targets(mode, line)
            if found:
                return found[0]
    return -1


def bench_weapon_time(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += common.weapon_time(WEAPON_NAMES[i & 7])
    return clock() - started, total


def bench_sprite_material(mode: Any, count: int) -> tuple[float, float]:
    for key in SPRITE_KEYS:
        common.sprite_material(mode, key, False, False)
    total = 0.0
    started = clock()
    for i in range(count):
        if common.sprite_material(mode, SPRITE_KEYS[i & 7], False, False) is not None:
            total += 1
    return clock() - started, total


def bench_show_sprite(mode: Any, count: int) -> tuple[float, float]:
    item = first_item(mode)
    billboard = item.billboard
    for key in SPRITE_KEYS:
        common.sprite_material(mode, key, False, False)
    started = clock()
    for i in range(count):
        common.show_sprite(billboard, mode, SPRITE_KEYS[i & 7], False, 0.0, True, False)
    elapsed = clock() - started
    lift = float(billboard.get_world_location()[2]) - float(item.get_actor_location()[2])
    return elapsed, count + lift


def bench_ray(mode: Any, count: int) -> tuple[float, float]:
    marine = marine_now()
    origin = marine.get_actor_location().copy()
    ignore = [marine]
    ends = [enemy.get_actor_location().copy() for enemy in mode.enemies]
    n = len(ends)
    total = 0.0
    started = clock()
    for i in range(count):
        hit, _ = common.ray(origin, ends[i % n], ignore)
        if hit == mode.enemies[i % n]:
            total += 1000
        elif hit is not None:
            total += 1
    return clock() - started, total


def bench_sees(mode: Any, count: int) -> tuple[float, float]:
    marine = marine_now()
    n = len(mode.enemies)
    total = 0.0
    started = clock()
    for i in range(count):
        if mode.enemies[i % n].sees(marine):
            total += 1
    return clock() - started, total


def bench_closest_player(mode: Any, count: int) -> tuple[float, float]:
    n = len(mode.enemies)
    total = 0.0
    started = clock()
    for i in range(count):
        if mode.closest_player(mode.enemies[i % n], True) is not None:
            total += 1
    return clock() - started, total


def bench_in_reach(mode: Any, count: int) -> tuple[float, float]:
    n = len(mode.enemies)
    total = 0.0
    started = clock()
    for i in range(count):
        if mode.enemies[i % n].in_reach(mode.enemies[(i + 1) % n], True):
            total += 1
    return clock() - started, total


def bench_look(mode: Any, count: int) -> tuple[float, float]:
    marine = marine_now()
    mode.sound_targets.clear()
    n = len(mode.enemies)
    total = 0.0
    started = clock()
    for i in range(count):
        if mode.enemies[i % n].look(mode, marine):
            total += 1
    return clock() - started, total


def bench_cross_lines(mode: Any, count: int) -> tuple[float, float]:
    marine = marine_now()
    x, y = start
    started = clock()
    for i in range(count):
        mode.cross_lines((x, y), (x + (i & 15) - 8, y + 8), marine)
    return clock() - started, len(mode.triggered)


def bench_use(mode: Any, count: int) -> tuple[float, float]:
    ps = mode.primary()
    started = clock()
    for i in range(count):
        mode.use(ps)
    return clock() - started, len(mode.switches) + len(mode.triggered)


def bench_squeeze(mode: Any, count: int) -> tuple[float, float]:
    index = mode.sector_at(*xy(marine_now()))
    z = mode.sector_floor(index) + 40
    total = 0.0
    started = clock()
    for i in range(count):
        if specials.squeeze(mode, index, z, False):
            total += 1
    return clock() - started, total


def bench_refresh_all(mode: Any, count: int) -> tuple[float, float]:
    started = clock()
    for i in range(count):
        geometry.refresh(mode)
    elapsed = clock() - started
    return elapsed, len(mode.wall_faces) + 1000 * len(mode.clearance_faces) + 1000000 * len(mode.sky_faces)


def bench_refresh_door(mode: Any, count: int) -> tuple[float, float]:
    d = min(mode.doors)
    door = mode.doors[d]
    before = mode.geo_version
    started = clock()
    for i in range(count):
        door["height"] = 0.0 if (i & 1) == 1 else 16.0
        mode.geo_dirty.add(d)
        geometry.refresh_changed(mode)
    elapsed = clock() - started
    door["height"] = 0.0
    mode.geo_dirty.add(d)
    geometry.refresh_changed(mode)
    return elapsed, mode.geo_version - before + 1000 * len(mode.geo_index[0].get(d, []))


def bench_tick_materials(mode: Any, count: int) -> tuple[float, float]:
    saved = mode.elapsed
    total = 0.0
    started = clock()
    for i in range(count):
        mode.elapsed = i * 0.05
        campaign.tick_materials(mode, 0.05, False)
        total += mode.animation_frame
    elapsed = clock() - started
    mode.elapsed = saved
    return elapsed, total + 1000000 * (len(mode.animated_materials) + 1000 * len(mode.scroll_materials))


def bench_specials_tick(mode: Any, count: int) -> tuple[float, float]:
    """A lift moving up and down for good (a perpetual lift) while every other mover stands still."""
    s = lift_sector(mode)
    mover = mode.movers[s]
    kind = mover["kind"]
    mover.update(kind="perpetual", active=True, offset=0.0, goal=mover["target"], high=0.0, speed=140.0, wait=0.0)
    total = 0.0
    started = clock()
    for i in range(count):
        specials.tick(mode, TIC_SECONDS)
        total += mover["offset"]
    elapsed = clock() - started
    mover.update(kind=kind, active=False, offset=0.0, goal=0.0)
    if mover["actor"]:
        mover["actor"].set_actor_location(ue.Vector(0, 0, 0), False, True)
    world.follow_floor(mode, s)
    geometry.refresh_changed(mode)
    return elapsed, total


def bench_aim_direction(mode: Any, count: int) -> tuple[float, float]:
    marine = marine_now()
    total = 0.0
    started = clock()
    for i in range(count):
        direction = mode.aim_direction(marine, "pistol")
        total += float(direction[0]) + float(direction[1]) + float(direction[2])
    return clock() - started, total


def bench_base_player(mode: Any, count: int) -> tuple[float, float]:
    ps = mode.primary()
    total = 0.0
    started = clock()
    for i in range(count):
        ps.health = 50
        ps.armor = 50
        ps.armor_type = 1
        ps.bullets = 0
        ps.shells = 0
        total += ps.health + ps.armor
    return clock() - started, total


def bench_pickup(mode: Any, count: int) -> tuple[float, float]:
    ps = mode.primary()
    total = 0.0
    started = clock()
    for i in range(count):
        ps.health = 50
        ps.armor = 50
        ps.armor_type = 1
        ps.bullets = 0
        ps.shells = 0
        if ps.pickup(PICKUP_KINDS[i & 7], False):
            total += 1000
        total += ps.health + ps.armor
    return clock() - started, total


def bench_hurt(mode: Any, count: int) -> tuple[float, float]:
    ps = mode.primary()
    ps.god_mode = False
    total = 0.0
    started = clock()
    for i in range(count):
        ps.health = 50
        ps.armor = 50
        ps.armor_type = 1
        ps.bullets = 0
        ps.shells = 0
        ps.hurt(1 + (i & 15), None, False)
        total += ps.health + ps.armor
    elapsed = clock() - started
    ps.god_mode = True
    ps.health = 100
    return elapsed, total


def bench_think(mode: Any, count: int) -> tuple[float, float]:
    marine = marine_now()
    n = len(mode.enemies)
    total = 0.0
    started = clock()
    for i in range(count):
        if i % n == 0:
            mode.route_budget = 4  # what the game mode gives at the start of every frame
        if mode.enemies[i % n].think(mode, marine):
            total += 1
    elapsed = clock() - started
    return elapsed, total + scene_sum(mode)


def tick_monsters(mode: Any, count: int) -> tuple[float, float]:
    """Tick the monsters in turn, as if every `len(enemies)` calls were one frame of the game."""
    mode.menu = ""
    mode.sound_targets.clear()
    n = len(mode.enemies)
    started = clock()
    for i in range(count):
        if i % n == 0:
            mode.route_budget = 4
        mode.enemies[i % n].tick(TIC_SECONDS)
    elapsed = clock() - started
    mode.menu = "main"
    # No frame ran: what the monsters asked to walk is dropped, so that nothing moves between benchmarks.
    for enemy in mode.enemies:
        enemy.consume_movement_input_vector()
    return elapsed, scene_sum(mode)


def bench_tick_asleep(mode: Any, count: int) -> tuple[float, float]:
    for enemy in mode.enemies:
        enemy.awake = False
    return tick_monsters(mode, count)


def bench_tick_awake(mode: Any, count: int) -> tuple[float, float]:
    for enemy in mode.enemies:
        enemy.awake = True
    return tick_monsters(mode, count)


def bench_blast(mode: Any, count: int) -> tuple[float, float]:
    """Barrel blasts at every barrel in turn; the barrels and monsters are made too tough to die."""
    barrels = [obj for obj in mode.objects if isinstance(obj, DoomBarrel)]
    for barrel in barrels:
        barrel.health = 100000
    for enemy in mode.enemies:
        enemy.health = 100000
    n = len(barrels)
    started = clock()
    for i in range(count):
        mode.blast(barrels[i % n], 128.0, None)
    elapsed = clock() - started
    return elapsed, scene_sum(mode)


def bench_build(mode: Any, count: int) -> tuple[float, float]:
    """The level's geometry from its map (`clear_level` before each build is not timed)."""
    seconds = 0.0
    for i in range(count):
        mode.clear_level()
        started = clock()
        mode.build()
        seconds += clock() - started
    built = len(mode.geometry) + 1000 * len(mode.wall_faces) + 1000000 * len(mode.materials)
    mode.restart()
    mode.menu = "main"
    return seconds, built + 1000000000.0 * (len(mode.clearance_faces) + 1000 * len(mode.sky_faces))


def bench_restart(mode: Any, count: int) -> tuple[float, float]:
    started = clock()
    for i in range(count):
        mode.restart()
    elapsed = clock() - started
    mode.menu = "main"
    return elapsed, len(mode.objects) + 1000 * mode.total + 1000000 * mode.total_items


def bench_menu_rows(mode: Any, count: int) -> tuple[float, float]:
    """The setup screen's rows (no save slot is read), over the nine maps of an episode."""
    mode.menu = "setup"
    mode.selected_episode = 1
    mode.selected_skill = 3
    total = 0.0
    started = clock()
    for i in range(count):
        mode.selected_map = i % 9 + 1
        rows = campaign.menu_rows(mode)
        total += len(rows[1])
    elapsed = clock() - started
    mode.menu = "main"
    mode.selected_map = 1
    return elapsed, total


def bench_console_execute(mode: Any, count: int) -> tuple[float, float]:
    """A console line, read without case or spaces, that toggles the automap power (an even count leaves it off)."""
    controller = ue.GameplayStatics.get_player_controller(0)
    total = 0.0
    started = clock()
    for i in range(count):
        total += len(console.execute(mode, " IDBEHOLD A ", controller))
    elapsed = clock() - started
    return elapsed, total + (1000 if mode.primary().all_map else 0)


def bench_console_apply(mode: Any, count: int) -> tuple[float, float]:
    ps = mode.primary()
    total = 0.0
    started = clock()
    for i in range(count):
        total += len(console.apply(mode, ps, "idkfa", True))
    elapsed = clock() - started
    return elapsed, total + ps.armor + ps.cells + 10 * len(ps.weapons) + 100 * len(ps.keys)


def bench_current_ammo(mode: Any, count: int) -> tuple[float, float]:
    ps = mode.primary()
    ps.weapon = "shotgun"
    total = 0.0
    started = clock()
    for i in range(count):
        total += campaign.current_ammo(mode)
    return clock() - started, total


def bench_secret_total(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += campaign.secret_total(mode)
    return clock() - started, total


def bench_where_am_i(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += len(console.where_am_i(mode))
    return clock() - started, total


def bench_snapshot(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        state = campaign.snapshot(mode)
        total += len(state["objects"]) + 1000 * len(state["doors"]) + 1000000 * len(state["movers"])
    return clock() - started, total


def bench_mover_values(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    values: list[float] = []
    started = clock()
    for i in range(count):
        values = geometry.mover_values(mode)
        total += len(values)
    elapsed = clock() - started
    for value in values:
        total += value
    return elapsed, total


def bench_intermission_stats(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    stats: dict[str, Any] = {}
    started = clock()
    for i in range(count):
        stats = campaign.intermission_stats(mode)
        total += len(stats["rows"])
    elapsed = clock() - started
    for row in stats["rows"]:
        total += row["player"] + row["kills"] + row["items"] + row["secrets"] + row["kills_percent"]
        total += row["items_percent"] + row["secrets_percent"] + row["frags"]
        for victims in row["victims"]:
            total += victims
    total += stats["time"] + (stats["par"] or 0) + len(stats["map"]) + (1 if stats["frags"] else 0)
    return elapsed, total


def bench_surface_normals(mode: Any, count: int) -> tuple[float, float]:
    """The normals of the first 64 floor polygons of the map, as one section (fans of triangles)."""
    vertices: list[Any] = []
    triangles: list[int] = []
    for polygon in mode.data["polygons"][:64]:
        base = len(vertices)
        for p in polygon["points"]:
            vertices.append(common.vec(p[0], p[1], mode.sector_floor(polygon["sector"])))
        for i in range(1, len(polygon["points"]) - 1):
            triangles.extend((base, base + i, base + i + 1))
    total = 0.0
    normals: list[Any] = []
    started = clock()
    for i in range(count):
        normals = lighting.surface_normals(vertices, triangles)
        total += len(normals)
    elapsed = clock() - started
    for n in normals:
        total += n.x + 2 * n.y + 3 * n.z
    return elapsed, total


SECTOR_SPECIALS = (1, 2, 3, 8, 12, 13, 17)


def bench_sector_factor(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += lighting.sector_factor(SECTOR_SPECIALS[i % 7], i * 0.01, (i & 31) * 1.37)
    return clock() - started, total


def bench_hash_noise(mode: Any, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += lighting.hash_noise(i * 0.37)
    return clock() - started, total


PREPARE = {"scene": prepare_scene}


# -- whole frames ----------------------------------------------------------------------------------------------

# Parts of the Python game mode's tick that the Blueprint port does not have, timed on their own so that the
# report can show the tick with and without them. The port has them all (the network state's `publish` and `sync`
# included).
UNPORTED: tuple[tuple[type, str], ...] = ()
unported_seconds = [0.0]


def time_unported() -> list[tuple[type, str, Any]]:
    originals = []
    for cls, name in UNPORTED:
        original = cls.__dict__[name]

        def timed(self: Any, *args: Any, _original: Any = original) -> Any:
            started = clock()
            try:
                return _original(self, *args)
            finally:
                unported_seconds[0] += clock() - started

        setattr(cls, name, timed)
        originals.append((cls, name, original))
    return originals


def frame_setup(mode: Any, seed: int) -> None:
    """E1M1 at skill 3 from a seeded generator, every monster awake, the marine at its start in god mode.

    The title menu holds the game while the engine runs a few frames (the things drop onto their floors);
    `frame_begin` then lets the game go.
    """
    rng.seed(seed)
    campaign.load_level(mode, "E1M1", 3)
    mode.menu = "main"
    mode.testing = False
    mode.primary().god_mode = True
    ue.GameplayStatics.get_player_controller(0).automated = True
    waited.clear()
    for enemy in mode.enemies:
        enemy.awake = True


def frame_begin(mode: Any) -> None:
    """Let the game go, and pause the engine so that no actor of the game ticks by itself: `frame_step` runs
    their ticks. The character movement of the monsters and of the marine keeps ticking (it is the engine's
    work, not the game's), so that they walk and fall as in a running game."""
    campaign.leave_menu(mode)
    mode.started = True
    for enemy in mode.enemies:
        enemy.character_movement.set_tickable_when_paused(True)
    marine_now().character_movement.set_tickable_when_paused(True)
    ue.GameplayStatics.set_game_paused(True)


def frame_step(mode: Any, dt: float) -> tuple[float, float, float, float, float]:
    """One frame of the game: the game mode's tick, then every actor whose tick is enabled, as the engine
    would call them (an actor with a tick interval waits for it). Returns the seconds of the game mode, of
    the monsters, of the other actors (their tick calls only) and of the marines, and how many other actors
    ticked."""
    t0 = clock()
    mode.tick(dt)
    t1 = clock()
    for enemy in list(mode.enemies):
        if enemy.is_valid():
            if enemy.is_actor_tick_enabled():
                enemy.tick(dt)
    t2 = clock()
    others = 0.0
    ticked = 0
    for obj in list(mode.objects):
        if not obj.is_valid() or isinstance(obj, DoomDemon):
            continue
        if obj.is_actor_tick_enabled():
            delta = dt
            due = True
            interval = obj.get_actor_tick_interval()
            if interval > 0:
                so_far = waited.get(obj, 0.0) + dt
                if so_far + 1e-6 < interval:
                    waited[obj] = so_far
                    due = False
                else:
                    waited[obj] = 0.0
                    delta = so_far
            if due:
                s0 = clock()
                obj.tick(delta)
                others += clock() - s0
                ticked += 1
    t3 = clock()
    for marine in mode.marines():
        marine.tick(dt)
    t4 = clock()
    return t1 - t0, t2 - t1, others, t4 - t3, float(ticked)


def frame_result(mode: Any) -> list[float]:
    """What the scene came to: kills, monsters awake, dead, their health, objects, the generator's state,
    the monsters' positions (rounded map units, summed) and the game mode's clock."""
    awake = dead = health = 0
    positions = 0.0
    for enemy in mode.enemies:
        awake += 1 if enemy.awake else 0
        dead += 1 if enemy.dead else 0
        health += enemy.health
        x, y = xy(enemy)
        positions += round(x) + round(y)
    return [
        float(mode.kills), float(awake), float(dead), float(health), float(len(mode.objects)),
        float(rng.state), positions, float(mode.elapsed),
    ]


def frame_end(mode: Any) -> None:
    ue.GameplayStatics.set_game_paused(False)
    mode.menu = "main"
    for enemy in mode.enemies:
        if enemy.is_valid():
            enemy.consume_movement_input_vector()


def positions(mode: Any) -> list[list[float]]:
    """Every monster's map position, to a thousandth of a unit."""
    return [[round(v, 3) for v in xy(enemy)] for enemy in mode.enemies]


async def run_frames(mode: Any, spec: dict[str, Any], tracing: bool) -> dict[str, Any]:
    """The frame comparison; `tracing` also keeps the monsters' positions after every frame."""
    runs = []
    for _ in range(spec["runs"]):
        frame_setup(mode, spec["seed"])
        await agent.frames(spec["settle"])
        frame_begin(mode)
        originals = time_unported()
        unported_seconds[0] = 0.0
        steps, gaps, trace = [], [], []
        last = ue.KismetSystemLibrary.get_frame_count()
        try:
            for _ in range(spec["frames"]):
                await agent.frames(1)
                now = ue.KismetSystemLibrary.get_frame_count()
                gaps.append(now - last)
                last = now
                steps.append(list(frame_step(mode, spec["dt"])))
                if tracing:
                    trace.append(positions(mode))
        finally:
            for cls, name, original in originals:
                setattr(cls, name, original)
        run = {"steps": steps, "gaps": gaps, "result": frame_result(mode), "unported": unported_seconds[0],
               "where": positions(mode)}
        if tracing:
            run["trace"] = trace
        frame_end(mode)
        runs.append(run)
    return {"runs": runs}


async def main(_args: list[str]) -> dict[str, Any]:
    spec = json.loads(Path(os.environ["BENCH_SPEC"]).read_text(encoding="utf-8"))
    parts = os.environ.get("BENCH_PARTS", "micro,frames").split(",")
    keep_going = bool(os.environ.get("BENCH_KEEP_GOING"))
    install_rng()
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
        campaign.load_level(mode, spec["map"], 3)
        await agent.frames(5)
    setup(mode)
    from doom import lighting

    results: dict[str, Any] = {
        "_python": sys.version,
        # A module Cython compiled loads from an extension (.pyd, .so); source and bytecode do not.
        "_compiled": str(getattr(sys.modules["doom.level"], "__file__", "")).endswith((".pyd", ".so")),
        "_loaded_from": str(getattr(sys.modules["doom.level"], "__file__", "")),
        "_engine": str(ue.KismetSystemLibrary.get_engine_version()),
        "_command_line": str(ue.KismetSystemLibrary.get_command_line()),
        "_lighting_supported": lighting.supported(),
    }
    here = sys.modules[__name__] if __name__ in sys.modules else None
    if "micro" in parts:
        for job in spec["benches"]:
            if job.get("prepare"):
                await PREPARE[job["prepare"]](mode, spec["seed"])
            function = globals()["bench_" + job["name"]] if here is None else getattr(here, "bench_" + job["name"])
            best, checksum = None, 0.0
            try:
                for _ in range(3):
                    seconds, checksum = function(mode, job["count"])
                    best = seconds if best is None else min(best, seconds)
            except Exception:
                if not keep_going:
                    raise
                results[job["name"]] = {"error": traceback.format_exc()}
                continue
            results[job["name"]] = {"seconds": best, "count": job["count"], "checksum": checksum}
    if "frames" in parts:
        try:
            results["_frame"] = await run_frames(mode, spec["frame"], "trace" in parts)
        except Exception:
            if not keep_going:
                raise
            results["_frame_error"] = traceback.format_exc()
    return results
