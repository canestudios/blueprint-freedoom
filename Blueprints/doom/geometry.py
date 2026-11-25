"""Live sector boundary walls and invisible sky ceiling collision."""

from doom.common import SCALE, section, vec
from doom.data import Button, MoverRef, ScrollMaterial, Side
from doom.level import LevelRuntime
from doom.records import ClearanceFace, WallFace
from doom.world import DoomGeometry


def ceiling(mode: LevelRuntime, index: int) -> float:
    offset = 0.0
    if index in mode.doors:
        offset = mode.doors[index].height
    elif index in mode.ceilings:
        offset = mode.ceilings[index].offset
    return mode.data.sectors[index].ceiling + offset


def mover_order(mode: LevelRuntime) -> list[MoverRef]:
    """Every moving sector in an order both machines derive from the same map: doors, floors, ceilings."""
    # Python's cache is None until the first call: `mover_order_ready` says it is there.
    if not mode.mover_order_ready or len(mode.mover_order_cache) != len(mode.doors) + len(mode.movers) + len(
        mode.ceilings
    ):
        order: list[MoverRef] = []
        doors = list(mode.doors.keys())
        KismetArrayLibrary.SortIntArray(doors)
        for i in doors:
            order.append(MoverRef("door", i))
        floors = list(mode.movers.keys())
        KismetArrayLibrary.SortIntArray(floors)
        for i in floors:
            order.append(MoverRef("floor", i))
        ceilings = list(mode.ceilings.keys())
        KismetArrayLibrary.SortIntArray(ceilings)
        for i in ceilings:
            order.append(MoverRef("ceiling", i))
        mode.mover_order_cache = order
        mode.mover_order_ready = True
    return mode.mover_order_cache


def mover_values(mode: LevelRuntime) -> list[float]:
    """The doors' heights and the floors' and ceilings' offsets, in `mover_order`."""
    values: list[float] = []
    for entry in mover_order(mode):
        if entry.kind == "door":
            values.append(mode.doors[entry.index].height)
        elif entry.kind == "floor":
            values.append(mode.movers[entry.index].offset)
        else:
            values.append(mode.ceilings[entry.index].offset)
    return values


def set_mover(mode: LevelRuntime, kind: Name, index: int, value: float) -> None:
    """Move one door, floor or ceiling (a client applying the server's state)."""
    actor: Actor = None
    if kind == "door":
        door = mode.doors[index]
        if door.height == value:
            return
        door.height = value
        actor = door.actor
    elif kind == "floor":
        mover = mode.movers[index]
        if mover.offset == value:
            return
        mover.offset = value
        actor = mover.actor
    else:
        ceiling = mode.ceilings[index]
        if ceiling.offset == value:
            return
        ceiling.offset = value
        actor = ceiling.actor
    mode.geo_dirty.add(index)
    if actor:
        Actor.K2_SetActorLocation(actor, KismetMathLibrary.MakeVector(0.0, 0.0, value * SCALE), False, True)


def register_button(mode: LevelRuntime, line_index: int, material: MaterialInstanceDynamic, texture: str) -> None:
    """Remember a switch face's material and load its SW1/SW2 counterpart now, not on the press.

    Loading the other texture when the player presses the switch would hand the material a texture whose
    render resource is not ready yet for the first frames, drawing the whole face with the default texture.
    """
    mode.button_materials[line_index].items.append(Button(material, texture))
    mode.texture(("SW2" if texture.startswith("SW1") else "SW1") + texture[3:])


def prepare(mode: LevelRuntime) -> None:
    mode.wall_faces.clear()
    mode.sky_faces.clear()
    mode.clearance_faces.clear()
    mode.geo_indexed = False
    mode.geo_dirty.clear()


def register(
    mode: LevelRuntime,
    side: Side,
    a: Vector2D,
    b: Vector2D,
    si: int,
    oi: int,
    upper: bool,
    line_index: int,
    light: float,
) -> None:
    texture = side.upper if upper else side.lower
    if texture == "-" or (
        upper and mode.data.sectors[si].ceiling_tex == "F_SKY1" and mode.data.sectors[oi].ceiling_tex == "F_SKY1"
    ):
        return
    material = mode.material(texture, False, len(mode.data.sectors) + line_index)
    if texture.startswith("SW1") or texture.startswith("SW2"):
        register_button(mode, line_index, material, texture)
    if mode.data.lines[line_index].special == 48:
        mode.scroll_materials[f"{line_index}|{texture}"] = ScrollMaterial(material, mode.data.textures[texture].w)
    face = WallFace()
    face.side = side
    face.a = a
    face.b = b
    face.si = si
    face.oi = oi
    face.upper = upper
    face.line = line_index
    face.texture = texture
    face.material = material
    face.light = light
    face.built = False
    mode.wall_faces.append(face)


