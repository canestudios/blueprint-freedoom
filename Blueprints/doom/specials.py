"""Vanilla Doom linedef actions, implemented through native procedural mesh movement."""

from doom.common import TIC
from doom.data import IntList, Line
from doom.level import LevelRuntime
from doom.records import Ceiling, Door, Mover
from doom.rules import MANUAL_DOORS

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
ACTIONS: dict[int, str] = {}
for group in GROUPS:
    for number in GROUPS[group].items:
        ACTIONS[number] = group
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
        if action.startswith("door_"):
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


def hurt_tic(mode: LevelRuntime, dt: float) -> bool:
    """Is this frame one where Doom's `leveltime & 3 == 0` lets a crusher hurt (every fourth tic)?"""
    quarter = 4 * TIC
    return int(mode.level_clock / quarter) != int((mode.level_clock - dt) / quarter)
