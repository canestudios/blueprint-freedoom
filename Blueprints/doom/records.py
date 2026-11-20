"""The level's moving parts: what the Python game keeps in dicts it changes in place.

They are objects, not structs: a door found in `mode.doors` and changed is the door the mode holds, as a
Python dict is. A struct would be a copy.
"""

from doom.data import Side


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


class Bucket(Object):
    """The faces of the level that share a texture, a light level and a mesh group: one mesh section."""

    texture: str
    level: int  # the light level, 0 to 255
    moving: int  # the mesh group: -1 static, else a door's sector or FLOOR_KEY / CEILING_KEY + sector
    si: int
    wall_index: int
    masked: bool
    collision: bool
    verts: list[Vector]
    tris: list[int]
    uv: list[Vector2D]


class WallFace(Object):
    """An upper or lower wall between two sectors, rebuilt whenever one of them moves."""

    side: Side
    a: Vector2D
    b: Vector2D
    si: int
    oi: int
    upper: bool
    line: int
    texture: str
    material: MaterialInstanceDynamic
    light: float
    built: bool  # the bounds below are the ones the mesh section was built with
    low: float
    high: float
    top: float


class ClearanceFace(Object):
    """An invisible wall that closes an opening lower than a marine (Doom's 56 units of headroom)."""

    a: Vector2D
    b: Vector2D
    si: int
    oi: int
    blocked: bool
    low: float
    high: float


class SkyFace(Object):
    sector: int
    points: list[Vector2D]
    built: bool
    height: float
