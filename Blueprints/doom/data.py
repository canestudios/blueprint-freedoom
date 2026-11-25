"""The records the game passes around: what the Python game keeps in tuples and dicts.

A Blueprint container cannot hold another container, so a list kept inside a map is wrapped: in an object when
a table of constants holds it (`FrameList`, `ActionList`, `FlashList`), as a map gives a struct value out as a copy
and an object as a reference; in a struct when the game fills the map as it runs (`IntList`, `ButtonList`), where a
key not there yet reads as an empty list, as Python's `get(key, [])` and `setdefault` give.
"""


class Frame(Struct):
    key: str  # a frame letter, or a full lump name
    tics: int  # how long it shows, in game tics; -1 holds forever


class FrameList(Object):
    frames: list[Frame]


class ActionFrame(Struct):
    letter: str
    tics: int
    strikes: bool  # the monster shoots, bites or charges as this frame begins


class ActionList(Object):
    frames: list[ActionFrame]


class Flash(Struct):
    lump: str
    first: int  # the tic of the cycle at which it appears
    tics: int


class FlashList(Object):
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
    """A BSP node: its partition line and its two children (bit 15 marks a leaf). The line is kept as reals: it
    is only ever used in real arithmetic, which would convert an integer at every read (whole numbers, exact)."""

    x: float
    y: float
    dx: float
    dy: float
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
    # The mean colour of a glowing texture's glowing pixels (lighting.panel_colour), measured by the bake from
    # the texture's PNG: a Blueprint cannot read a PNG. A texture without any is absent.
    panel_colours: dict[str, LinearColor]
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


class Slider(Struct):
    """A lighting slider of the menu: its row, its key, its steps and the neutral one."""

    label: str
    key: str
    steps: list[float]
    neutral: int


class RequiredSetting(Struct):
    """A console variable the lit mode needs, its value, and the project setting that sets it."""

    cvar: str
    value: int
    label: str


class GlowClass(Struct):
    """Textures that glow in the lit mode: (category, strength, chroma weight, threshold, band, name patterns)."""

    name: str
    strength: float
    chroma: float
    threshold: float
    band: float
    patterns: list[str]


class LiquidClass(Struct):
    """Liquids and fire: glow (as GlowClass), then the gloss Lumen reflects (roughness, specular)."""

    name: str
    strength: float
    chroma: float
    threshold: float
    band: float
    roughness: float
    specular: float
    patterns: list[str]


class SurfaceSpec(Struct):
    """What `lighting.surface_class` gives: glow strength, chroma weight, threshold, band, roughness, specular."""

    strength: float
    chroma: float
    threshold: float
    band: float
    roughness: float
    specular: float


class ThingLight(Struct):
    """A thing's light: colour, intensity in units, attenuation radius in cm, flicker 0..1."""

    colour: LinearColor
    units: float
    radius: float
    flicker: float


class ProjectileLight(Struct):
    """A projectile's light: colour, intensity in units, attenuation radius in cm."""

    colour: LinearColor
    units: float
    radius: float


class MuzzleLight(Struct):
    """A weapon's muzzle flash: colour, units, radius, seconds."""

    colour: LinearColor
    units: float
    radius: float
    seconds: float


class PanelSpot(Struct):
    """A candidate panel light (Python's tuple): units, place, colour, radius."""

    units: float
    x: float
    y: float
    z: float
    colour: LinearColor
    radius: float


class MoverRef(Struct):
    """One moving sector of `geometry.mover_order` (Python's (kind, index) tuple)."""

    kind: Name  # door, floor or ceiling
    index: int


class HostOptions(Struct):
    """What the host chose for the network game (the clients read the mode from the game state)."""

    match: str  # coop, deathmatch or altdeath
    fraglimit: int  # 0: none
    timelimit: float  # minutes, 0: none
    monsters: bool
    map: str


class IntermissionRow(Struct):
    """One marine's line of the network intermission (Python's dict of a row)."""

    player: int
    kills: int
    items: int
    secrets: int
    kills_percent: int
    items_percent: int
    secrets_percent: int
    frags: int
    victims: list[int]  # deathmatch: how often it killed each marine (by start)


class IntermissionStats(Struct):
    """The network intermission (Python's dict): the rows, the time, the par (0: none) and whether frags count."""

    map: str
    rows: list[IntermissionRow]
    time: int
    par: int
    frags: bool


class BeholdPower(Struct):
    """What IDBEHOLD<letter> toggles. Python names the player state's field; the port's powers are indices into
    `DoomPlayerState.power_until` (state.INVULNERABILITY...)."""

    power: int
    seconds: float
    name: str


# -- saved games ---------------------------------------------------------------------------------------------


class DoorState(Struct):
    """A door of a save: Python writes the door's dict without its actor."""

    height: float
    target: float
    opened: bool
    timer: float
    closed: float
    speed: float
    reopen: bool
    stays: bool


class MoverState(Struct):
    kind: Name
    speed: float
    target: float
    offset: float
    goal: float
    wait: float
    active: bool
    high: float


class CeilingState(Struct):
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


class SavedThing(Struct):
    """One object of a save: Python writes {role, id, position, hidden, owner_id, fields}, where `fields` holds
    those of its list that the object has. Here every field of that list is a member, and each kind of object
    fills its own (campaign.object_fields); "attack" of Python's list belongs to no object of the game."""

    role: str
    id: int
    position: Vector
    hidden: bool
    owner_id: int
    kind: int
    prefix: str
    health: int
    dead: bool
    awake: bool
    clock: float
    frame: str
    key: str
    taken: bool
    dropped: bool
    exploded: bool
    anim: list[ActionFrame]
    anim_time: float
    fired: bool
    action_event: int
    facing: float
    charge_time: float
    charge_direction: Vector
    age: float
    dx: float
    dy: float
    dz: float
    speed: float
    damage: int
    radius: float
    weapon: str
    friendly: bool
    stage: str
    family: str
    sprayed: bool
    spawn_x: float
    spawn_y: float
    spawn_z: float
    spawn_health: int
    type_id: int


class DoomSave(SaveGame):
    """A saved game, an engine SaveGame object that `SaveGameToSlot` stores in Saved/SaveGames/<slot>.sav, as the
    Python game's DoomSave (savegame.py). Python's keeps its dicts as lists of structs (UnrealPy properties have no
    maps) and the random module's 625-word state; this one keeps maps and the generator's single number."""

    version: int
    source_sha256: str
    map: str
    skill: int
    inventory: Inventory
    keys: list[str]
    key_kinds: dict[str, int]
    player: Vector
    rotation: Rotator
    elapsed: float
    cooldown: float
    weapon_action: str
    weapon_clock: float
    weapon_event: int
    flash_variant: int
    pickup_flash: float
    berserk_flash: float
    kills: int
    item_count: int
    secrets: list[int]
    triggered: list[int]
    switches: list[int]
    switch_timers: dict[int, float]
    won: bool
    secret_exit: bool
    dead: bool
    doors: dict[int, DoorState]
    movers: dict[int, MoverState]
    ceilings: dict[int, CeilingState]
    objects: list[SavedThing]
    random_state: int
