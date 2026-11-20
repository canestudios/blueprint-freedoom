"""The Doom level on one machine: map data, materials, geometry and the queries over them.

`LevelRuntime` is the base class of the game mode (the server, or the standalone game) and of the game state
(the client, which has no game mode): both build the same native geometry from the same map, and the sound,
effect and sector queries the rest of the game makes through `mode_now()` mean the same on either side.
"""

from doom import campaign, dataset, geometry, lighting, net, pylib, specials
from doom.common import CEILING_KEY, FLOOR_KEY, SCALE, TIC, player_now, ray, section, vec
from doom.data import AnimatedMaterial, ButtonList, MapData, MatchRules, MoverRef, ScrollMaterial, SectorHit
from doom.records import Bucket, Ceiling, ClearanceFace, Door, Mover, SkyFace, WallFace
from doom.animation import EFFECT_STATES
from doom.mode import weapon_aim_x
from doom.monsters import DoomDemon
from doom.music import DoomMusic
from doom.player import DoomMarine
from doom.rules import COOP, MATCH_RULES
from doom.state import INVULNERABILITY, DoomGameState, DoomPlayerState
from doom.visual import hud_layout
from doom.world import DoomBarrel, DoomEffect, DoomGeometry

# Python's `at=None` of `sound`: no place, heard at full volume (an x no map reaches).
NOWHERE_X = 1.0e30