def create(mode: LevelRuntime) -> None:
    mode.wall_geometry = spawn(DoomGeometry)
    mode.sky_geometry = spawn(DoomGeometry)
    mode.clearance_geometry = spawn(DoomGeometry)
    PrimitiveComponent.SetCollisionProfileName(mode.wall_geometry.mesh, "BlockAll")
    mode.geometry.append(mode.wall_geometry)
    PrimitiveComponent.SetCollisionProfileName(mode.sky_geometry.mesh, "BlockAll")
    mode.geometry.append(mode.sky_geometry)
    Actor.SetActorHiddenInGame(mode.sky_geometry, True)
    PrimitiveComponent.SetCollisionResponseToChannel(
        mode.sky_geometry.mesh, ECollisionChannel.ECC_Visibility, ECollisionResponse.ECR_Ignore
    )
    clearance = mode.clearance_geometry
    Actor.SetActorHiddenInGame(clearance, True)
    PrimitiveComponent.SetCollisionProfileName(clearance.mesh, "BlockAll")
    PrimitiveComponent.SetCollisionResponseToAllChannels(clearance.mesh, ECollisionResponse.ECR_Ignore)
    PrimitiveComponent.SetCollisionResponseToChannel(
        clearance.mesh, ECollisionChannel.ECC_Pawn, ECollisionResponse.ECR_Block
    )
    mode.geometry.append(clearance)
    for line in mode.data.lines:
        if line.left == 65535 or line.right == 65535 or line.flags & 1:
            continue
        face = ClearanceFace()
        face.a = mode.data.vertices[line.a]
        face.b = mode.data.vertices[line.b]
        face.si = mode.data.sides[line.right].sector
        face.oi = mode.data.sides[line.left].sector
        face.blocked = False
        face.low = 0.0
        face.high = 0.0
        mode.clearance_faces.append(face)
    index_faces(mode)
    refresh(mode, False, [])


def index_faces(mode: LevelRuntime) -> None:
    """Sector -> face indices, built once per level (faces never change sector membership)."""
    mode.geo_walls.clear()
    mode.geo_clearances.clear()
    mode.geo_skies.clear()
    for i, face in enumerate(mode.wall_faces):
        mode.geo_walls[face.si].items.append(i)
        if face.oi != face.si:
            mode.geo_walls[face.oi].items.append(i)
    for i, clearance in enumerate(mode.clearance_faces):
        mode.geo_clearances[clearance.si].items.append(i)
        if clearance.oi != clearance.si:
            mode.geo_clearances[clearance.oi].items.append(i)
    for i, sky in enumerate(mode.sky_faces):
        mode.geo_skies[sky.sector].items.append(i)
    mode.geo_indexed = True


def refresh_changed(mode: LevelRuntime) -> None:
    """Refresh only the faces of sectors that moved this frame (mode.geo_dirty, filled by the movers)."""
    if mode.geo_dirty:
        changed = list(mode.geo_dirty)
        mode.geo_dirty.clear()
        mode.geo_version += 1  # Invalidates the monsters' path-search memo.
        refresh(mode, True, changed)


def faces_of(index: dict[int, IntList], sectors: list[int]) -> list[int]:
    """The faces of these sectors, each once, in face order."""
    found: set[int] = set()
    for s in sectors:
        for n in index[s].items:
            found.add(n)
    ids = list(found)
    KismetArrayLibrary.SortIntArray(ids)
    return ids


