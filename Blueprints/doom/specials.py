"""Vanilla Doom linedef actions, implemented through native procedural mesh movement."""

from doom import campaign, world
from doom.common import SCALE, TIC, vec, xy
from doom.data import IntList, Line
from doom.level import LevelRuntime
from doom.mode import DoomHangarMode
from doom.monsters import DoomDemon
from doom.player import DoomMarine
from doom.records import Ceiling, Door, Mover
from doom.rules import (
    BARREL_HEIGHT,
    CRUSHERS,
    EXIT_SPECIALS,
    ITEM_HEIGHT,
    LOCKS,
    MANUAL_DOORS,
    MARINE_HEIGHT,
    MONSTER_HEIGHT,
    SECRET_EXITS,
    SLOWING_CRUSHERS,
)
from doom.world import DoomBarrel, DoomSprite

# Activation is kept separate from the action: a walk trigger is not a use switch.
WALK: set[int] = {
    2, 3, 4, 5, 8, 10, 12, 13, 16, 17, 19, 22, 25, 30, 35, 36, 37, 38, 39, 40, 44, 52, 53, 54, 56, 57, 58, 59,
    72, 73, 74, 75, 76, 77, 79, 80, 81, 82, 83, 84, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 100,
    104, 105, 106, 107, 108, 109, 110, 119, 120, 121, 124, 125, 126, 128, 129, 130, 141,
}
SHOOT: set[int] = {24, 46, 47}
REPEAT: set[int] = {
    1, 26, 27, 28, 42, 43, 45, 46, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 72, 73, 74, 75, 76, 77, 79, 80,
    81, 82, 83, 84, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 105, 106, 107, 114, 115, 116, 117,
    120, 123, 126, 128, 129, 132, 134, 136, 138, 139,
}
GROUPS: dict[str, IntList] = {
    "door_open": IntList([2, 31, 32, 33, 34, 46, 61, 86, 103, 106, 109, 112, 115, 118, 133, 134, 135, 136, 137, 99]),
    "door_close": IntList([3, 42, 75, 107, 110, 113, 116]),
    "door_wait": IntList([1, 4, 26, 27, 28, 29, 63, 90, 105, 108, 111, 114, 117]),
    "door_close_wait": IntList([16, 76]),
    "floor_raise": IntList([5, 24, 64, 91, 101]),
    "floor_lower": IntList([19, 45, 83, 102]),
    "floor_lowest": IntList([23, 38, 60, 82]),
    "floor_turbo_lower": IntList([36, 70, 71, 98]),
    "floor_change_lower": IntList([37, 84]),
    "floor_next": IntList([18, 20, 22, 47, 68, 69, 95, 119, 128]),
    "floor_turbo_raise": IntList([129, 130, 131, 132]),
    "floor_24": IntList([58, 59, 66, 92, 93]),
    "floor_32": IntList([14, 67]),
    "floor_texture": IntList([30, 96]),
    "floor_crush": IntList([55, 56, 65, 94]),
    "lift": IntList([10, 21, 62, 88, 120, 121, 122, 123]),
    "perpetual_lift": IntList([53, 87]),
    "stop_lift": IntList([54, 89]),
    "stairs": IntList([7, 8, 100, 127]),
    "donut": IntList([9]),
    "crush": IntList([6, 25, 49, 73, 77, 141]),
    "ceiling_lower": IntList([41, 43, 44, 72]),
    "ceiling_raise": IntList([40]),
    "stop_crush": IntList([57, 74]),
    "teleport": IntList([39, 97, 125, 126]),
    "light": IntList([12, 13, 17, 35, 79, 80, 81, 104, 138, 139]),
}
ACTIONS: dict[int, Name] = {}  # identifiers: a Name compares and copies as a number
# The door actions, which Python finds by their prefix (`action.startswith("door_")`): a Name has no text.
DOOR_ACTIONS: set[Name] = set()
for group in GROUPS:
    for number in GROUPS[group].items:
        ACTIONS[number] = group
    if group.startswith("door_"):
        DOOR_ACTIONS.add(group)
FAST: set[int] = {36, 70, 71, 77, 98}
for fast in range(99, 138):
    FAST.add(fast)


