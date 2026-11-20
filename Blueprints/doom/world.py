from doom import net
from doom.animation import BARREL_EXPLOSION, EFFECT_STATES, ITEM_STATES, state_frame
from doom.common import ITEMS, SCALE, TIC, mode_now, player_now, show_sprite, vec, xy
from doom.data import SpriteList
from doom.level import LevelRuntime
from doom.player import DoomMarine
from doom.rules import KEY_PICKUPS, WEAPON_PICKUPS
from doom.visual import sprite_view


class DoomGeometry(Actor):
    # Collision against the faces themselves, as the level is drawn.
    mesh = component(ProceduralMeshComponent, use_complex_as_simple_collision=True)


ANIMATION_STEP = 0.05
DROP_LIFT = 2.0  # map units
FLOOR_ITEMS: dict[int, SpriteList] = {}


def follow_floor(mode: LevelRuntime, sector: int) -> None:
    """Called by the floor mover: pickups standing in the sector ride its floor."""
    if sector not in FLOOR_ITEMS:
        return
    kept: list[DoomSprite] = []
    for item in FLOOR_ITEMS[sector].items:
        if valid(item):
            kept.append(item)
    FLOOR_ITEMS[sector] = SpriteList(kept)
    floor = mode.sector_floor(sector)
    for item in kept:
        if not item.taken:
            x, y = xy(item)
            Actor.K2_SetActorLocation(item, vec(x, y, floor), False, True)


class SpriteActor(Actor):
    """What a sprite-drawn actor shows: the lump on its billboard."""

    key: str
    image_flipped: bool
    kind: int = replicated(0)  # which pickup it is (Python declares it on DoomSprite)


def sprite_image(
    actor: SpriteActor, billboard: MaterialBillboardComponent, key: str, flipped: bool, base_z: float = 0.0
) -> bool:
    """Show a sprite lump on the actor's camera-facing billboard; True when the picture changed."""
    mode = mode_now()
    if mode is None or not mode.ready:
        return False
    if key not in mode.data.sprites:
        rotation = int(key[5:6]) if key[5:6].isdigit() else 0
        key, flipped = sprite_view(mode.data, key[:5], rotation)
    if not key or (key == actor.key and flipped == actor.image_flipped):
        return False
    actor.image_flipped = flipped
    actor.key = key
    show_sprite(billboard, mode, key, flipped, base_z, actor.kind in ITEMS or key.startswith("BAR1"))
    return True


