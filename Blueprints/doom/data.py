"""The records the game passes around: what the Python game keeps in tuples and dicts.

A Blueprint container cannot hold another container, so a list kept inside a map is wrapped in a struct
(`FrameList`, `IntList`...).
"""


class Frame(Struct):
    key: str  # a frame letter, or a full lump name
    tics: int  # how long it shows, in game tics; -1 holds forever


class FrameList(Struct):
    frames: list[Frame]


class ActionFrame(Struct):
    letter: str
    tics: int
    strikes: bool  # the monster shoots, bites or charges as this frame begins


class ActionList(Struct):
    frames: list[ActionFrame]


class Flash(Struct):
    lump: str
    first: int  # the tic of the cycle at which it appears
    tics: int


class FlashList(Struct):
    items: list[Flash]


class IntList(Struct):
    items: list[int]


class ProjectileStates(Struct):
    flight: list[Frame]
    impact: list[Frame]


class SpriteView(Struct):
    key: str
    flipped: bool


class SpriteInfo(Struct):
    width: int
    height: int
    left: int
    top: int