def targets(mode: LevelRuntime, line: Line) -> list[int]:
    found: list[int] = []
    if line.special in MANUAL_DOORS and line.left != 65535:
        found.append(mode.data.sides[line.left].sector)
        return found
    for i, sector in enumerate(mode.data.sectors):
        if line.tag and sector.tag == line.tag:
            found.append(i)
    return found


def plan(mode: LevelRuntime) -> None:
    # All floors get their own native mesh group: stairs/donut propagation can reach untagged sectors.
    for i, sector in enumerate(mode.data.sectors):
        low = sector.floor
        for n in mode.neighbours(i):
            low = min(low, mode.data.sectors[n].floor)
        mover = Mover()
        mover.actor = None
        mover.kind = "floor"
        mover.speed = 35.0
        mover.target = low - sector.floor
        mover.offset = 0.0
        mover.goal = 0.0
        mover.wait = 0.0
        mover.active = False
        mode.movers[i] = mover
    door_sectors: set[int] = set()
    for i, sector in enumerate(mode.data.sectors):
        if sector.floor == sector.ceiling:
            door_sectors.add(i)
    ceiling_sectors: set[int] = set()
    for line in mode.data.lines:
        action = ACTIONS.get(line.special, "")
        if action in DOOR_ACTIONS:
            for target in targets(mode, line):
                door_sectors.add(target)
        if action in ("crush", "ceiling_lower", "ceiling_raise", "stop_crush"):
            for target in targets(mode, line):
                ceiling_sectors.add(target)
    for d in door_sectors:
        sector = mode.data.sectors[d]
        lowest = sector.ceiling + 128
        first = True
        for n in mode.neighbours(d):
            adjacent = mode.data.sectors[n].ceiling
            if first or adjacent < lowest:
                lowest = adjacent
            first = False
        door = Door()
        door.actor = None
        door.height = 0.0
        door.target = lowest - sector.ceiling - 4
        door.opened = False
        door.timer = 0.0
        door.closed = 0.0
        door.speed = 80.0
        door.reopen = False
        mode.doors[d] = door
    for c in ceiling_sectors:
        if c in door_sectors:
            continue
        sector = mode.data.sectors[c]
        ceiling = Ceiling()
        ceiling.actor = None
        ceiling.offset = 0.0
        ceiling.goal = 0.0
        ceiling.speed = 35.0
        ceiling.active = False
        ceiling.low = sector.floor + 8 - sector.ceiling
        ceiling.high = 0.0
        ceiling.cycle = False
        ceiling.crush = False
        ceiling.slows = False
        ceiling.base_speed = 35.0
        mode.ceilings[c] = ceiling


