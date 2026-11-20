from doom import dataset, lighting, pylib
from doom.animation import WEAPON_FRAMES
from doom.rules import AMMO_PICKUPS, COUNT_ITEMS, KEY_PICKUPS, THING_SPRITES, WEAPON_PICKUPS, WEAPONS

ITEMS: dict[int, str] = {
    2011: "STIMA0",
    2012: "MEDIA0",
    2014: "BON1A0",
    2015: "BON2A0",
    2018: "ARM1A0",
    2019: "ARM2A0",
    2007: "CLIPA0",
    2008: "SHELA0",
    2048: "AMMOA0",
    2049: "SBOXA0",
    2001: "SHOTA0",
    2002: "MGUNA0",
    2003: "LAUNA0",
    2005: "CSAWA0",
    2046: "BROKA0",
    2023: "PSTRA0",
}
DECOR: dict[int, str] = {
    2035: "BAR1A0",
    2028: "COLUA0",
    24: "POL5A0",
    15: "PLAYN0",
    35: "CBRAA0",
    48: "ELECA0",
    10: "PLAYW0",
    12: "PLAYW0",
}
DECOR.update(THING_SPRITES)
for thing in THING_SPRITES:
    if thing in AMMO_PICKUPS or thing in KEY_PICKUPS or thing in WEAPON_PICKUPS or thing in COUNT_ITEMS or thing == 8:
        ITEMS[thing] = THING_SPRITES[thing]

# Moving floors: geometry groups are keyed by sector for doors, FLOOR_KEY + sector for floors.
FLOOR_KEY = 100000
CEILING_KEY = 200000
SCALE = 2.0
# The keys of the keyboard and mouse the game reads, by name. Python makes each one from its name
# (`ue.Key(key_name=name)`); a Blueprint has no node that does (Make Key takes nothing), so each key is a literal.
KEYS: dict[str, Key] = {
    "W": "W",
    "A": "A",
    "S": "S",
    "D": "D",
    "LeftShift": "LeftShift",
    "LeftMouseButton": "LeftMouseButton",
    "MouseScrollUp": "MouseScrollUp",
    "MouseScrollDown": "MouseScrollDown",
    "E": "E",
    "R": "R",
    "Tab": "Tab",
    "One": "One",
    "Two": "Two",
    "Three": "Three",
    "Escape": "Escape",
    "Enter": "Enter",
    "Up": "Up",
    "Down": "Down",
    "Left": "Left",
    "Right": "Right",
    "F5": "F5",
    "F9": "F9",
    "Four": "Four",
    "Five": "Five",
    "Six": "Six",
    "Seven": "Seven",
    "Eight": "Eight",
}
WHITE: LinearColor = KismetMathLibrary.MakeColor(1.0, 1.0, 1.0, 1.0)
TIC = 1 / 35


def weapon_frame(weapon: str, elapsed: float) -> str:
    """The weapon's frame `elapsed` seconds into its firing animation (its idle frame after)."""
    t = 0.0
    for frame in WEAPON_FRAMES[weapon].frames:
        t += frame.tics * TIC
        if elapsed < t:
            return frame.key
    return WEAPONS[weapon].idle


def weapon_time(weapon: str) -> float:
    total = 0
    for frame in WEAPON_FRAMES[weapon].frames:
        total += frame.tics
    return total * TIC


def vec(x: float, y: float, z: float = 0.0) -> Vector:
    return KismetMathLibrary.MakeVector(x * SCALE, -y * SCALE, z * SCALE)


def side(o: Vector2D, u: Vector2D, v: Vector2D) -> float:
    return (u.x - o.x) * (v.y - o.y) - (u.y - o.y) * (v.x - o.x)


def segments_cross(p: Vector2D, q: Vector2D, a: Vector2D, b: Vector2D) -> bool:
    return side(p, q, a) * side(p, q, b) < 0 and side(a, b, p) * side(a, b, q) < 0


def xy(actor: Actor) -> tuple[float, float]:
    p = Actor.K2_GetActorLocation(actor)
    return p.x / SCALE, -p.y / SCALE


_cached_mode: Global[LevelRuntime] = None
_cached_player: Global[Pawn] = None


def mode_now() -> LevelRuntime:
    """The Doom runtime of this machine: the game mode on the server, the game state on a client.

    The game mode's simulation is the `DoomHangarMode` actor (the server's only); a client has none and gets its
    `DoomGameState`. Code that only runs where the simulation does casts the result to `DoomHangarMode`.
    """
    if valid(_cached_mode):
        return _cached_mode
    mode = cast(LevelRuntime, GameplayStatics.GetActorOfClass(ActorClass=DoomHangarMode))
    if mode is None:
        mode = cast(LevelRuntime, GameplayStatics.GetActorOfClass(ActorClass=DoomGameState))
    _cached_mode = mode
    _cached_player = None
    return _cached_mode