class DoomSprite(SpriteActor):
    """Item, decoration or effect drawn as a camera-facing billboard (Unreal turns it, not the game).

    Static sprites never tick. A pickup wakes up only while the player is inside its trigger box
    (the exact reach check stays in tick); animated pickups and pickups on moving floors always tick.
    """

    pickup_zone = component(BoxComponent)
    billboard = component(MaterialBillboardComponent, parent="pickup_zone")
    ticks: bool
    # Replicated: which pickup it is, which picture it shows, and whether a player took it.
    pose: str = rep_notify("", "on_pose")
    taken: bool = rep_notify(False, "on_taken")
    dropped: bool = replicated(False)
    thing_id: int
    prepared: bool
    always_tick: bool
    lift: Vector
    floor_sector: int

    def post_init(self) -> None:
        self.key = ""
        self.thing_id = -1
        self.prepared = False
        self.always_tick = False
        self.lift = KismetMathLibrary.MakeVector(0.0, 0.0, 0.0)
        self.floor_sector = -1
        BoxComponent.SetBoxExtent(self.pickup_zone, KismetMathLibrary.MakeVector(36 * SCALE, 36 * SCALE, 60 * SCALE), False)
        SceneComponent.SetMobility(self.billboard, EComponentMobility.Movable)
        PrimitiveComponent.SetCollisionEnabled(self.billboard, ECollisionEnabled.NoCollision)
        PrimitiveComponent.SetCollisionProfileName(self.pickup_zone, "OverlapAllDynamic")
        PrimitiveComponent.SetCollisionEnabled(self.pickup_zone, ECollisionEnabled.NoCollision)

    def begin_play(self) -> None:
        if net.networked() and Actor.HasAuthority(self):
            net.replicate(self, True)
        # Unreal starts every ticking class enabled; only moving sprites keep it.
        Actor.SetActorTickEnabled(self, self.ticks or self.always_tick)
        self.apply_replicated()

    # -- replication ---------------------------------------------------------------------------------------

    def on_pose(self) -> None:
        self.apply_replicated()

    def on_taken(self) -> None:
        Actor.SetActorHiddenInGame(self, self.taken)

    def apply_replicated(self) -> None:
        """A client's replica shows what the server says (once its level is built)."""
        if Actor.HasAuthority(self):
            return
        mode = mode_now()
        if mode is None or not mode.ready:
            return
        if self.pose:
            self.show(self.pose)
        Actor.SetActorHiddenInGame(self, self.taken)
        Actor.SetActorTickEnabled(self, self.dropped and not self.taken)

    def prepare(self, mode: LevelRuntime) -> None:
        """Once the sprite has its kind: decide what, if anything, has to run each frame."""
        self.prepared = True
        if self.kind in ITEMS:
            x, y = xy(self)
            self.floor_sector = mode.sector_at(x, y)
            # A dropped item stands on its corpse: it needs the per-frame pull towards the camera (see tick).
            self.always_tick = self.kind in ITEM_STATES or self.dropped
            # Sprites on a floor that can move are repositioned by the mover code (follow_floor).
            kept: list[DoomSprite] = []
            for item in FLOOR_ITEMS[self.floor_sector].items:
                if valid(item):
                    kept.append(item)
            kept.append(self)
            FLOOR_ITEMS[self.floor_sector] = SpriteList(kept)

    def arm(self) -> None:
        """(Re)arm a pickup: trigger box on, ticking when always needed or a player already stands in it."""
        PrimitiveComponent.SetCollisionEnabled(self.pickup_zone, ECollisionEnabled.QueryOnly)
        if self.always_tick:
            # Animated pickups only need a frame change every 6 tics; every frame once the player is close.
            Actor.SetActorTickInterval(self, ANIMATION_STEP)
        inside = False
        for marine in net.marines():
            if Actor.IsOverlappingActor(self, marine):
                inside = True
        Actor.SetActorTickEnabled(self, self.always_tick or inside)

    def image(self, key: str, flipped: bool = False) -> None:
        """Show a picture (the server also tells the clients, through `pose`)."""
        if self.pose != key:
            self.pose = key
        self.show(key, flipped)

    def show(self, key: str, flipped: bool = False) -> None:
        mode = mode_now()
        if mode is None or not mode.ready:
            return
        if not self.prepared:
            self.prepare(mode)
        changed = sprite_image(self, self.billboard, key, flipped)
        if changed:
            self.lift = KismetMathLibrary.MakeVector(0.0, 0.0, 0.0)  # show_sprite put the billboard back
        if (
            changed
            and Actor.HasAuthority(self)
            and self.kind in ITEMS
            and not self.taken
            and not Actor.IsActorTickEnabled(self)
        ):
            self.arm()

    def actor_begin_overlap(self, other_actor: Actor) -> None:
        if isinstance(other_actor, DoomMarine) and not self.taken and Actor.HasAuthority(self):
            Actor.SetActorTickInterval(self, 0.0)
            Actor.SetActorTickEnabled(self, True)

    def actor_end_overlap(self, other_actor: Actor) -> None:
        if isinstance(other_actor, DoomMarine) and Actor.HasAuthority(self):
            if self.always_tick:
                Actor.SetActorTickInterval(self, ANIMATION_STEP)
            else:
                Actor.SetActorTickEnabled(self, False)

    def face_camera(self, player: DoomMarine) -> None:
        """Keep a dropped item's billboard DROP_LIFT map units nearer the camera than its corpse's.

        Both camera-facing quads stand at the same spot, so they have the same depth and z-fight (flicker).
        Masked sprites cannot be sorted, and a depth bias in the billboard material does not compile for
        material billboards; moving the quad towards the viewer is the only thing that always wins.
        """
        offset = SceneComponent.K2_GetComponentLocation(player.camera) - Actor.K2_GetActorLocation(self)
        length = math.sqrt(offset.x ** 2 + offset.y ** 2 + offset.z ** 2)
        k = DROP_LIFT * SCALE / length if length > 1 else 0.0
        lift = offset * k
        SceneComponent.K2_AddRelativeLocation(self.billboard, lift - self.lift, False, True)
        self.lift = lift

    def tick(self, delta_seconds: float) -> None:
        mode = mode_now()
        viewer = cast(DoomMarine, player_now())
        if mode is None or viewer is None or mode.paused():
            return
        if not Actor.HasAuthority(self):
            if self.dropped and not self.taken:
                self.face_camera(viewer)
            return
        if self.taken:
            Actor.SetActorTickEnabled(self, False)
            return
        x, y = xy(self)
        if self.kind in ITEM_STATES:
            self.image(state_frame(ITEM_STATES[self.kind].frames, mode.elapsed, True))
        if self.dropped:
            self.face_camera(viewer)
        if self.kind not in ITEMS:
            return
        for marine in net.marines():
            ps = marine.doom_state()
            if ps is None or ps.dead:
                continue
            px, py = xy(marine)
            height_delta = (
                Actor.K2_GetActorLocation(self).z
                - Actor.K2_GetActorLocation(marine).z
                + CapsuleComponent.GetScaledCapsuleHalfHeight(marine.CapsuleComponent)
            )
            if (
                # Original PIT_CheckThing overlaps square XY bounds: player16 + pickup20.
                abs(px - x) < 36
                and abs(py - y) < 36
                and -8 * SCALE <= height_delta
                and height_delta <= 56 * SCALE
                and cast(DoomHangarMode, mode).pickup(self.kind, self.dropped, marine)
            ):
                if (
                    net.networked()
                    and not self.dropped
                    and (self.kind in KEY_PICKUPS or (self.kind in WEAPON_PICKUPS and mode.match().weapons_stay))
                ):
                    continue  # Keys, and the weapons of co-op and deathmatch, stay for the others.
                self.taken = True
                cast(DoomHangarMode, mode).item_taken(self)
                PrimitiveComponent.SetCollisionEnabled(self.pickup_zone, ECollisionEnabled.NoCollision)
                Actor.SetActorHiddenInGame(self, True)
                Actor.SetActorTickEnabled(self, False)
                break