def refresh(mode: LevelRuntime, some: bool, sectors: list[int]) -> None:
    """Rebuild the live faces: every one, or (`some`) those of `sectors`."""
    clearance_ids: list[int] = []
    wall_ids: list[int] = []
    sky_ids: list[int] = []
    if not some:
        mode.geo_dirty.clear()
        for i in range(len(mode.clearance_faces)):
            clearance_ids.append(i)
        for i in range(len(mode.wall_faces)):
            wall_ids.append(i)
        for i in range(len(mode.sky_faces)):
            sky_ids.append(i)
    else:
        clearance_ids = faces_of(mode.geo_clearances, sectors)
        wall_ids = faces_of(mode.geo_walls, sectors)
        sky_ids = faces_of(mode.geo_skies, sectors)
    quad: list[int] = [0, 1, 2, 0, 2, 3]
    flat: list[Vector2D] = []
    for i in range(4):
        flat.append(KismetMathLibrary.MakeVector2D(0.0, 0.0))
    # CMC needs a slightly shorter physical capsule to accommodate its floor hover.
    # Preserve Doom's logical 56-unit headroom at every opening, including moving doors.
    for index in clearance_ids:
        gap = mode.clearance_faces[index]
        floor = max(mode.sector_floor(gap.si), mode.sector_floor(gap.oi))
        top = min(ceiling(mode, gap.si), ceiling(mode, gap.oi))
        blocked = not top - floor >= 56 - 1e-6
        if blocked == gap.blocked and (not blocked or (gap.low == floor and gap.high == floor + 56)):
            continue
        gap.blocked = blocked
        gap.low = floor
        gap.high = floor + 56
        if not blocked:
            ProceduralMeshComponent.ClearMeshSection(mode.clearance_geometry.mesh, index)
            continue
        section(
            mode.clearance_geometry.mesh,
            index,
            [
                vec(gap.a.x, gap.a.y, gap.low),
                vec(gap.b.x, gap.b.y, gap.low),
                vec(gap.b.x, gap.b.y, gap.high),
                vec(gap.a.x, gap.a.y, gap.high),
            ],
            quad,
            flat,
            1.0,
            None,
        )
    for index in wall_ids:
        face = mode.wall_faces[index]
        low = ceiling(mode, face.oi) if face.upper else mode.sector_floor(face.si)
        high = ceiling(mode, face.si) if face.upper else mode.sector_floor(face.oi)
        top_now = ceiling(mode, face.si)
        if face.built and face.low == low and face.high == high and face.top == top_now:
            continue
        face.built = True
        face.low = low
        face.high = high
        face.top = top_now
        if high <= low:
            ProceduralMeshComponent.ClearMeshSection(mode.wall_geometry.mesh, index)
            continue
        size = mode.data.textures[face.texture]
        length = math.hypot(face.b.x - face.a.x, face.b.y - face.a.y)
        flags = mode.data.lines[face.line].flags
        anchor = high
        if face.upper:
            anchor = high if flags & 8 else low + size.h
        elif flags & 16:
            anchor = top_now
        u0 = face.side.x / size.w
        u1 = (face.side.x + length) / size.w
        v0 = (face.side.y + anchor - low) / size.h
        v1 = (face.side.y + anchor - high) / size.h
        section(
            mode.wall_geometry.mesh,
            index,
            [
                vec(face.a.x, face.a.y, low),
                vec(face.b.x, face.b.y, low),
                vec(face.b.x, face.b.y, high),
                vec(face.a.x, face.a.y, high),
            ],
            quad,
            [
                KismetMathLibrary.MakeVector2D(u0, v0),
                KismetMathLibrary.MakeVector2D(u1, v0),
                KismetMathLibrary.MakeVector2D(u1, v1),
                KismetMathLibrary.MakeVector2D(u0, v1),
            ],
            face.light,
            face.material,
        )
    for index in sky_ids:
        cover = mode.sky_faces[index]
        height = ceiling(mode, cover.sector)
        if cover.built and cover.height == height:
            continue
        cover.built = True
        cover.height = height
        points: list[Vector] = []
        coords: list[Vector2D] = []
        triangles: list[int] = []
        for p in cover.points:
            points.append(vec(p.x, p.y, height))
            coords.append(KismetMathLibrary.MakeVector2D(0.0, 0.0))
        for i in range(1, len(cover.points) - 1):
            triangles.append(0)
            triangles.append(i + 1)
            triangles.append(i)
        section(mode.sky_geometry.mesh, index, points, triangles, coords, 1.0, mode.material("STARTAN3"))
