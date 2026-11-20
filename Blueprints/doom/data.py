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


class Sector(Struct):
    floor: int
    ceiling: int
    floor_tex: str
    ceiling_tex: str
    light: int
    special: int
    tag: int


class Side(Struct):
    x: int
    y: int
    upper: str
    lower: str
    middle: str
    sector: int


class Line(Struct):
    a: int
    b: int
    flags: int
    special: int
    tag: int
    right: int
    left: int


class Node(Struct):
    """A BSP node: its partition line and its two children (bit 15 marks a leaf)."""

    x: int
    y: int
    dx: int
    dy: int
    right: int
    left: int


class Seg(Struct):
    a: int
    b: int
    angle: int
    line: int
    side: int
    offset: int


class Leaf(Struct):
    count: int
    first: int


class Polygon(Struct):
    sector: int
    points: list[Vector2D]


class Thing(Struct):
    x: int
    y: int
    angle: int
    kind: int
    flags: int


class TexSize(Struct):
    w: int
    h: int


class StrList(Struct):
    items: list[str]


class WeaponInfo(Struct):
    idle: str
    ammo: str
    cost: int
    sound: str
    length: int
    pellets: int
    projectile: str
    speed: int
    damage: int
    radius: int


class AmmoPickup(Struct):
    ammo: str
    amount: int


class MonsterKind(Struct):
    prefix: str
    health: int
    attack_sound: str


class MonsterInfo(Struct):
    """A monster type as the AI uses it; speed is map units per think."""

    speed: int
    chase_tics: int  # tics between two thinks
    radius: int
    painchance: int
    reactiontime: int
    melee: bool  # has a melee attack
    missile: bool


class MatchRules(Struct):
    """What differs between the network game modes; the game state replicates the active one by name."""

    name: str
    weapons_stay: bool  # weapons stay on the floor, one pick-up per marine and life
    carry_inventory: bool  # a level change keeps health, armor, weapons and ammo (keys and powerups go)
    count_frags: bool  # the HUD and the intermission show the frags, and the limits end the level
    cheats: bool  # the cheat console works (vanilla netgames allow it only in co-op)
    stay_clips: int  # clips of ammo a weapon pick-up gives when weapons stay (2 in co-op, 5 in deathmatch)
    random_spawns: bool  # players (re)start at random deathmatch starts and telefrag what stands there
    item_respawn: bool  # altdeath: items come back 30 seconds after they were taken


class MapData(PrimaryDataAsset):
    """One map, baked from the extracted JSON by tools/bake.py (what the Python game reads as mode.data)."""

    marker: str
    sectors: list[Sector]
    sides: list[Side]
    lines: list[Line]
    vertices: list[Vector2D]
    nodes: list[Node]
    segs: list[Seg]
    leaves: list[Leaf]
    polygons: list[Polygon]
    things: list[Thing]
    bounds: list[float]
    textures: dict[str, TexSize]
    sprites: dict[str, SpriteInfo]
    source_sha256: str


class ManifestData(PrimaryDataAsset):
    """The data set: its maps, their titles and par times, and the sky colours the importer measured."""

    maps: list[str]
    map_names: dict[str, str]
    par_times: dict[str, int]
    sky_top: dict[str, LinearColor]
    source_sha256: str


class HeapItem(Struct):
    cost: float
    value: int


class SectorHit(Struct):
    x: float
    y: float
    sector: int


class IntPair(Struct):
    a: int
    b: int


class NoiseEdge(Struct):
    other: int
    line: int
    blocks: bool  # the line stops sound (two of them stop it for good)


class NoiseList(Struct):
    items: list[NoiseEdge]


class Portal(Struct):
    other: int
    x: float
    y: float


class PortalList(Struct):
    items: list[Portal]


class RoutePath(Struct):
    found: bool
    points: list[Vector2D]


class AnimatedMaterial(Struct):
    material: MaterialInstanceDynamic
    frames: list[str]
    phase: int


class ScrollMaterial(Struct):
    material: MaterialInstanceDynamic
    width: int


class Button(Struct):
    material: MaterialInstanceDynamic
    texture: str


class ButtonList(Struct):
    items: list[Button]


class SpriteList(Struct):
    items: list[DoomSprite]


class RespawnEntry(Struct):
    due: float
    item: DoomSprite


class Inventory(Struct):
    """What a marine takes to the next map (`kept` false: nothing, a fresh start)."""

    kept: bool
    god_mode: bool
    health: int
    armor: int
    bullets: int
    shells: int
    rockets: int
    cells: int
    weapon: str
    backpack: bool
    berserk: bool
    armor_type: int
    all_map: bool
    weapons: list[str]
    powers: list[float]


class Temper(Struct):
    eager: int  # map units within which the monster always fires
    cap: float  # the highest chance that it holds fire, far away