def activate(mode: DoomHangarMode, index: int, activation: str = "use", who: DoomMarine = None) -> bool:
    """Trigger a linedef special for marine `who` (the player at this machine when None)."""
    ps = who.doom_state() if who is not None else mode.primary()
    line = mode.data.lines[index]
    special = line.special
    if (activation == "walk") != (special in WALK) and special not in SHOOT:
        return False
    if special in SHOOT and activation != "shoot":
        return False
    if activation == "shoot" and special not in SHOOT:
        return False
    if index in mode.triggered and special not in REPEAT:
        return False
    if special in (125, 126):
        # These teleporters are monster-only in the original game.
        return False
    colour = LOCKS.get(special, "")
    if colour != "" and (ps is None or colour not in ps.keys):
        mode.tell(ps, "YOU NEED THE " + colour.upper() + " KEY", 2.0)
        mode.sound("DSNOWAY", who=ps)
        return False
    if special in EXIT_SPECIALS:
        campaign.finish_level(mode, special in SECRET_EXITS)
        mode.triggered.add(index)
        return True
    action = ACTIONS.get(special, "")
    indices = targets(mode, line)
    if action == "" or not indices:
        return False
    if action == "teleport":
        traveller: DoomMarine = None
        if ps is not None:
            traveller = cast(DoomMarine, PlayerState.GetPawn(ps))
        moved = teleport(mode, indices, traveller)
        if moved and special not in REPEAT:
            mode.triggered.add(index)
        return moved
    for i in indices:
        sector = mode.data.sectors[i]
        base = sector.floor
        # Floors and ceilings of the sectors around: lowest and highest, and the nearest below and above.
        low_floor = base
        high_floor = base
        below = base
        has_below = False
        above = base
        has_above = False
        low_ceiling = sector.ceiling
        high_ceiling = sector.ceiling
        first = True
        for n in mode.neighbours(i):
            f = mode.data.sectors[n].floor
            c = mode.data.sectors[n].ceiling
            low_floor = min(low_floor, f)
            high_floor = max(high_floor, f)
            if f < base and (not has_below or f > below):
                below = f
                has_below = True
            if f > base and (not has_above or f < above):
                above = f
                has_above = True
            low_ceiling = min(low_ceiling, c)
            high_ceiling = c if first else max(high_ceiling, c)
            first = False
        if action in DOOR_ACTIONS:
            door = mode.doors.get(i)
            if door is None:
                continue
            door.speed = 280.0 if special in FAST else 80.0
            door.stays = action == "door_close"  # a blocked closing door reopens, except these
            door.closed = sector.floor - sector.ceiling
            if action in ("door_close", "door_close_wait"):
                door.opened = False
                door.reopen = action == "door_close_wait"
                door.timer = 30.0
            else:
                door.opened = True
                door.timer = math.inf if action == "door_open" else 4.0
                door.reopen = False
            mode.sound("DSDOROPN" if door.opened else "DSDORCLS")
        elif action in ("crush", "ceiling_lower", "ceiling_raise", "stop_crush"):
            ceiling = mode.ceilings.get(i)
            if ceiling is None:
                continue
            ceiling.active = action != "stop_crush"
            ceiling.cycle = action == "crush"
            ceiling.base_speed = 70.0 if special in (6, 77) else 35.0
            ceiling.speed = ceiling.base_speed
            ceiling.crush = special in CRUSHERS
            ceiling.slows = special in SLOWING_CRUSHERS
            if action == "ceiling_raise":
                ceiling.goal = high_ceiling - sector.ceiling
            else:
                ceiling.goal = ceiling.low
            if special == 40:
                lowered = mode.movers[i]
                lowered.goal = low_floor - base
                lowered.active = True
        elif action == "stairs":
            build_stairs(mode, i, 16 if special in (100, 127) else 8)
        elif action == "donut":
            donut(mode, i)
        elif action == "light":
            # Plain unlit rendering intentionally has no sector brightness modulation.
            pass
        else:
            mover = mode.movers[i]
            if action == "stop_lift":
                mover.active = False
                continue
            target = base
            if action == "floor_lower":
                target = below if has_below else base
            elif action in ("floor_lowest", "floor_change_lower", "lift", "perpetual_lift"):
                target = low_floor
            elif action == "floor_turbo_lower":
                target = below if has_below else base
                if target != base:
                    target += 8
            elif action in ("floor_next", "floor_turbo_raise"):
                target = above if has_above else base
            elif action in ("floor_raise", "floor_crush"):
                target = low_ceiling - (8 if action == "floor_crush" else 0)
            elif action in ("floor_24", "floor_32"):
                target = base + (24 if action == "floor_24" else 32)
            elif action == "floor_texture":
                shortest = 24
                found = False
                for boundary in mode.data.lines:
                    if boundary.left != 65535:
                        for side_index in [boundary.left, boundary.right]:
                            data = mode.data.sides[side_index]
                            if data.sector == i and data.lower in mode.data.textures:
                                height = mode.data.textures[data.lower].h
                                if not found or height < shortest:
                                    shortest = height
                                    found = True
                target = base + shortest
            else:
                continue
            mover.target = target - base
            mover.goal = target - base
            mover.active = True
            mover.kind = "lift" if action == "lift" else "perpetual" if action == "perpetual_lift" else "floor"
            mover.speed = 280.0 if special in (120, 121, 122, 123) else 140.0 if special in FAST or action == "lift" else 35.0
            mover.high = high_floor - base
            mover.wait = 0.0
            mode.sound("DSPSTART" if action == "lift" else "DSSTNMOV")
    if special not in REPEAT:
        mode.triggered.add(index)
    campaign.set_switch(mode, index, special in REPEAT)
    return True