class LevelRuntime(Actor):
    """Level state and queries shared by `DoomHangarMode` and `DoomGameState`.

    The level's totals and flags are declared here as the game state replicates them: Python's game state
    declares them again as replicated properties, which a Blueprint child cannot. The game mode is an actor
    that never replicates, so its copies stay on the server.
    """

    music = component(DoomMusic)
    data: MapData
    marker: str = rep_notify("", "on_level")
    skill: int = replicated(3)
    testing: bool
    started: bool
    positioned: bool
    loaded_map: bool
    ready: bool  # the level is built (a client waits for the server's map)
    networked: bool  # a listen server or a client: nothing pauses, and there is more than one player
    match_name: str = replicated("coop")  # the network game mode (rules.MATCH_RULES); the game state replicates it
    maps: list[str]
    finished_episode: bool = replicated(False)
    # Everything local to this machine's copy of the level (nothing here replicates).
    menu: str
    menu_row: int
    notice: str
    notice_timer: float
    show_map: bool
    automap_level: int  # IDDT: 0 as the map is, 1 every line, 2 every line and the things
    elapsed: float
    level_clock: float  # Doom's leveltime: counts while the marines are dead too
    crush_now: bool  # this frame is one where crushers hurt (every fourth tic)
    objects: list[Actor]
    geometry: list[Actor]
    materials: dict[str, MaterialInstanceDynamic]
    textures: dict[str, Texture]
    sounds: dict[str, SoundBase]
    animated_materials: list[AnimatedMaterial]
    scroll_materials: dict[str, ScrollMaterial]
    button_materials: dict[int, ButtonList]
    animation_frame: int
    switch_timers: dict[int, float]
    doors: dict[int, Door]
    movers: dict[int, Mover]
    ceilings: dict[int, Ceiling]
    switches: set[int]
    sector_cache: dict[int, SectorHit]
    invulnerability_material: MaterialInstanceDynamic  # the camera's tint while invulnerable (made on first use)
    # The cheat console of this machine (console.py).
    console_text: str
    console_lines: list[str]
    console_history: list[str]
    console_history_index: int
    # The level's totals and flags (the game mode's; the game state replicates them).
    won: bool = replicated(False)
    kills: int = replicated(0)
    item_count: int = replicated(0)
    total: int = replicated(0)
    total_items: int = replicated(0)
    secrets: set[int]
    secret_exit: bool = replicated(False)
    level_serial: int = rep_notify(0, "on_level")
    triggered: set[int]
    # Pathfinding memo, valid for one `geo_version` (bumped when a door or a mover changes).
    geo_version: int
    route_version: int
    route_budget: int
    sound_graph_ready: bool
    # What `build` and the live walls work on.
    buckets: dict[str, Bucket]
    bucket_order: list[Bucket]
    wall_faces: list[WallFace]
    sky_faces: list[SkyFace]
    clearance_faces: list[ClearanceFace]
    geo_dirty: set[int]
    geo_indexed: bool
    geo_walls: dict[int, IntList]
    geo_clearances: dict[int, IntList]
    geo_skies: dict[int, IntList]
    mover_order_cache: list[MoverRef]  # geometry.mover_order
    mover_order_ready: bool
    wall_geometry: DoomGeometry
    sky_geometry: DoomGeometry
    clearance_geometry: DoomGeometry

    def match(self) -> MatchRules:
        """The rules of the network game mode being played."""
        found, known = MATCH_RULES.find(self.match_name)
        if known:
            return found
        return COOP

    def paused(self) -> bool:
        """The single-player menu stops the game; in a network game nothing can."""
        return self.menu != "" and not self.networked

    def everyone_dead(self) -> bool:
        players = net.players()
        if not players:
            return False
        for ps in players:
            if not ps.dead:
                return False
        return True

    def marines(self) -> list[DoomMarine]:
        return net.marines()

    def primary(self) -> DoomPlayerState:
        """The DoomPlayerState of the player at this machine (player controller 0)."""
        controller = GameplayStatics.GetPlayerController(PlayerIndex=0)
        if controller is None:
            return None
        return cast(DoomPlayerState, controller.PlayerState)

    def init_common(self) -> None:
        """Everything local to this machine's copy of the level (nothing here replicates)."""
        self.menu = "main"
        self.menu_row = 0
        self.notice = ""
        self.notice_timer = 0.0
        self.show_map = False
        self.automap_level = 0
        self.elapsed = 0.0
        self.level_clock = 0.0
        self.crush_now = False
        self.objects.clear()
        self.geometry.clear()
        self.materials.clear()
        self.textures.clear()
        self.sounds.clear()
        self.animated_materials.clear()
        self.scroll_materials.clear()
        self.button_materials.clear()
        self.animation_frame = -1
        self.switch_timers.clear()
        self.doors.clear()
        self.movers.clear()
        self.ceilings.clear()
        self.switches.clear()
        self.sector_cache.clear()
        self.console_text = ""
        self.console_lines = ["DOOM CONSOLE - F1 / ESC TO CLOSE - HELP FOR COMMANDS"]
        self.console_history = []
        self.console_history_index = 0

    def init_counters(self) -> None:
        """The level's totals and flags (the game mode's; the game state replicates them)."""
        self.won = False
        self.kills = 0
        self.item_count = 0
        self.total = 0
        self.total_items = 0
        self.secrets.clear()
        self.secret_exit = False
        self.marker = "E1M1"
        self.level_serial = 0
        self.triggered.clear()

    def load_data(self, marker: str) -> None:
        self.marker = marker
        self.data = dataset.load_map(marker)

    def things(self) -> list[Actor]:
        """The actors the lit mode lights and the automap shows: the level's own (the game mode's)."""
        return self.objects

    def clear_level(self) -> None:
        """Forget the built level: destroy its native geometry and every cached material."""
        for actor in self.objects:
            if valid(actor):
                Actor.K2_DestroyActor(actor)
        for actor in self.geometry:
            if valid(actor):
                Actor.K2_DestroyActor(actor)
        self.objects.clear()
        self.geometry.clear()
        self.doors.clear()
        self.movers.clear()
        self.ceilings.clear()
        self.materials.clear()
        self.animated_materials.clear()
        self.scroll_materials.clear()
        self.button_materials.clear()
        self.animation_frame = -1

    def build_portals(self) -> None:
        """The monsters' path graph; only the simulation (the game mode) has one."""

    def tell(self, who: DoomPlayerState, text: str, seconds: float = 1.5) -> None:
        """Put a message on a player's screen (everyone's when `who` is None)."""
        if who is None:
            self.notice = text
            self.notice_timer = seconds
        else:
            who.notify(text, seconds)

    def play_sound(self, key: str, volume: float = 0.8) -> None:
        """Play a one-shot sound on this machine only."""
        if key not in self.sounds:
            self.sounds[key] = cast(SoundBase, pylib.load_object(dataset.CONTENT + "/sounds/" + key + "." + key))
        sound = self.sounds[key]
        if sound is not None:
            GameplayStatics.PlaySound2D(Sound=sound, VolumeMultiplier=volume)

    def game_state(self) -> DoomGameState:
        """The replicated Doom game state of this world (see `DoomGameState`)."""
        return cast(DoomGameState, GameplayStatics.GetActorOfClass(ActorClass=DoomGameState))

    def sound(
        self, key: str, volume: float = 0.8, at: Vector = KismetMathLibrary.MakeVector(1.0e30, 0.0, 0.0),
        who: DoomPlayerState = None,
    ) -> None:
        """A game sound: heard by everyone (louder near `at`), or only by player `who`. `at` with an x of
        NOWHERE_X is Python's None: no place."""
        if not net.networked():
            self.play_sound(key, volume)
            return
        if who is not None:
            who.hear(key, volume)
        else:
            gs = self.game_state()
            if gs is not None:
                positional = at.x != NOWHERE_X
                x, y, z = (at.x, at.y, at.z) if positional else (0.0, 0.0, 0.0)
                gs.mc_sound(key, volume, x, y, z, positional)

    def on_level(self) -> None:
        """The map or its serial arrived: a client's game state rebuilds its level (DoomGameState.on_level).
        Declared here because the replicated `marker` and `level_serial` are."""

    def spawn_effect(self, name: str, location: Vector) -> DoomEffect:
        """Spawn a short-lived effect (puff, blood, teleport flash) on this machine only."""
        effect = spawn(DoomEffect, location)
        effect.effect_name = name
        effect.image(EFFECT_STATES[name].frames[0].key)
        self.objects.append(effect)
        return effect

    def update_view(self, delta_seconds: float) -> None:
        """Local screen effects of the player at this machine (the invulnerability tint)."""
        player = cast(DoomMarine, player_now())
        ps = self.primary()
        if player is None or ps is None:
            return
        if self.invulnerability_material is None:
            parent = cast(MaterialInterface, pylib.load_object(dataset.CONTENT + "/M_Invulnerability.M_Invulnerability"))
            self.invulnerability_material = KismetMaterialLibrary.CreateDynamicMaterialInstance(Parent=parent)
        invulnerability = ps.power(INVULNERABILITY)
        active = invulnerability > 4 or (invulnerability > 0 and bool(int(invulnerability / TIC) & 8))
        CameraComponent.AddOrUpdateBlendable(player.camera, self.invulnerability_material, 1.0 if active else 0.0)

    def effect(self, name: str, location: Vector) -> None:
        """A short-lived effect everywhere (a multicast when networked)."""
        gs = self.game_state()
        if not net.networked() or gs is None:
            self.spawn_effect(name, location)
            return
        gs.mc_effect(name, location.x, location.y, location.z)

    def texture(self, key: str, sprite: bool = False) -> Texture:
        cache_key = ("s|" if sprite else "t|") + key
        if cache_key not in self.textures:
            folder = "/sprites/" if sprite else "/textures/"
            self.textures[cache_key] = cast(Texture, pylib.load_object(dataset.CONTENT + folder + key + "." + key))
        return self.textures[cache_key]

    def material(
        self, key: str, sprite: bool = False, sector: int = -1, masked: bool = False, sky: bool = False
    ) -> MaterialInstanceDynamic:
        cache_key = f"{key}|{sprite}|{-1 if sprite else sector}|{masked}|{sky}"
        if cache_key not in self.materials:
            path = lighting.parent_path("M_World", sky)  # the sky stays flat-bright
            if masked:
                path = lighting.parent_path("M_MaskedWorld")
            elif sprite:
                path = lighting.parent_path("M_Sprite")
            parent = cast(MaterialInterface, pylib.load_object(path))
            mat = KismetMaterialLibrary.CreateDynamicMaterialInstance(Parent=parent)
            MaterialInstanceDynamic.SetTextureParameterValue(mat, "DoomTexture", self.texture(key, sprite))
            if sky:  # the flat colour the sky fades to above the texture's top row
                MaterialInstanceDynamic.SetVectorParameterValue(mat, "SkyTopColor", dataset.manifest().sky_top[key])
            if lighting.active() and not sky:
                lighting.tune_surface(mat, sprite, key)
            self.materials[cache_key] = mat
            if not sprite:
                campaign.register_animation(self, mat, key)
        return self.materials[cache_key]

    def fuzz_material(self, key: str) -> MaterialInstanceDynamic:
        cache_key = key + "|fuzz"
        if cache_key not in self.materials:
            parent = cast(MaterialInterface, pylib.load_object(dataset.CONTENT + "/M_Fuzz.M_Fuzz"))
            mat = KismetMaterialLibrary.CreateDynamicMaterialInstance(Parent=parent)
            MaterialInstanceDynamic.SetTextureParameterValue(mat, "DoomTexture", self.texture(key, True))
            self.materials[cache_key] = mat
        return self.materials[cache_key]

    def sector_at(self, x: float, y: float) -> int:
        key = round(x) * 46341 + round(y)
        cached, found = self.sector_cache.find(key)
        if found and cached.x == x and cached.y == y:
            return cached.sector
        sector = self.locate_sector(x, y)
        if len(self.sector_cache) > 4096:
            self.sector_cache.clear()
        self.sector_cache[key] = SectorHit(x, y, sector)
        return sector

    def locate_sector(self, x: float, y: float) -> int:
        index = len(self.data.nodes) - 1 if self.data.nodes else 0x8000
        while not index & 0x8000:
            node = self.data.nodes[index]
            index = node.right if node.dx * (y - node.y) - node.dy * (x - node.x) <= 0 else node.left
        leaf = self.data.leaves[index & 0x7FFF]
        seg = self.data.segs[leaf.first]
        line = self.data.lines[seg.line]
        return self.data.sides[line.right if seg.side == 0 else line.left].sector

    def sector_floor(self, index: int) -> float:
        mover = self.movers.get(index)
        return self.data.sectors[index].floor + (mover.offset if mover else 0.0)

    def floor(self, x: float, y: float) -> float:
        return self.sector_floor(self.sector_at(x, y))

    def neighbours(self, index: int) -> set[int]:
        found: set[int] = set()
        for line in self.data.lines:
            if line.left != 65535:
                a = self.data.sides[line.right].sector
                b = self.data.sides[line.left].sector
                if index == a or index == b:
                    found.add(b if a == index else a)
        found.discard(index)
        return found

    def plan_movers(self) -> None:
        specials.plan(self)

    def lowest_floor(self, index: int) -> float:
        floor = self.data.sectors[index].floor
        mover = self.movers.get(index)
        return floor + min(0.0, mover.target) if mover else floor

    def bucket(
        self, texture: str, level: int, moving: int, si: int, wall_index: int, masked: bool, collision: bool
    ) -> Bucket:
        """The mesh section these faces go to (made on first use, kept in the order they were first used)."""
        key = f"{texture}|{level}|{moving}|{si}|{wall_index}|{masked}|{collision}"
        found = self.buckets.get(key)
        if found is None:
            found = Bucket()
            found.texture = texture
            found.level = level
            found.moving = moving
            found.si = si
            found.wall_index = wall_index
            found.masked = masked
            found.collision = collision
            self.buckets[key] = found
            self.bucket_order.append(found)
        return found

    def add_quad(
        self, bucket: Bucket, a: Vector2D, b: Vector2D, low: float, high: float,
        u0: float, u1: float, v_low: float, v_high: float,
    ) -> None:
        """A wall from a to b between two heights; v_low and v_high are the texture rows at them."""
        offset = len(bucket.verts)
        bucket.verts.append(vec(a.x, a.y, low))
        bucket.verts.append(vec(b.x, b.y, low))
        bucket.verts.append(vec(b.x, b.y, high))
        bucket.verts.append(vec(a.x, a.y, high))
        bucket.uv.append(KismetMathLibrary.MakeVector2D(u0, v_low))
        bucket.uv.append(KismetMathLibrary.MakeVector2D(u1, v_low))
        bucket.uv.append(KismetMathLibrary.MakeVector2D(u1, v_high))
        bucket.uv.append(KismetMathLibrary.MakeVector2D(u0, v_high))
        bucket.tris.append(offset)
        bucket.tris.append(offset + 1)
        bucket.tris.append(offset + 2)
        bucket.tris.append(offset)
        bucket.tris.append(offset + 2)
        bucket.tris.append(offset + 3)

    def build(self) -> None:
        self.sector_cache.clear()
        self.sound_graph_ready = False
        self.geo_version = 0
        self.route_version = -1
        self.route_budget = 4
        self.plan_movers()
        self.build_portals()
        geometry.prepare(self)
        self.buckets.clear()
        self.bucket_order.clear()
        sector_count = len(self.data.sectors)
        for polygon in self.data.polygons:
            index = polygon.sector
            sector = self.data.sectors[index]
            for ceiling in [False, True]:
                tex = sector.ceiling_tex if ceiling else sector.floor_tex
                if tex == "F_SKY1":
                    if ceiling:
                        sky_face = SkyFace()
                        sky_face.sector = index
                        sky_face.points = polygon.points
                        sky_face.built = False
                        self.sky_faces.append(sky_face)
                    continue
                z = sector.ceiling if ceiling else sector.floor
                moving = index if ceiling and index in self.doors else -1
                if ceiling and index in self.ceilings:
                    moving = CEILING_KEY + index
                if not ceiling and index in self.movers:
                    moving = FLOOR_KEY + index
                bucket = self.bucket(tex, sector.light, moving, index, -1, False, True)
                offset = len(bucket.verts)
                for p in polygon.points:
                    bucket.verts.append(vec(p.x, p.y, z))
                    bucket.uv.append(KismetMathLibrary.MakeVector2D(p.x / 64, -p.y / 64))
                for i in range(1, len(polygon.points) - 1):
                    bucket.tris.append(offset)
                    bucket.tris.append(offset + (i + 1 if ceiling else i))
                    bucket.tris.append(offset + (i if ceiling else i + 1))
        for line_index, line in enumerate(self.data.lines):
            for right_side in [True, False]:
                side_index = line.right if right_side else line.left
                other_index = line.left if right_side else line.right
                if side_index == 65535:
                    continue
                side = self.data.sides[side_index]
                si = side.sector
                sector = self.data.sectors[si]
                a = self.data.vertices[line.a]
                b = self.data.vertices[line.b]
                if not right_side:
                    a, b = b, a
                length = math.hypot(b.x - a.x, b.y - a.y)
                contrast = -16 if a.y == b.y else 16 if a.x == b.x else 0
                level = max(0, min(255, sector.light + contrast))
                if other_index == 65535:
                    # A closed door's own walls (its jambs) have no height: build them up to where it opens.
                    top = float(sector.ceiling)
                    if si in self.doors:
                        top = max(top, sector.ceiling + self.doors[si].target + 4)
                    # Lift shafts keep their side walls down to the lowest reachable floor.
                    low = self.lowest_floor(si)
                    texture = side.middle
                    if texture == "-" or top <= low:
                        continue
                    size = self.data.textures[texture]
                    u0 = side.x / size.w
                    u1 = (side.x + length) / size.w
                    v0 = side.y / size.h
                    v1 = (side.y + top - low) / size.h
                    if line.flags & 16:
                        # Lower unpegged (door jambs): the texture is anchored to the floor.
                        v1 = (side.y + size.h) / size.h
                        v0 = v1 - (top - low) / size.h
                    switch = texture.startswith("SW1") or texture.startswith("SW2") or line.special == 48
                    self.add_quad(
                        self.bucket(texture, level, -1, si, line_index if switch else -1, False, True),
                        a, b, low, top, u0, u1, v1, v0,
                    )
                else:
                    oi = self.data.sides[other_index].sector
                    other = self.data.sectors[oi]
                    light = (level / 255) ** 2.2
                    geometry.register(self, side, a, b, si, oi, False, line_index, light)
                    geometry.register(self, side, a, b, si, oi, True, line_index, light)
                    if side.middle != "-":
                        texture = side.middle
                        size = self.data.textures[texture]
                        opening_low = max(sector.floor, other.floor)
                        opening_high = min(sector.ceiling, other.ceiling)
                        # Doom's masked middle textures occupy one texture height, not a tiled wall.
                        top = (opening_low + size.h if line.flags & 16 else opening_high) + side.y + 0.0
                        low = max(opening_low, top - size.h)
                        high = min(opening_high, top)
                        if high > low:
                            self.add_quad(
                                self.bucket(texture, level, -1, si, line_index, True, False),
                                a, b, low, high,
                                side.x / size.w, (side.x + length) / size.w,
                                (top - low) / size.h, (top - high) / size.h,
                            )
        groups: dict[int, DoomGeometry] = {}
        for bucket in self.bucket_order:
            if bucket.moving not in groups:
                actor = spawn(DoomGeometry)
                PrimitiveComponent.SetCollisionProfileName(actor.mesh, "BlockAll")
                groups[bucket.moving] = actor
                if bucket.moving in self.doors:
                    self.doors[bucket.moving].actor = actor
                elif bucket.moving >= CEILING_KEY:
                    self.ceilings[bucket.moving - CEILING_KEY].actor = actor
                elif bucket.moving >= FLOOR_KEY:
                    self.movers[bucket.moving - FLOOR_KEY].actor = actor
            actor = groups[bucket.moving]
            mat = self.material(
                bucket.texture, False, bucket.si if bucket.wall_index < 0 else sector_count + bucket.wall_index,
                bucket.masked, False,
            )
            if bucket.wall_index >= 0:
                if bucket.texture.startswith("SW1") or bucket.texture.startswith("SW2"):
                    geometry.register_button(self, bucket.wall_index, mat, bucket.texture)
                if self.data.lines[bucket.wall_index].special == 48:
                    self.scroll_materials[f"{bucket.wall_index}|{bucket.texture}"] = ScrollMaterial(
                        mat, self.data.textures[bucket.texture].w
                    )
            section(
                actor.mesh, ProceduralMeshComponent.GetNumSections(actor.mesh), bucket.verts, bucket.tris,
                bucket.uv, (bucket.level / 255) ** 2.2, mat, bucket.collision,
            )
        self.geometry.clear()
        for group in groups.values():
            self.geometry.append(group)
        geometry.create(self)
        # Surrounding sky, visible through the actual outdoor sectors.
        quad: list[int] = [0, 1, 2, 0, 2, 3]
        for line in self.data.lines:
            if line.left == 65535 or not line.flags & 1:
                continue
            right = self.data.sides[line.right]
            left = self.data.sides[line.left]
            low = min(self.lowest_floor(right.sector), self.lowest_floor(left.sector))
            high = float(max(self.data.sectors[right.sector].ceiling, self.data.sectors[left.sector].ceiling))
            if high <= low:
                continue
            a = self.data.vertices[line.a]
            b = self.data.vertices[line.b]
            barrier = spawn(DoomGeometry)
            PrimitiveComponent.SetCollisionProfileName(barrier.mesh, "BlockAll")
            PrimitiveComponent.SetCollisionResponseToChannel(barrier.mesh, ECollisionChannel.ECC_Visibility, ECollisionResponse.ECR_Ignore)
            Actor.SetActorHiddenInGame(barrier, True)
            points: list[Vector] = [vec(a.x, a.y, low), vec(b.x, b.y, low), vec(b.x, b.y, high), vec(a.x, a.y, high)]
            coords: list[Vector2D] = []
            for i in range(4):
                coords.append(KismetMathLibrary.MakeVector2D(0.0, 0.0))
            section(barrier.mesh, 0, points, quad, coords, 1.0, self.material("STARTAN3"))
            self.geometry.append(barrier)

        # The sky: a closed sphere around the map, seen through the sky ceilings and the "sky hack" walls
        # (neither is drawn). Its material ignores UVs and derives them from the view direction, so what
        # it shows is the same at every distance and angle: the vanilla sky.
        sky = spawn(DoomGeometry)
        sphere: list[Vector] = []
        sphere_uv: list[Vector2D] = []
        triangles: list[int] = []
        cx = (self.data.bounds[0] + self.data.bounds[2]) / 2
        cy = (self.data.bounds[1] + self.data.bounds[3]) / 2
        radius = 12000.0
        rings = 12
        segments = 32
        for ring in range(rings + 1):
            pitch = math.pi * (ring / rings - 0.5)
            for i in range(segments + 1):
                angle = i * math.tau / segments
                sphere.append(vec(
                    cx + radius * math.cos(pitch) * math.cos(angle),
                    cy + radius * math.cos(pitch) * math.sin(angle),
                    radius * math.sin(pitch),
                ))
                sphere_uv.append(KismetMathLibrary.MakeVector2D(0.0, 0.0))
                if ring < rings and i < segments:
                    j = ring * (segments + 1) + i
                    k = j + segments + 1
                    triangles.append(j)
                    triangles.append(k)
                    triangles.append(k + 1)
                    triangles.append(j)
                    triangles.append(k + 1)
                    triangles.append(j + 1)
        episode = self.marker[1] if self.marker[1] in "1234" else "1"
        section(sky.mesh, 0, sphere, triangles, sphere_uv, 1.0, self.material("SKY" + episode, False, -1, False, True), False)
        self.geometry.append(sky)
        self.ready = True

    def aim_targets(self) -> list[Actor]:
        """Live monsters and barrels, as this machine sees them (replicas on a client)."""
        found: list[Actor] = []
        for actor in GameplayStatics.GetAllActorsOfClass(ActorClass=DoomDemon):
            if valid(actor):
                found.append(actor)
        for actor in GameplayStatics.GetAllActorsOfClass(ActorClass=DoomBarrel):
            if valid(actor):
                found.append(actor)
        return found

    def aim_direction(self, player: DoomMarine, weapon: str) -> Vector:
        """Project the HUD weapon's x position through the camera; preserve camera pitch."""
        forward = SceneComponent.GetForwardVector(player.camera)
        right = SceneComponent.GetRightVector(player.camera)
        screen_x = weapon_aim_x(weapon, self)
        controller = GameplayStatics.GetPlayerController(PlayerIndex=0)
        width, height = PlayerController.GetViewportSize(controller)
        scale = 1.0
        if width and height:
            scale, left, top = hud_layout(width, height)
        half = width / 2 if width else 160.0
        offset = (screen_x - 160) * scale / half * math.tan(math.radians(as_(float, player.camera.FieldOfView) / 2))
        direction = forward + right * offset
        direction = direction / KismetMathLibrary.VSize(direction)
        # Classic vertical autoaim, without pulling shots sideways away from the weapon.
        if abs(forward.z) < 0.01:
            origin = SceneComponent.K2_GetComponentLocation(player.camera)
            ignore: list[Actor] = [player]
            found = False
            best_along = math.inf
            best_slope = 0.0
            for target in self.aim_targets():
                demon = cast(DoomDemon, target)
                barrel = cast(DoomBarrel, target)
                if (demon is not None and demon.dead) or (barrel is not None and barrel.exploded):
                    continue
                delta = Actor.K2_GetActorLocation(target) - origin
                along = delta.x * direction.x + delta.y * direction.y
                across = abs(delta.x * direction.y - delta.y * direction.x)
                radius = 10 * SCALE
                if demon is not None:
                    radius = CapsuleComponent.GetScaledCapsuleRadius(demon.CapsuleComponent)
                if along <= 0 or across > radius:
                    continue
                slope = delta.z / along
                if abs(slope) > 0.625:
                    continue
                hit, point = ray(origin, Actor.K2_GetActorLocation(target), ignore)
                if hit == target and (not found or along < best_along or (along == best_along and slope < best_slope)):
                    found = True
                    best_along = along
                    best_slope = slope
            if found:
                direction = KismetMathLibrary.MakeVector(direction.x, direction.y, best_slope)
                direction = direction / KismetMathLibrary.VSize(direction)
        return direction
