from doom import net, rng, specials
from doom.animation import ATTACK_FRAMES, DEATH_STATES, IDLE_STATES, PAIN, PAIN_FRAMES, WALK_STATES, state_frame
from doom.common import ITEMS, SCALE, TIC, mode_now, player_now, ray, show_sprite, vec, xy
from doom.data import ActionFrame, IntPair, MonsterInfo, Temper
from doom.mode import DoomHangarMode
from doom.player import DoomMarine
from doom.projectiles import DoomProjectile
from doom.rules import MONSTER_INFO
from doom.visual import sprite_view, view_rotation
from doom.world import DoomBarrel, DoomSprite

GRUDGE_SECONDS = 9.0  # how long a monster fights another monster that hurt it, deaf to other attackers
MELEE_GAP = 24  # map units between two bodies' edges within which a melee attack lands
CLOSE_SENSE = 64  # map units within which a sleeping monster notices a visible player even behind it
LEG_SECONDS = 1.6  # longest walk between two ranged-attack decisions (below Nightmare)
HESITATION_SPAN = 400  # map units beyond `eager` over which the chance to hold fire grows to its cap

# How readily each ranged attacker fires, by sprite prefix: (eager, cap). Within `eager` map units it always
# fires; farther away, the chance that it holds fire grows with the distance, up to `cap`. Long-range monsters
# are eager from farther away, and the Cyberdemon holds back least.
TEMPERAMENT: dict[str, Temper] = {
    "POSS": (160, 0.8),
    "SPOS": (160, 0.8),
    "TROO": (64, 0.8),
    "HEAD": (160, 0.8),
    "SKUL": (320, 0.8),
    "BOSS": (64, 0.8),
    "CYBR": (320, 0.6),
    "SPID": (320, 0.8),
}


