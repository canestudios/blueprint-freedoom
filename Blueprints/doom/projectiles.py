from doom import rng
from doom.animation import PROJECTILE_STATES, state_frame
from doom.common import SCALE, TIC, mode_now, player_now, ray, xy
from doom.mode import DoomHangarMode
from doom.monsters import DoomDemon, same_species
from doom.player import DoomMarine
from doom.visual import projectile_family, sprite_view, view_rotation
from doom.world import DoomBarrel, DoomSprite


class DoomProjectile(DoomSprite):
    dx: float = replicated(1.0)  # where it flies (map plane): clients turn its sprite
    dy: float = replicated(0.0)
    dz: float
    shooter: Actor
    friendly: bool
    age: float
    stage: str
    sprayed: bool
    speed: float
    damage: int
    radius: float
    weapon: str
    family: str
    configured: bool

    def post_init(self) -> None:
        super().post_init()
        self.ticks = True
        self.dx = 1.0
        self.shooter = None
        self.friendly = False
        self.age = 0.0
        self.stage = "flight"
        self.sprayed = False
        self.configured = False

    def show(self, key: str, flipped: bool = False) -> None:
        mode = mode_now()
        player = player_now()
        if mode is not None and mode.ready and player is not None:
            facing = math.degrees(math.atan2(-self.dy, self.dx))
            x, y = xy(self)
            px, py = xy(player)
            rotation = view_rotation(x, y, px, py, facing)
            key, flipped = sprite_view(mode.data, key[:5], rotation)
        super().show(key, flipped)

    def configure(
        self, direction: Vector, owner: Actor, key: str, speed: float, damage: int, radius: float, weapon: str
    ) -> None:
        self.dx = direction.x
        self.dy = direction.y
        self.dz = direction.z
        self.shooter = owner
        self.friendly = isinstance(owner, DoomMarine)
        self.speed = speed
        self.damage = damage
        self.radius = radius
        self.weapon = weapon
        self.family = projectile_family(key, weapon)
        self.configured = True
        self.image(key)

    def tick(self, delta_seconds: float) -> None:
        runtime = mode_now()
        if not Actor.HasAuthority(self):
            if runtime is not None and runtime.ready and self.pose:
                self.show(self.pose)  # a replica only turns towards the local camera
            return
        if runtime is None or runtime.paused() or not self.configured:
            return
        mode = cast(DoomHangarMode, runtime)  # only the server's projectile flies
        self.age += delta_seconds
        states = PROJECTILE_STATES[self.family]
        if self.stage == "explosion":
            if self.weapon == "bfg" and not self.sprayed and self.age >= 16 * TIC:
                self.sprayed = True
                self.bfg_spray(mode)
            total = 0
            for frame in states.impact:
                total += frame.tics
            if self.age >= total * TIC:
                Actor.K2_DestroyActor(self)
            else:
                self.image(state_frame(states.impact, self.age))
            return
        self.image(state_frame(states.flight, self.age, True))
        start = Actor.K2_GetActorLocation(self)
        distance = self.speed * SCALE * delta_seconds
        end = KismetMathLibrary.MakeVector(
            start.x + self.dx * distance, start.y + self.dy * distance, start.z + self.dz * distance
        )
        owner = self.shooter
        if owner is None and self.friendly:
            owner = player_now()
        ignore: list[Actor] = [self]
        if valid(owner):
            ignore.append(owner)
        hit, point = ray(start, end, ignore)
        if hit is None and self.age < 8:
            Actor.K2_SetActorLocation(self, end, False, True)
            return
        demon = cast(DoomDemon, hit)
        barrel = cast(DoomBarrel, hit)
        marine = cast(DoomMarine, hit)
        owner_demon = cast(DoomDemon, owner)
        if demon is not None and owner_demon is not None and same_species(owner_demon, demon):
            pass  # Same species: the missile explodes without hurting.
        elif demon is not None:
            demon.hurt(self.damage * rng.randint(1, 8), owner)
        elif barrel is not None:
            barrel.hurt(self.damage * rng.randint(1, 8), owner)
        elif marine is not None:
            mode.hurt(self.damage * rng.randint(1, 8), marine, owner)
        if self.radius:
            mode.blast(self, self.radius, owner)
        self.stage = "explosion"
        self.age = 0.0
        self.image(states.impact[0].key)
        mode.sound("DSBAREXP" if self.radius else "DSFIRXPL", 0.6, at=Actor.K2_GetActorLocation(self))

    def bfg_spray(self, mode: DoomHangarMode) -> None:
        owner = self.shooter
        if valid(owner):
            # Original BFG spray: forty hitscan rays in a 90-degree fan from the shooter.
            origin = Actor.K2_GetActorLocation(owner)
            yaw = math.atan2(self.dy, self.dx)
            ignore: list[Actor] = [self, owner]
            for i in range(40):
                angle = yaw - math.pi / 4 + i * math.pi / 80
                target = KismetMathLibrary.MakeVector(
                    origin.x + math.cos(angle) * 4096, origin.y + math.sin(angle) * 4096, origin.z
                )
                victim, point = ray(origin, target, ignore)
                demon = cast(DoomDemon, victim)
                barrel = cast(DoomBarrel, victim)
                marine = cast(DoomMarine, victim)
                rival = marine is not None and mode.networked
                if rival or demon is not None or barrel is not None:
                    mode.effect("bfg_hit", Actor.K2_GetActorLocation(victim))
                    damage = 0
                    for roll in range(15):
                        damage += rng.randint(1, 8)
                    if marine is not None:
                        mode.hurt(damage, marine, owner)
                    elif demon is not None:
                        demon.hurt(damage, owner)
                    else:
                        barrel.hurt(damage, owner)