def build_stairs(mode: DoomHangarMode, first: int, step: int) -> None:
    seen: set[int] = set()
    index = first
    height = mode.data.sectors[first].floor
    texture = mode.data.sectors[first].floor_tex
    while index not in seen:
        seen.add(index)
        height += step
        mover = mode.movers[index]
        target = height - mode.data.sectors[index].floor
        mover.goal = target
        mover.target = target
        mover.active = True
        mover.speed = 140.0 if step == 16 else 8.75
        candidate = -1
        for line in mode.data.lines:
            if line.left == 65535:
                continue
            right = mode.data.sides[line.right].sector
            left = mode.data.sides[line.left].sector
            if candidate < 0 and right == index and left not in seen and mode.data.sectors[left].floor_tex == texture:
                candidate = left
        if candidate < 0:
            break
        index = candidate


def donut(mode: DoomHangarMode, index: int) -> None:
    ring = -1
    for n in mode.neighbours(index):
        if ring < 0:
            ring = n
    if ring < 0:
        return
    outside = -1
    for n in mode.neighbours(ring):
        if outside < 0 and n != index:
            outside = n
    if outside < 0:
        return
    height = mode.data.sectors[outside].floor
    for i in [index, ring]:
        target = height - mode.data.sectors[i].floor
        mover = mode.movers[i]
        mover.goal = target
        mover.target = target
        mover.active = True
        mover.speed = 17.5


def teleport(mode: DoomHangarMode, indices: list[int], player: DoomMarine = None) -> bool:
    for thing in mode.data.things:
        if thing.kind != 14 or mode.sector_at(thing.x, thing.y) not in indices:
            continue
        if player is None:
            player = cast(DoomMarine, GameplayStatics.GetPlayerPawn(PlayerIndex=0))
        if player is None:
            return False
        x = float(thing.x)
        y = float(thing.y)
        px, py = xy(player)
        mode.effect("teleport", vec(px, py, mode.floor(px, py)))
        ahead = math.radians(thing.angle)
        mode.effect("teleport", vec(x + 20 * math.cos(ahead), y + 20 * math.sin(ahead), mode.floor(x, y)))
        mode.warp(player, x, y, thing.angle)
        for enemy in mode.enemies:
            if not enemy.dead:
                ex, ey = xy(enemy)
                if math.hypot(ex - x, ey - y) < 35:
                    enemy.hurt(10000)
        ps = player.doom_state()
        if ps is not None:
            ps.last_xy = KismetMathLibrary.MakeVector2D(x, y)
            ps.has_last_xy = True
        mode.sound("DSTELEPT", at=Actor.K2_GetActorLocation(player))
        return True
    return False


def hurt_tic(mode: LevelRuntime, dt: float) -> bool:
    """Is this frame one where Doom's `leveltime & 3 == 0` lets a crusher hurt (every fourth tic)?"""
    quarter = 4 * TIC
    return int(mode.level_clock / quarter) != int((mode.level_clock - dt) / quarter)


def crush_hit(mode: DoomHangarMode, thing: Actor, hurt: bool) -> None:
    """A live thing no longer fits: a crusher on its hurting tic deals 10 damage and draws blood."""
    if hurt:
        mode.effect("blood", Actor.K2_GetActorLocation(thing))
        marine = cast(DoomMarine, thing)
        demon = cast(DoomDemon, thing)
        barrel = cast(DoomBarrel, thing)
        if marine is not None:
            mode.hurt(10, marine, None, True)
        elif demon is not None:
            demon.hurt(10)
        elif barrel is not None:
            barrel.hurt(10)


