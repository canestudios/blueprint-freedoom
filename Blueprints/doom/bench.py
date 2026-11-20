"""Micro-benchmarks: each one runs a game function `count` times and returns (seconds, checksum).

bench/python_bench.py runs the same loops over the Python game's functions; the checksums must agree, which
also checks that both implementations compute the same thing.

The second half (from `prepare_scene`) works on a level loaded with a seeded generator, and `frame_step`
drives whole frames of the game for the frame comparison.
"""

from doom import animation, campaign, common, console, geometry, lighting, rng, specials, visual, world
from doom.animation import WALK_STATES
from doom.data import IntermissionStats, Inventory
from doom.mode import DoomHangarMode
from doom.monsters import DoomDemon
from doom.player import DoomController, DoomMarine
from doom.world import DoomBarrel, DoomSprite

xs: list[float] = []
ys: list[float] = []
WEAPON_NAMES: list[str] = ["fist", "chainsaw", "pistol", "shotgun", "chaingun", "rocket", "plasma", "bfg"]
SPRITE_KEYS: list[str] = ["BAR1A0", "MEDIA0", "CLIPA0", "SHOTA0", "STIMA0", "SHELA0", "ARM1A0", "BON1A0"]
PICKUP_KINDS: list[int] = [2012, 2011, 2007, 2008, 2018, 2014, 2015, 2001]
TIC_SECONDS: float = 1 / 35
start_x: Global[float] = 0.0
start_y: Global[float] = 0.0
# Seconds each actor with a tick interval has waited since its last tick (the frame driver's own clock).
waited: dict[Actor, float] = {}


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


# -- the game on a seeded level -------------------------------------------------------------------------------


def marine_now() -> DoomMarine:
    return cast(DoomMarine, GameplayStatics.GetPlayerPawn(PlayerIndex=0))


def prepare_scene(mode: DoomHangarMode, seed: int) -> float:
    """A fresh E1M1 at skill 3 from a seeded generator, held by the title menu, the marine in god mode."""
    started = clock()
    rng.seed(seed)
    campaign.load_level(mode, "E1M1", 3, Inventory())
    mode.menu = "main"
    mode.testing = False
    ps = mode.primary()
    ps.god_mode = True
    controller = cast(DoomController, GameplayStatics.GetPlayerController(PlayerIndex=0))
    controller.automated = True
    x, y = common.xy(marine_now())
    start_x = x
    start_y = y
    return clock() - started


def scene_sum(mode: DoomHangarMode) -> float:
    """A checksum of the monsters' state, the number of objects and the generator's state."""
    total = 0.0
    for enemy in mode.enemies:
        total += enemy.health + 3 * enemy.reactiontime
        if enemy.awake:
            total += 1000
        if enemy.dead:
            total += 30000
    return float(rng._state) + 65537.0 * (len(mode.objects) + 1000.0 * total)


def first_item(mode: DoomHangarMode) -> DoomSprite:
    for obj in mode.objects:
        item = cast(DoomSprite, obj)
        if item is not None:
            return item
    return None


def lowest_door(mode: DoomHangarMode) -> int:
    best = -1
    for index in mode.doors:
        if best < 0 or index < best:
            best = index
    return best


def lift_sector(mode: DoomHangarMode) -> int:
    """The first sector tagged by a walk-over lift line (special 88)."""
    for line in mode.data.lines:
        if line.special == 88:
            found = specials.targets(mode, line)
            if found:
                return found[0]
    return -1


