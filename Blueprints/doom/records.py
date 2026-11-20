"""The level's moving parts: what the Python game keeps in dicts it changes in place.

They are objects, not structs: a door found in `mode.doors` and changed is the door the mode holds, as a
Python dict is. A struct would be a copy.
"""


class Door(Object):
    actor: Actor  # the DoomGeometry holding this sector's ceiling
    height: float  # how far the ceiling stands above the closed position
    target: float  # the height when open
    opened: bool
    timer: float
    closed: float  # the height when closed (the ceiling on the floor)
    speed: float
    reopen: bool
    stays: bool  # a plain `close` door: blocked, it does not reopen


class Mover(Object):
    actor: Actor
    kind: str  # floor, lift or perpetual
    speed: float
    target: float
    offset: float  # how far the floor stands from the map's height
    goal: float
    wait: float
    active: bool
    high: float


class Ceiling(Object):
    actor: Actor
    offset: float
    goal: float
    speed: float
    active: bool
    low: float
    high: float
    cycle: bool
    crush: bool
    slows: bool
    base_speed: float