def squeeze(mode: DoomHangarMode, index: int, ceiling_z: float, crush: bool) -> bool:
    """Check what still fits in sector `index` with its ceiling at `ceiling_z`.

    Corpses that no longer fit become gibs and dropped items vanish. True when a live thing no longer fits;
    a crusher then deals 10 damage to it every fourth tic (`mode.crush_now`, set once per frame).
    """
    gap = ceiling_z - mode.sector_floor(index)
    if gap >= 110:
        return False
    blocked = False
    hurt = crush and mode.crush_now
    for marine in mode.marines():
        ps = marine.doom_state()
        if ps is not None and not ps.dead and not ps.noclip and gap < MARINE_HEIGHT:
            mx, my = xy(marine)
            if mode.sector_at(mx, my) == index:
                blocked = True
                crush_hit(mode, marine, hurt)
    for obj in mode.objects:
        if not valid(obj):
            continue
        demon = cast(DoomDemon, obj)
        barrel = cast(DoomBarrel, obj)
        sprite = cast(DoomSprite, obj)
        ox, oy = xy(obj)
        if demon is not None:
            if demon.gibbed or mode.sector_at(ox, oy) != index:
                continue
            height = MONSTER_HEIGHT.get(demon.type_id, 56)
            if demon.dead:
                if gap < height // 4:
                    demon.gib()
            elif gap < height:
                blocked = True
                crush_hit(mode, demon, hurt)
        elif barrel is not None:
            if not barrel.exploded and gap < BARREL_HEIGHT and mode.sector_at(ox, oy) == index:
                blocked = True
                crush_hit(mode, barrel, hurt)
        elif (
            sprite is not None
            and sprite.dropped
            and not sprite.taken
            and gap < ITEM_HEIGHT
            and mode.sector_at(ox, oy) == index
        ):
            Actor.K2_DestroyActor(sprite)
    return blocked


def tick(mode: DoomHangarMode, dt: float) -> None:
    for index, mover in mode.movers.items():
        if not mover.active:
            continue
        offset = mover.offset
        goal = mover.goal
        if offset != goal:
            step = mover.speed * dt
            mover.offset = min(goal, offset + step) if goal > offset else max(goal, offset - step)
            mode.geo_dirty.add(index)
            world.follow_floor(mode, index)
            if mover.actor:
                Actor.K2_SetActorLocation(
                    mover.actor, KismetMathLibrary.MakeVector(0.0, 0.0, mover.offset * SCALE), False, True
                )
            if mover.offset == goal:
                mode.sound("DSPSTOP")
                if mover.kind in ("lift", "perpetual"):
                    mover.wait = 3.0
                else:
                    mover.active = False
        elif mover.kind in ("lift", "perpetual"):
            mover.wait -= dt
            if mover.wait <= 0:
                if mover.kind == "lift":
                    if goal == 0:
                        mover.active = False
                    else:
                        mover.goal = 0.0
                else:
                    mover.goal = mover.high if goal == mover.target else mover.target
    for index, ceiling in mode.ceilings.items():
        if not ceiling.active:
            continue
        offset = ceiling.offset
        goal = ceiling.goal
        step = ceiling.speed * dt
        new = min(goal, offset + step) if goal > offset else max(goal, offset - step)
        if new < offset:  # what no longer fits is crushed, or holds a non-crusher back
            squeezed = squeeze(mode, index, mode.data.sectors[index].ceiling + new, ceiling.crush)
            if squeezed and not ceiling.crush:
                continue
            if squeezed and ceiling.slows:
                ceiling.speed = ceiling.base_speed / 8
        ceiling.offset = new
        mode.geo_dirty.add(index)
        if ceiling.actor:
            Actor.K2_SetActorLocation(
                ceiling.actor, KismetMathLibrary.MakeVector(0.0, 0.0, ceiling.offset * SCALE), False, True
            )
        if ceiling.offset == goal:
            ceiling.speed = ceiling.base_speed
            if ceiling.cycle:
                ceiling.goal = ceiling.high if goal == ceiling.low else ceiling.low
            else:
                ceiling.active = False


def boss_death(mode: DoomHangarMode, enemy: DoomDemon) -> None:
    expected: dict[str, str] = {"E1M8": "BOSS", "E2M8": "CYBR", "E3M8": "SPID", "E4M6": "CYBR", "E4M8": "SPID"}
    if expected.get(mode.marker, "") != enemy.prefix:
        return
    for other in mode.enemies:
        if not other.dead and other.prefix == enemy.prefix:
            return
    if mode.marker in ("E2M8", "E3M8"):
        campaign.finish_level(mode)
        return
    for i, sector in enumerate(mode.data.sectors):
        if sector.tag != 666:
            continue
        if mode.marker == "E4M6" and i in mode.doors:
            mode.open_door(i)
            mode.doors[i].timer = math.inf
        else:
            lowest = sector.floor
            for n in mode.neighbours(i):
                lowest = min(lowest, mode.data.sectors[n].floor)
            mover = mode.movers[i]
            mover.goal = lowest - sector.floor
            mover.target = lowest - sector.floor
            mover.active = True