def chase_tics(kind: int, fast: bool) -> int:
    """Tics between two thinks of a hunting monster; on Nightmare the demons think twice as often."""
    tics = MONSTER_INFO[kind].chase_tics
    return max(1, tics // 2) if fast and kind in (3002, 58) else tics


def walk_speed(kind: int, fast: bool) -> float:
    """Unreal max speed for a monster that walks `speed` map units every think."""
    return MONSTER_INFO[kind].speed / chase_tics(kind, fast) / TIC * SCALE


def same_species(a: DoomDemon, b: DoomDemon) -> bool:
    # Baron of Hell and Hell Knight share one species.
    return a.type_id == b.type_id or (a.type_id in (3003, 69) and b.type_id in (3003, 69))


class DoomDemon(Character):
    sprite = component(MaterialBillboardComponent, parent="CapsuleComponent")
    # What clients need to draw it: which monster, which sprite frame, where it faces, whether it is dead.
    type_id: int = replicated(3004)
    pose: str = rep_notify("", "on_pose")
    # Where it looks, in map degrees. Python keeps the server's value in `_facing` and replicates a copy
    # (`facing_rep`) that a client's `facing` reads; one replicated variable does both here.
    facing: float = replicated(0.0)
    dead: bool = rep_notify(False, "on_dead")
    prefix: str
    thing_id: int
    spawn_x: float
    spawn_y: float
    spawn_z: float
    spawn_health: int
    health: int
    attack_sound: str
    frame: str
    view_key: str
    view_rotation: int
    flipped: bool
    clock: float
    flags: int
    ambush: bool  # Thing flag 8 ("deaf"): sound alone only wakes it when it can see the target.
    reactiontime: int
    leg: float  # seconds left of the current walk; a ranged attacker decides whether to fire when it ends
    provoked: bool  # hurt into pain: fires back at its next chance
    winded: bool  # fired at its last think: the next one only walks
    chase_clock: float
    look_clock: float
    awake: bool
    path: list[Vector2D]
    path_timer: float
    anim: list[ActionFrame]
    anim_time: float
    gibbed: bool  # crushed corpse: POL5 (the pool of gibs), no longer in the way
    fired: bool
    action_event: int
    charge_time: float
    charge_direction: Vector
    target: DoomDemon
    grudge: float

    def post_init(self) -> None:
        self.type_id = 3004
        self.prefix = "POSS"
        self.thing_id = -1
        self.spawn_health = 20
        self.health = 20
        self.attack_sound = "DSPISTOL"
        self.frame = ""
        self.view_key = ""
        self.reactiontime = 8
        self.leg = 0.0
        self.chase_clock = rng.random() * 4 * TIC  # Stagger the monsters' first think.
        self.look_clock = rng.randint(1, 10) * TIC  # sleepers do not all look up on the same tic
        self.action_event = -1
        SceneComponent.SetMobility(self.sprite, EComponentMobility.Movable)
        PrimitiveComponent.SetCollisionEnabled(self.sprite, ECollisionEnabled.NoCollision)
        CapsuleComponent.SetCapsuleSize(self.CapsuleComponent, 36.0, 56.0, True)
        PrimitiveComponent.SetCollisionResponseToChannel(
            self.CapsuleComponent, ECollisionChannel.ECC_Visibility, ECollisionResponse.ECR_Block
        )
        movement = as_(CharacterMovementComponent, self.CharacterMovement)
        movement.bRunPhysicsWithNoController = True
        CharacterMovementComponent.SetMovementMode(movement, EMovementMode.MOVE_Walking)
        movement.MaxWalkSpeed = 160.0
        movement.MaxStepHeight = 48.0

    def info(self) -> MonsterInfo:
        found, known = MONSTER_INFO.find(self.type_id)
        if known:
            return found
        return MONSTER_INFO[3004]

    def begin_play(self) -> None:
        if net.networked() and Actor.HasAuthority(self):
            net.replicate(self, True)
        self.apply_replicated()

    # -- replication ---------------------------------------------------------------------------------------

    def on_pose(self) -> None:
        self.apply_replicated()

    def on_dead(self) -> None:
        """A client's replica dies (or, for a Nightmare respawn, comes back) with the server's monster."""
        movement = as_(CharacterMovementComponent, self.CharacterMovement)
        if self.dead:
            MovementComponent.StopMovementImmediately(movement)
            CharacterMovementComponent.SetMovementMode(movement, EMovementMode.MOVE_None)
            PrimitiveComponent.SetCollisionEnabled(self.CapsuleComponent, ECollisionEnabled.NoCollision)
        else:
            PrimitiveComponent.SetCollisionEnabled(self.CapsuleComponent, ECollisionEnabled.QueryAndPhysics)
            CharacterMovementComponent.SetMovementMode(movement, EMovementMode.MOVE_Walking)

    def apply_replicated(self) -> None:
        if not Actor.HasAuthority(self):
            self.refresh_view()

    def image(self, key: str) -> None:
        """Show a frame (a Doom lump name; the server also tells the clients, through `pose`)."""
        stem = key[:5]
        if self.pose != stem:
            self.pose = stem
        self.refresh_view()

    def refresh_view(self) -> None:
        """Pick the rotation of the current frame as seen from the camera of this machine, and show it."""
        mode = mode_now()
        if mode is None or not mode.ready or not self.pose:
            return
        viewer = player_now()
        rotation = 1
        if viewer:
            x, y = xy(self)
            vx, vy = xy(viewer)
            rotation = view_rotation(x, y, vx, vy, self.facing)
        if self.frame and self.pose == self.view_key and rotation == self.view_rotation:
            return
        self.view_key = self.pose
        self.view_rotation = rotation
        key, flipped = sprite_view(mode.data, self.pose[:5], rotation)
        if not key:
            return
        if key == self.frame and flipped == self.flipped:
            return
        self.flipped = flipped
        self.frame = key
        show_sprite(self.sprite, mode, key, flipped, -56.0, False, self.type_id == 58)

    def current_target(self) -> Pawn:
        """The live monster this one is fighting, else the player."""
        if self.target is not None and (not valid(self.target) or self.target.dead):
            self.target = None
            self.grudge = 0.0
        if self.target is not None:
            return self.target
        mode = cast(DoomHangarMode, mode_now())
        if mode is not None:
            return mode.closest_player(self)
        return player_now()

    def retarget(self, source: Actor) -> None:
        """Who it fights after `source` hurt it. A hurt from another monster starts a grudge: it turns on
        that monster for GRUDGE_SECONDS and ignores other attackers meanwhile. Outside a grudge, a hurt from a
        player sends it back after the players."""
        if self.grudge > 0 or source is None or source == self or not valid(source):
            return
        demon = cast(DoomDemon, source)
        if demon is not None:
            if not demon.dead:
                self.target = demon
                self.grudge = GRUDGE_SECONDS
        elif isinstance(source, DoomMarine):
            self.target = None

    def hurt(self, damage: int, source: Actor = None) -> None:
        if self.dead or not Actor.HasAuthority(self):
            return
        self.health -= damage
        self.awake = True
        if self.health > 0:
            self.retarget(source)
        if self.health <= 0:
            self.dead = True
            self.clock = 0.0
            movement = as_(CharacterMovementComponent, self.CharacterMovement)
            MovementComponent.StopMovementImmediately(movement)
            # Without collision a walking character would fall through the floor.
            CharacterMovementComponent.SetMovementMode(movement, EMovementMode.MOVE_None)
            PrimitiveComponent.SetCollisionEnabled(self.CapsuleComponent, ECollisionEnabled.NoCollision)
            mode = cast(DoomHangarMode, mode_now())
            if mode:
                mode.kills += 1
                marine = cast(DoomMarine, source)
                if marine is not None and marine.doom_state() is not None:
                    marine.doom_state().kills += 1
                specials.boss_death(mode, self)
                if self.type_id in (3004, 9):
                    x, y = xy(self)
                    drop = spawn(DoomSprite, vec(x, y, mode.floor(x, y)))
                    drop.kind = 2007 if self.type_id == 3004 else 2001
                    drop.dropped = True
                    drop.image(ITEMS[drop.kind])
                    mode.objects.append(drop)
                mode.sound("DSPODTH1" if self.prefix != "TROO" else "DSBGDTH1", at=Actor.K2_GetActorLocation(self))
        elif self.charge_time > 0:
            # A hit stops a charging skull; it is not in pain.
            self.charge_time = 0.0
            self.anim.clear()
        elif rng.randrange(256) < self.info().painchance:  # painchance is out of 256
            self.provoked = True
            self.act(PAIN_FRAMES[self.prefix].frames)
            mode = cast(DoomHangarMode, mode_now())
            if mode:
                mode.sound(PAIN[self.prefix], 0.5, at=Actor.K2_GetActorLocation(self))

    def nightmare_respawn(self, mode: DoomHangarMode) -> None:
        """Nightmare: the corpse vanishes in a teleport fog and the monster stands again at its spawn point."""
        corpse = Actor.K2_GetActorLocation(self)
        spawn_point = vec(self.spawn_x, self.spawn_y, self.spawn_z)
        self.health = self.spawn_health
        self.dead = False
        self.awake = False
        self.gibbed = False
        self.reactiontime = 18
        self.provoked = False
        self.winded = False
        self.leg = 0.0
        self.grudge = 0.0
        self.target = None
        self.anim.clear()
        self.charge_time = 0.0
        Actor.K2_SetActorLocation(self, spawn_point, False, True)
        Actor.SetActorHiddenInGame(self, False)  # a lost soul hides when its death animation ends
        PrimitiveComponent.SetCollisionEnabled(self.CapsuleComponent, ECollisionEnabled.QueryAndPhysics)
        CharacterMovementComponent.SetMovementMode(
            as_(CharacterMovementComponent, self.CharacterMovement),
            EMovementMode.MOVE_Flying if self.type_id in (3005, 3006) else EMovementMode.MOVE_Walking,
        )
        self.clock = 0.0
        self.image(self.prefix + "A1")
        mode.effect("teleport", corpse)
        mode.effect("teleport", spawn_point)
        mode.sound("DSTELEPT", at=spawn_point)

    def gib(self) -> None:
        """A corpse that no longer fits under a ceiling becomes a pool of blood and gibs (POL5)."""
        if not self.dead or self.gibbed:
            return
        self.gibbed = True
        Actor.SetActorHiddenInGame(self, False)
        self.image("POL5A0")
        mode = mode_now()
        if mode is not None:
            mode.sound("DSSLOP", at=Actor.K2_GetActorLocation(self))

    def act(self, frames: list[ActionFrame]) -> None:
        """Play an action (attack, pain): the monster stands still until it ends."""
        self.anim = frames
        self.anim_time = 0.0
        self.fired = False
        self.action_event = -1
        self.charge_time = 0.0

    def tempo(self, mode: DoomHangarMode) -> float:
        return 2.0 if mode.skill == 5 and self.type_id in (3002, 58) else 1.0

    def sees(self, other: Actor) -> bool:
        ignore: list[Actor] = [self]
        hit, point = ray(Actor.K2_GetActorLocation(self), Actor.K2_GetActorLocation(other), ignore)
        return hit == other

    def in_reach(self, other: Actor, visible: bool) -> bool:
        """Whether a melee attack would land: the bodies' edges within MELEE_GAP, and the target in sight."""
        demon = cast(DoomDemon, other)
        other_radius = demon.info().radius if demon is not None else 16  # a marine's radius
        x, y = xy(self)
        tx, ty = xy(other)
        if math.hypot(tx - x, ty - y) > self.info().radius + other_radius + MELEE_GAP:
            return False
        return visible

    def decides_to_fire(self, other: Actor, visible: bool) -> bool:
        """Whether a ranged attacker fires now (see TEMPERAMENT). It needs sight of the target; once
        provoked it answers at once; while it is still waking up (reactiontime) it holds."""
        if not visible:
            return False
        if self.provoked:
            self.provoked = False
            return True
        if self.reactiontime > 0:
            return False
        eager = 160
        cap = 0.8
        if self.prefix in TEMPERAMENT:
            eager = TEMPERAMENT[self.prefix].eager
            cap = TEMPERAMENT[self.prefix].cap
        x, y = xy(self)
        tx, ty = xy(other)
        hesitation = min(cap, max(0.0, math.hypot(tx - x, ty - y) - eager) / HESITATION_SPAN)
        return rng.random() >= hesitation

    def look(self, mode: DoomHangarMode, player: Pawn) -> bool:
        """Does this sleeper notice the player (a sound in its sector, or sight in its front 180 degrees)?"""
        marine = cast(DoomMarine, player)
        if marine is not None and marine.doom_state() is not None and marine.doom_state().dead:
            return False
        x, y = xy(self)
        if mode.sound_targets.get(mode.sector_at(x, y)) is not None and (not self.ambush or self.sees(player)):
            return True
        if not self.sees(player):
            return False
        px, py = xy(player)
        turn = (math.degrees(math.atan2(py - y, px - x)) - self.facing + 180) % 360 - 180
        return abs(turn) <= 90 or math.hypot(px - x, py - y) <= CLOSE_SENSE

    def attack_decision(self, mode: DoomHangarMode, other: Pawn) -> None:
        x, y = xy(self)
        tx, ty = xy(other)
        self.facing = math.degrees(math.atan2(ty - y, tx - x))
        self.act(ATTACK_FRAMES[self.prefix].frames)
        self.play_action(0.0, mode, other)

    def new_leg(self) -> None:
        self.leg = rng.uniform(0.0, LEG_SECONDS)
        self.path_timer = 0.0  # and a fresh route

    def think(self, mode: DoomHangarMode, player: Pawn) -> bool:
        """A hunting monster's periodic decision: strike, fire or walk on. True when it attacks; the walking
        itself runs every frame in tick.

        A melee attacker strikes whenever its target is in reach. A ranged attacker considers firing when its
        walk leg ends (on Nightmare, at every think), and after firing it walks for a think before the next
        decision."""
        other = self.current_target() or player
        self.reactiontime = max(0, self.reactiontime - 1)
        x, y = xy(self)
        tx, ty = xy(other)
        self.facing = math.degrees(math.atan2(ty - y, tx - x))
        fast = mode.skill == 5
        visible = self.sees(other)
        info = self.info()
        if self.winded:
            self.winded = False
            if not fast:
                self.new_leg()
        elif info.melee and self.in_reach(other, visible):
            self.attack_decision(mode, other)
            return True
        elif info.missile and (fast or self.leg <= 0) and self.decides_to_fire(other, visible):
            self.attack_decision(mode, other)
            self.winded = True
            return True
        if self.leg <= 0:
            self.new_leg()
        else:
            self.leg -= chase_tics(self.type_id, fast) * TIC
        if visible:
            self.path.clear()
        elif self.path_timer <= 0 and mode.route_budget > 0:
            mode.route_budget -= 1
            self.path_timer = 0.8
            self.path = mode.route(KismetMathLibrary.MakeVector2D(x, y), KismetMathLibrary.MakeVector2D(tx, ty))
        return False

    def play_action(self, delta_seconds: float, mode: DoomHangarMode, other: Pawn) -> None:
        self.anim_time += delta_seconds * self.tempo(mode)
        end = 0.0
        for index, step in enumerate(self.anim):
            start = end
            end += step.tics * TIC
            if step.strikes and self.anim_time >= start and index > self.action_event:
                self.action_event = index
                self.fired = True
                self.shoot(mode, other)
            if self.anim_time < end:
                self.image(self.prefix + step.letter + "1")
                return
        self.anim.clear()

    def shoot(self, mode: DoomHangarMode, other: Pawn) -> None:
        x, y = xy(self)
        px, py = xy(other)
        self.facing = math.degrees(math.atan2(py - y, px - x))
        here = Actor.K2_GetActorLocation(self)
        there = Actor.K2_GetActorLocation(other)
        if self.prefix == "SKUL":
            direction = there - here
            self.charge_direction = direction / max(1.0, KismetMathLibrary.VSize(direction))
            self.charge_time = 2.0
            return
        ignore: list[Actor] = [self]
        hit, point = ray(here, there, ignore)
        if self.prefix in ("TROO", "SARG", "BOSS", "HEAD") and self.in_reach(other, hit == other):
            # Imps, demons, barons and cacodemons bite or claw when in reach, and shoot otherwise.
            dice: dict[str, IntPair] = {"TROO": (8, 3), "SARG": (10, 4), "BOSS": (8, 10), "HEAD": (6, 10)}
            self.damage_target(mode, other, rng.randint(1, dice[self.prefix].a) * dice[self.prefix].b)
            mode.sound("DSCLAW", 0.35, at=Actor.K2_GetActorLocation(self))
        elif self.prefix in ("POSS", "SPOS", "SPID"):
            mode.sound(self.attack_sound, 0.35, at=Actor.K2_GetActorLocation(self))
            if hit == other:
                self.damage_target(mode, other, rng.randint(1, 5) * 3 * (3 if self.prefix in ("SPOS", "SPID") else 1))
        elif self.prefix != "SARG":
            keys: dict[str, str] = {"TROO": "BAL1A0", "HEAD": "BAL2A0", "BOSS": "BAL7A1", "CYBR": "MISLA1"}
            bolt = spawn(DoomProjectile, here)
            direction = there - here
            direction = direction / max(1.0, KismetMathLibrary.VSize(direction))
            # Missile speeds, map units a tic: imp and cacodemon balls 10, baron 15 (doubled on Nightmare),
            # rocket 20.
            speed = 700.0 if self.prefix == "CYBR" else (525.0 if self.prefix == "BOSS" else 350.0)
            bolt.configure(
                direction,
                self,
                keys[self.prefix],
                speed * (2 if mode.skill == 5 and self.prefix != "CYBR" else 1),
                20 if self.prefix == "CYBR" else 8 if self.prefix == "BOSS" else 3,
                128.0 if self.prefix == "CYBR" else 0.0,
                "monster",
            )
            mode.objects.append(bolt)
            mode.sound(self.attack_sound, 0.35, at=Actor.K2_GetActorLocation(self))

    def damage_target(self, mode: DoomHangarMode, other: Actor, damage: int) -> None:
        marine = cast(DoomMarine, other)
        demon = cast(DoomDemon, other)
        barrel = cast(DoomBarrel, other)
        if marine is not None:
            mode.hurt(damage, marine)
        elif demon is not None:
            demon.hurt(damage, self)
        elif barrel is not None:
            barrel.hurt(damage, self)

    def tick(self, delta_seconds: float) -> None:
        runtime = mode_now()
        if runtime is None:
            return
        if not Actor.HasAuthority(self):
            self.refresh_view()  # a replica only turns towards the local camera: the server runs the monster
            return
        mode = cast(DoomHangarMode, runtime)  # past this point only the server's monster runs
        player = mode.closest_player(self)
        if player is None:
            return
        if mode.paused():
            return
        self.clock += delta_seconds
        if self.grudge > 0:
            self.grudge = max(0.0, self.grudge - delta_seconds)
        if self.dead and self.gibbed:
            self.image("POL5A0")  # gibs can still come back on Nightmare, below
            if (
                mode.skill == 5
                and self.clock > 12
                and int(self.clock / (32 * TIC)) != int((self.clock - delta_seconds) / (32 * TIC))
                and rng.randrange(256) < 4
            ):
                self.nightmare_respawn(mode)
            return
        if self.dead:
            # Normal death frames: H-L (imp I-M); the letters after them are the gib animation.
            total = 0
            for frame in DEATH_STATES[self.prefix].frames:
                total += frame.tics
            if self.prefix == "SKUL" and self.clock >= total * TIC:
                Actor.SetActorHiddenInGame(self, True)
                return
            self.image(self.prefix + state_frame(DEATH_STATES[self.prefix].frames, self.clock) + "0")
            # Nightmare: every 32 tics a corpse has a 4 in 256 chance to come back.
            if (
                mode.skill == 5
                and self.clock > 12
                and int(self.clock / (32 * TIC)) != int((self.clock - delta_seconds) / (32 * TIC))
                and rng.randrange(256) < 4
            ):
                self.nightmare_respawn(mode)
            return
        if mode.testing or mode.everyone_dead() or mode.won:
            self.image(self.prefix + "A1")
            return
        if self.charge_time > 0:
            self.charge_time = max(0.0, self.charge_time - delta_seconds)
            start = Actor.K2_GetActorLocation(self)
            end = start + self.charge_direction * (700 * SCALE * delta_seconds)
            ignore: list[Actor] = [self]
            hit, point = ray(start, end, ignore)
            if hit is not None:
                self.damage_target(mode, hit, rng.randint(1, 8) * 3)
                self.charge_time = 0.0
                self.anim.clear()
            else:
                Actor.K2_SetActorLocation(self, end, True, True)
            self.image(self.prefix + "CD"[int(self.clock / (4 * TIC)) % 2] + "1")
            return
        if self.anim:
            self.play_action(delta_seconds, mode, self.current_target() or player)
            return
        if not self.awake:
            self.image(self.prefix + state_frame(IDLE_STATES[self.prefix].frames, self.clock, True) + "1")
            self.look_clock -= delta_seconds
            if self.look_clock <= 0:
                self.look_clock += 10 * TIC  # a sleeper looks around every 10 tics
                if any(self.look(mode, marine) for marine in mode.marines()):
                    self.awake = True
                    self.chase_clock = 0.0
            return
        self.image(
            self.prefix + state_frame(WALK_STATES[self.prefix].frames, self.clock * self.tempo(mode), True) + "1"
        )
        self.path_timer -= delta_seconds
        self.chase_clock -= delta_seconds
        if self.chase_clock <= 0:
            self.chase_clock = chase_tics(self.type_id, mode.skill == 5) * TIC
            if self.think(mode, player):
                return
        tx, ty = xy(self.current_target() or player)
        goal = self.path[0] if self.path else KismetMathLibrary.MakeVector2D(tx, ty)
        x, y = xy(self)
        dx = goal.x - x
        dy = goal.y - y
        length = math.hypot(dx, dy)
        if length < 20 and self.path:
            self.path.pop(0)
        if length > 36:
            Pawn.AddMovementInput(self, KismetMathLibrary.MakeVector(dx / length, -dy / length, 0.0), 1.0, False)
