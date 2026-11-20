"""Live sector boundary walls and invisible sky ceiling collision."""

from doom.level import LevelRuntime


def ceiling(mode: LevelRuntime, index: int) -> float:
    offset = 0.0
    if index in mode.doors:
        offset = mode.doors[index].height
    elif index in mode.ceilings:
        offset = mode.ceilings[index].offset
    return mode.data.sectors[index].ceiling + offset