class DoomBarrel(SpriteActor):
    """Explodes when shot: damages what is around it (128 - distance), including other barrels."""

    body = component(BoxComponent)
    billboard = component(MaterialBillboardComponent, parent="body")
    pose: str = rep_notify("", "on_pose")
    exploded: bool = rep_notify(False, "on_exploded")
    thing_id: int
    health: int
    clock: float

    def post_init(self) -> None:
        self.key = ""
        self.thing_id = -1
        self.health = 20
        self.clock = 0.0
        BoxComponent.SetBoxExtent(self.body, KismetMathLibrary.MakeVector(10 * SCALE, 10 * SCALE, 21 * SCALE), False)
        SceneComponent.SetMobility(self.billboard, EComponentMobility.Movable)
        PrimitiveComponent.SetCollisionEnabled(self.billboard, ECollisionEnabled.NoCollision)
        PrimitiveComponent.SetCollisionProfileName(self.body, "BlockAll")

    def begin_play(self) -> None:
        if net.networked() and Actor.HasAuthority(self):
            net.replicate(self)
        # The idle flicker changes 3 times a second; only the explosion needs every frame.
        Actor.SetActorTickInterval(self, 0.05)
        self.apply_replicated()

    def on_pose(self) -> None:
        self.apply_replicated()

    def on_exploded(self) -> None:
        if self.exploded:
            PrimitiveComponent.SetCollisionEnabled(self.body, ECollisionEnabled.NoCollision)

    def apply_replicated(self) -> None:
        if Actor.HasAuthority(self):
            return
        mode = mode_now()
        if mode is not None and mode.ready and self.pose:
            self.show(self.pose)

    def image(self, key: str, flipped: bool = False) -> None:
        if self.pose != key:
            self.pose = key
        self.show(key, flipped)

    def show(self, key: str, flipped: bool = False) -> None:
        if sprite_image(self, self.billboard, key, flipped, -21 * SCALE) and not self.exploded and Actor.HasAuthority(self):
            Actor.SetActorTickEnabled(self, True)
            Actor.SetActorTickInterval(self, 0.05)

    def hurt(self, damage: int, source: Actor = None) -> None:
        if self.exploded or not Actor.HasAuthority(self):
            return
        self.health -= damage
        if self.health <= 0:
            self.exploded = True
            self.clock = 0.0
            PrimitiveComponent.SetCollisionEnabled(self.body, ECollisionEnabled.NoCollision)
            Actor.SetActorTickInterval(self, 0.0)
            mode = cast(DoomHangarMode, mode_now())
            if mode:
                mode.sound("DSBAREXP", at=Actor.K2_GetActorLocation(self))
                mode.blast(self, 128.0, source)

    def tick(self, delta_seconds: float) -> None:
        mode = mode_now()
        if mode is None or mode.paused() or not Actor.HasAuthority(self):
            return
        if not self.exploded:
            self.image("BAR1" + "AB"[int(mode.elapsed * 3) % 2] + "0")
            return
        self.clock += delta_seconds
        end = 0.0
        for frame in BARREL_EXPLOSION:
            end += frame.tics * TIC
            if self.clock < end:
                self.image(frame.key)
                return
        Actor.SetActorHiddenInGame(self, True)
        Actor.SetActorTickEnabled(self, False)


class DoomEffect(DoomSprite):
    """A short-lived effect (puff, blood, teleport flash): each machine spawns its own, none replicates."""

    effect_name: str
    age: float

    def post_init(self) -> None:
        super().post_init()
        self.ticks = True
        Actor.SetReplicates(self, False)
        self.effect_name = "teleport"
        self.age = 0.0

    def begin_play(self) -> None:
        Actor.SetActorTickEnabled(self, True)

    def image(self, key: str, flipped: bool = False) -> None:
        self.show(key, flipped)

    def tick(self, delta_seconds: float) -> None:
        mode = mode_now()
        if mode is None or mode.paused():
            return
        self.age += delta_seconds
        total = 0
        for frame in EFFECT_STATES[self.effect_name].frames:
            total += frame.tics
        if self.age >= total * TIC:
            Actor.K2_DestroyActor(self)
        else:
            self.image(state_frame(EFFECT_STATES[self.effect_name].frames, self.age))


class DoomSkyLight(Actor):
    """The lit mode's sky light. The engine's SkyLight would do, but its sky distance threshold can only be set
    on the component's template (Blueprints read it, they cannot write it): Python sets it to 15000."""

    light = component(SkyLightComponent, SkyDistanceThreshold=15000.0)