def bench_weapon_time(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += common.weapon_time(WEAPON_NAMES[i & 7])
    return clock() - started, total


def bench_sprite_material(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    for key in SPRITE_KEYS:
        common.sprite_material(mode, key, False, False)
    total = 0.0
    started = clock()
    for i in range(count):
        if common.sprite_material(mode, SPRITE_KEYS[i & 7], False, False) is not None:
            total += 1
    return clock() - started, total


def bench_show_sprite(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    item = first_item(mode)
    billboard = item.billboard
    for key in SPRITE_KEYS:
        common.sprite_material(mode, key, False, False)
    started = clock()
    for i in range(count):
        common.show_sprite(billboard, mode, SPRITE_KEYS[i & 7], False, 0.0, True, False)
    elapsed = clock() - started
    lift = SceneComponent.K2_GetComponentLocation(billboard).z - Actor.K2_GetActorLocation(item).z
    return elapsed, count + lift


def bench_ray(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    marine = marine_now()
    origin = Actor.K2_GetActorLocation(marine)
    ignore: list[Actor] = [marine]
    ends: list[Vector] = []
    for enemy in mode.enemies:
        ends.append(Actor.K2_GetActorLocation(enemy))
    n = len(ends)
    total = 0.0
    started = clock()
    for i in range(count):
        hit, point = common.ray(origin, ends[i % n], ignore)
        if hit == mode.enemies[i % n]:
            total += 1000
        elif hit is not None:
            total += 1
    return clock() - started, total


def bench_sees(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    marine = marine_now()
    n = len(mode.enemies)
    total = 0.0
    started = clock()
    for i in range(count):
        if mode.enemies[i % n].sees(marine):
            total += 1
    return clock() - started, total


def bench_closest_player(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    n = len(mode.enemies)
    total = 0.0
    started = clock()
    for i in range(count):
        if mode.closest_player(mode.enemies[i % n], True) is not None:
            total += 1
    return clock() - started, total


def bench_in_reach(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    n = len(mode.enemies)
    total = 0.0
    started = clock()
    for i in range(count):
        if mode.enemies[i % n].in_reach(mode.enemies[(i + 1) % n], True):
            total += 1
    return clock() - started, total


def bench_look(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    marine = marine_now()
    mode.sound_targets.clear()
    n = len(mode.enemies)
    total = 0.0
    started = clock()
    for i in range(count):
        if mode.enemies[i % n].look(mode, marine):
            total += 1
    return clock() - started, total


def bench_cross_lines(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    marine = marine_now()
    x = start_x
    y = start_y
    started = clock()
    for i in range(count):
        mode.cross_lines(
            KismetMathLibrary.MakeVector2D(x, y), KismetMathLibrary.MakeVector2D(x + (i & 15) - 8, y + 8), marine
        )
    return clock() - started, len(mode.triggered)


def bench_use(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    ps = mode.primary()
    started = clock()
    for i in range(count):
        mode.use(ps)
    return clock() - started, len(mode.switches) + len(mode.triggered)


def bench_squeeze(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    x, y = common.xy(marine_now())
    index = mode.sector_at(x, y)
    z = mode.sector_floor(index) + 40
    total = 0.0
    started = clock()
    for i in range(count):
        if specials.squeeze(mode, index, z, False):
            total += 1
    return clock() - started, total


def bench_refresh_all(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    no_sectors: list[int] = []
    started = clock()
    for i in range(count):
        geometry.refresh(mode, False, no_sectors)
    elapsed = clock() - started
    return elapsed, len(mode.wall_faces) + 1000 * len(mode.clearance_faces) + 1000000 * len(mode.sky_faces)


def bench_refresh_door(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    d = lowest_door(mode)
    door = mode.doors[d]
    before = mode.geo_version
    started = clock()
    for i in range(count):
        door.height = 0.0 if (i & 1) == 1 else 16.0
        mode.geo_dirty.add(d)
        geometry.refresh_changed(mode)
    elapsed = clock() - started
    door.height = 0.0
    mode.geo_dirty.add(d)
    geometry.refresh_changed(mode)
    return elapsed, mode.geo_version - before + 1000 * len(mode.geo_walls[d].items)


def bench_tick_materials(mode: DoomHangarMode, count: int) -> tuple[float, float]:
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


def bench_specials_tick(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    """A lift moving up and down for good (a perpetual lift) while every other mover stands still."""
    s = lift_sector(mode)
    mover = mode.movers[s]
    kind = mover.kind
    mover.kind = "perpetual"
    mover.active = True
    mover.offset = 0.0
    mover.goal = mover.target
    mover.high = 0.0
    mover.speed = 140.0
    mover.wait = 0.0
    total = 0.0
    started = clock()
    for i in range(count):
        specials.tick(mode, TIC_SECONDS)
        total += mover.offset
    elapsed = clock() - started
    mover.kind = kind
    mover.active = False
    mover.offset = 0.0
    mover.goal = 0.0
    if mover.actor is not None:
        Actor.K2_SetActorLocation(mover.actor, KismetMathLibrary.MakeVector(0.0, 0.0, 0.0), False, True)
    world.follow_floor(mode, s)
    geometry.refresh_changed(mode)
    return elapsed, total


def bench_aim_direction(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    marine = marine_now()
    total = 0.0
    started = clock()
    for i in range(count):
        direction = mode.aim_direction(marine, "pistol")
        total += direction.x + direction.y + direction.z
    return clock() - started, total


def bench_base_player(mode: DoomHangarMode, count: int) -> tuple[float, float]:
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


def bench_pickup(mode: DoomHangarMode, count: int) -> tuple[float, float]:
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


def bench_hurt(mode: DoomHangarMode, count: int) -> tuple[float, float]:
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


def bench_think(mode: DoomHangarMode, count: int) -> tuple[float, float]:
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


def tick_monsters(mode: DoomHangarMode, count: int) -> tuple[float, float]:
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
        Pawn.ConsumeMovementInputVector(enemy)
    return elapsed, scene_sum(mode)


def bench_tick_asleep(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    for enemy in mode.enemies:
        enemy.awake = False
    return tick_monsters(mode, count)


def bench_tick_awake(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    for enemy in mode.enemies:
        enemy.awake = True
    return tick_monsters(mode, count)


def bench_blast(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    """Barrel blasts at every barrel in turn; the barrels and monsters are made too tough to die."""
    barrels: list[DoomBarrel] = []
    for obj in mode.objects:
        barrel = cast(DoomBarrel, obj)
        if barrel is not None:
            barrel.health = 100000
            barrels.append(barrel)
    for enemy in mode.enemies:
        enemy.health = 100000
    n = len(barrels)
    started = clock()
    for i in range(count):
        mode.blast(barrels[i % n], 128.0, None)
    elapsed = clock() - started
    return elapsed, scene_sum(mode)


def bench_build(mode: DoomHangarMode, count: int) -> tuple[float, float]:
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


def bench_restart(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    started = clock()
    for i in range(count):
        mode.restart()
    elapsed = clock() - started
    mode.menu = "main"
    return elapsed, len(mode.objects) + 1000 * mode.total + 1000000 * mode.total_items


def bench_menu_rows(mode: DoomHangarMode, count: int) -> tuple[float, float]:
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


def bench_console_execute(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    """A console line, read without case or spaces, that toggles the automap power (an even count leaves it off)."""
    controller = cast(DoomController, GameplayStatics.GetPlayerController(PlayerIndex=0))
    total = 0.0
    started = clock()
    for i in range(count):
        total += len(console.execute(mode, " IDBEHOLD A ", controller))
    elapsed = clock() - started
    return elapsed, total + (1000 if mode.primary().all_map else 0)


def bench_console_apply(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    ps = mode.primary()
    total = 0.0
    started = clock()
    for i in range(count):
        total += len(console.apply(mode, ps, "idkfa", True))
    elapsed = clock() - started
    return elapsed, total + ps.armor + ps.cells + 10 * len(ps.weapons) + 100 * len(ps.keys)


def bench_current_ammo(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    ps = mode.primary()
    ps.weapon = "shotgun"
    total = 0.0
    started = clock()
    for i in range(count):
        total += campaign.current_ammo(mode.primary())
    return clock() - started, total


def bench_secret_total(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += campaign.secret_total(mode)
    return clock() - started, total


def bench_where_am_i(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += len(console.where_am_i(mode))
    return clock() - started, total


def bench_snapshot(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        state = campaign.snapshot(mode)
        total += len(state.objects) + 1000 * len(state.doors) + 1000000 * len(state.movers)
    return clock() - started, total


def bench_mover_values(mode: DoomHangarMode, count: int) -> tuple[float, float]:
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


def bench_intermission_stats(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    stats = IntermissionStats()
    started = clock()
    for i in range(count):
        stats = campaign.intermission_stats(mode)
        total += len(stats.rows)
    elapsed = clock() - started
    for row in stats.rows:
        total += row.player + row.kills + row.items + row.secrets + row.kills_percent + row.items_percent
        total += row.secrets_percent + row.frags
        for victims in row.victims:
            total += victims
    total += stats.time + stats.par + len(stats.map) + (1 if stats.frags else 0)
    return elapsed, total


def bench_surface_normals(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    """The normals of the first 64 floor polygons of the map, as one section (fans of triangles)."""
    vertices: list[Vector] = []
    triangles: list[int] = []
    for polygon in mode.data.polygons[:64]:
        base = len(vertices)
        for p in polygon.points:
            vertices.append(common.vec(p.x, p.y, mode.sector_floor(polygon.sector)))
        for i in range(1, len(polygon.points) - 1):
            triangles.append(base)
            triangles.append(base + i)
            triangles.append(base + i + 1)
    total = 0.0
    normals: list[Vector] = []
    started = clock()
    for i in range(count):
        normals = lighting.surface_normals(vertices, triangles)
        total += len(normals)
    elapsed = clock() - started
    for n in normals:
        total += n.x + 2 * n.y + 3 * n.z
    return elapsed, total


SECTOR_SPECIALS: list[int] = [1, 2, 3, 8, 12, 13, 17]


def bench_sector_factor(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += lighting.sector_factor(SECTOR_SPECIALS[i % 7], i * 0.01, (i & 31) * 1.37)
    return clock() - started, total


def bench_hash_noise(mode: DoomHangarMode, count: int) -> tuple[float, float]:
    total = 0.0
    started = clock()
    for i in range(count):
        total += lighting.hash_noise(i * 0.37)
    return clock() - started, total


# -- whole frames ----------------------------------------------------------------------------------------------


def frame_setup(mode: DoomHangarMode, seed: int) -> float:
    """E1M1 at skill 3 from a seeded generator, every monster awake, the marine at its start in god mode.

    The title menu holds the game while the engine runs a few frames (the things drop onto their floors);
    `frame_begin` then lets the game go.
    """
    started = clock()
    rng.seed(seed)
    campaign.load_level(mode, "E1M1", 3, Inventory())
    mode.menu = "main"
    mode.testing = False
    ps = mode.primary()
    ps.god_mode = True
    controller = cast(DoomController, GameplayStatics.GetPlayerController(PlayerIndex=0))
    controller.automated = True
    waited.clear()
    for enemy in mode.enemies:
        enemy.awake = True
    return clock() - started


def frame_begin(mode: DoomHangarMode) -> None:
    """Let the game go, and pause the engine so that no actor of the game ticks by itself: `frame_step` runs
    their ticks. The character movement of the monsters and of the marine keeps ticking (it is the engine's
    work, not the game's), so that they walk and fall as in a running game."""
    campaign.leave_menu(mode)
    mode.started = True
    for enemy in mode.enemies:
        ActorComponent.SetTickableWhenPaused(as_(CharacterMovementComponent, enemy.CharacterMovement), True)
    marine = marine_now()
    ActorComponent.SetTickableWhenPaused(as_(CharacterMovementComponent, marine.CharacterMovement), True)
    GameplayStatics.SetGamePaused(bPaused=True)


def frame_step(mode: DoomHangarMode, dt: float) -> tuple[float, float, float, float, float]:
    """One frame of the game: the game mode's tick, then every actor whose tick is enabled, as the engine
    would call them (an actor with a tick interval waits for it). Returns the seconds of the game mode, of
    the monsters, of the other actors (their tick calls only) and of the marines, and how many other actors
    ticked."""
    t0 = clock()
    mode.tick(dt)
    t1 = clock()
    for enemy in mode.enemies:
        if valid(enemy):
            if Actor.IsActorTickEnabled(enemy):
                enemy.tick(dt)
    t2 = clock()
    others = 0.0
    ticked = 0
    for obj in mode.objects:
        if not valid(obj) or isinstance(obj, DoomDemon):
            continue
        if Actor.IsActorTickEnabled(obj):
            delta = dt
            due = True
            interval = Actor.GetActorTickInterval(obj)
            if interval > 0:
                so_far, known = waited.find(obj)
                so_far += dt
                if so_far + 1e-6 < interval:
                    waited[obj] = so_far
                    due = False
                else:
                    waited[obj] = 0.0
                    delta = so_far
            if due:
                barrel = cast(DoomBarrel, obj)
                sprite = cast(DoomSprite, obj)
                s0 = clock()
                if barrel is not None:
                    barrel.tick(delta)
                elif sprite is not None:
                    sprite.tick(delta)
                others += clock() - s0
                ticked += 1
    t3 = clock()
    for marine in mode.marines():
        marine.tick(dt)
    t4 = clock()
    return t1 - t0, t2 - t1, others, t4 - t3, float(ticked)


def frame_result(mode: DoomHangarMode) -> tuple[float, float, float, float, float, float, float, float]:
    """What the scene came to: kills, monsters awake, dead, their health, objects, the generator's state,
    the monsters' positions (rounded map units, summed) and the game mode's clock."""
    awake = 0
    dead = 0
    health = 0
    positions = 0.0
    for enemy in mode.enemies:
        if enemy.awake:
            awake += 1
        if enemy.dead:
            dead += 1
        health += enemy.health
        x, y = common.xy(enemy)
        positions += round(x) + round(y)
    return (
        float(mode.kills), float(awake), float(dead), float(health), float(len(mode.objects)),
        float(rng._state), positions, mode.elapsed,
    )


def frame_end(mode: DoomHangarMode) -> None:
    GameplayStatics.SetGamePaused(bPaused=False)
    mode.menu = "main"
    for enemy in mode.enemies:
        if valid(enemy):
            Pawn.ConsumeMovementInputVector(enemy)