def player_now() -> Pawn:
    """Player pawn 0, cached while the pawn stays alive."""
    if valid(_cached_player):
        return _cached_player
    _cached_player = GameplayStatics.GetPlayerPawn(PlayerIndex=0)
    return _cached_player


def clear_cache() -> None:
    _cached_mode = None
    _cached_player = None


def ray(start: Vector, end: Vector, ignore: list[Actor]) -> tuple[Actor, Vector]:
    """What a line from start to end hits first (None for nothing), and where."""
    hit, found = KismetSystemLibrary.LineTraceSingle(
        Start=start, End=end, TraceChannel=ETraceTypeQuery.TraceTypeQuery1, bTraceComplex=True,
        ActorsToIgnore=ignore, DrawDebugType=EDrawDebugTrace.None_, bIgnoreSelf=True,
    )
    if not found:
        return None, end
    return GameplayStatics.BreakHitResult(hit).HitActor, GameplayStatics.BreakHitResult(hit).Location


def sprite_material(mode: LevelRuntime, key: str, flipped: bool = False, fuzz: bool = False) -> MaterialInstanceDynamic:
    """Billboard material instance for a sprite lump: the patch is mapped into a pivot-centred quad.

    The camera-facing quad is centred on its component, so the Doom pivot (patch left offset) becomes
    a U scale/offset on the material, mirrored when `flipped`; texels outside the patch are masked.
    """
    cache_key = f"{key}|billboard|{flipped}|{fuzz}"
    if cache_key not in mode.materials:
        path = dataset.CONTENT + "/M_Fuzz.M_Fuzz" if fuzz else lighting.parent_path("M_SpriteBillboard")
        parent = cast(MaterialInterface, pylib.load_object(path))
        mat = KismetMaterialLibrary.CreateDynamicMaterialInstance(Parent=parent)
        info = mode.data.sprites[key]
        lo = info.left - info.width if flipped else -info.left
        hi = info.left if flipped else info.width - info.left
        quad = 2 * max(abs(lo), abs(hi))
        # The patch's +x runs towards the viewer's left, as on the old facing quads (u grows rightwards).
        scale = quad / info.width if flipped else -quad / info.width
        offset = 1 - (quad / 2 - lo) / info.width if flipped else (quad / 2 - lo) / info.width
        MaterialInstanceDynamic.SetTextureParameterValue(mat, "DoomTexture", mode.texture(key, True))
        MaterialInstanceDynamic.SetScalarParameterValue(mat, "DoomUScale", scale)
        MaterialInstanceDynamic.SetScalarParameterValue(mat, "DoomUOffset", offset)
        if lighting.active() and not fuzz:
            lighting.tune_sprite(mat, key)
        mode.materials[cache_key] = mat
    return mode.materials[cache_key]


def show_sprite(
    billboard: MaterialBillboardComponent,
    mode: LevelRuntime,
    key: str,
    flipped: bool = False,
    base_z: float = 0.0,
    floor_clip: bool = False,
    fuzz: bool = False,
) -> None:
    """Point a camera-facing billboard at a sprite lump with its Doom pivot (feet on the floor)."""
    info = mode.data.sprites[key]
    top = float(info.top)
    if floor_clip:
        # Doom's patch offsets may extend below the floor; depth-tested UE quads cannot.
        top += max(0, info.height - info.top) + 0.5
    lo = info.left - info.width if flipped else -info.left
    hi = info.left if flipped else info.width - info.left
    MaterialBillboardComponent.SetElements(billboard, [
        make(
            MaterialSpriteElement,
            Material=sprite_material(mode, key, flipped, fuzz),
            bSizeIsInScreenSpace=False,
            # Unreal reads the sizes as half extents, X along the camera's up axis and Y along its right.
            BaseSizeX=info.height * SCALE / 2,
            BaseSizeY=max(abs(lo), abs(hi)) * SCALE,
        )
    ])
    SceneComponent.K2_SetRelativeLocation(
        billboard, KismetMathLibrary.MakeVector(0.0, 0.0, base_z + (top - info.height / 2) * SCALE), False, True
    )


def section(
    mesh: ProceduralMeshComponent,
    index: int,
    vertices: list[Vector],
    triangles: list[int],
    uv: list[Vector2D],
    light: float,
    material: MaterialInterface,
    collision: bool = True,
) -> None:
    colors: list[LinearColor] = []
    for vertex in vertices:
        colors.append(KismetMathLibrary.MakeColor(light, light, light, 1.0))
    normals: list[Vector] = []
    if lighting.supported():
        normals = lighting.surface_normals(vertices, triangles)
    ProceduralMeshComponent.CreateMeshSection_LinearColor(
        mesh, index, vertices, triangles, normals, uv, [], [], [], colors, [], collision, False
    )
    if material is not None:
        PrimitiveComponent.SetMaterial(mesh, index, material)
