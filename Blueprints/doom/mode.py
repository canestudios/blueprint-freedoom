from doom import campaign, console, dataset, geometry, lighting, net, pylib, rng, specials
from doom.animation import WEAPON_EVENTS, WEAPON_REFIRE
from doom.common import DECOR, ITEMS, SCALE, TIC, clear_cache, ray, segments_cross, vec, weapon_frame, weapon_time, xy
from doom.data import HeapItem, HostOptions, IntPair, NoiseEdge, NoiseList, Portal, PortalList, RespawnEntry, RoutePath
from doom.level import LevelRuntime
from doom.monsters import DoomDemon, walk_speed
from doom.player import DoomController, DoomMarine
from doom.projectiles import DoomProjectile
from doom.rules import COUNT_ITEMS, ITEM_RESPAWN_SECONDS, MAX_DEATHMATCH_STARTS, MONSTER_INFO, MONSTERS, NO_RESPAWN_ITEMS, SPAWN_TRIES, WEAPONS, map_heading, music_name, skill_flag
from doom.state import SUIT, DoomGameState, DoomPlayerState
from doom.world import DoomBarrel, DoomSprite

ROUTE_BUDGET = 4  # Path searches the monsters may start per frame; the others retry on their next think.
ADVANCE_DELAY = 8.0  # seconds the co-op intermission lasts before everyone moves on


def weapon_aim_x(weapon: str, mode: LevelRuntime) -> float:
    """Horizontal centre of the idle weapon, in the HUD's original 320-pixel coordinates."""
    info = mode.data.sprites[weapon_frame(weapon, math.inf)]
    return -info.left + info.width / 2


class DoomHangarMode(LevelRuntime):
    """The simulation: runs on the server (or in the standalone game) and nowhere else."""

    fraglimit: int
    timelimit: float
    with_monsters: bool
    item_respawn_seconds: float
    respawn_queue: list[RespawnEntry]
    selected_episode: int
    selected_map: int
    selected_skill: int
    # The multiplayer screen's choices (episode and map are the setup screen's).
    host_match: str
    host_monsters: bool
    host_fraglimit: int
    host_timelimit: int
    join_address: str
    typing_address: bool
    advance_timer: float
    ending_timer: float
    enemies: list[DoomDemon]
    cleanup_tick: int
    sound_targets: dict[int, Actor]
    sound_graph: dict[int, NoiseList]
    portals: dict[int, PortalList]
    route_cache: dict[int, RoutePath]

    def post_init(self) -> None:
        # The engine may tick the mode (and other actors may query it) before begin_play has loaded
        # the map.
        self.loaded_map = False
        self.positioned = False
        self.menu = "main"
        self.networked = False
        self.advance_timer = 0.0
        self.ending_timer = 0.0
        self.cleanup_tick = -1

    def end_play(self, reason: EEndPlayReason) -> None:
        clear_cache()

    def begin_play(self) -> None:
        clear_cache()
        net.invalidate()
        self.networked = net.networked()
        self.init_common()
        self.init_counters()
        console.initialize(self)
        self.maps = dataset.manifest().maps
        options = net.host_options(net.game_options()) if self.networked else HostOptions("coop", 0, 0.0, True, "E1M1")
        start = options.map
        if start not in self.maps:
            KismetSystemLibrary.PrintString(InString=f"Doom: unknown map {start}: E1M1", bPrintToScreen=False)
            start = "E1M1"
        self.match_name = options.match
        self.fraglimit = options.fraglimit
        self.timelimit = options.timelimit
        self.with_monsters = options.monsters
        self.item_respawn_seconds = ITEM_RESPAWN_SECONDS
        self.respawn_queue.clear()
        self.marker = start
        self.skill = 3
        self.selected_episode = 1
        self.selected_map = 1
        self.selected_skill = 3
        self.host_match = "coop"
        self.host_monsters = True
        self.host_fraglimit = 0
        self.host_timelimit = 0
        self.join_address = "127.0.0.1"
        self.typing_address = False
        self.menu = "" if self.networked else "main"
        self.menu_row = 0
        self.started = self.networked
        self.finished_episode = False
        self.secret_exit = False
        self.load_data(start)
        for key in self.data.sprites:
            self.texture(key, True)
        self.testing = False
        self.positioned = False
        self.build()
        self.restart()
        if not self.networked:
            self.music.play("D_INTRO.mid")  # the title screen's score; a co-op game starts in the level
        lighting.start(self)
        self.loaded_map = True

    # -- the players ---------------------------------------------------------------------------------------

    def players(self) -> list[DoomPlayerState]:
        return net.players()

    def closest_player(self, actor: Actor, alive_only: bool = True) -> DoomMarine:
        """The marine nearest to `actor` (a living one when any is)."""
        x, y = xy(actor)
        best: DoomMarine = None
        best_distance = math.inf
        marines = self.marines()
        for pass_alive in [True, False]:
            for marine in marines:
                ps = marine.doom_state()
                if pass_alive and alive_only and ps is not None and ps.dead:
                    continue
                mx, my = xy(marine)
                distance = math.hypot(mx - x, my - y)
                if distance < best_distance:
                    best = marine
                    best_distance = distance
            if best is not None or not alive_only:
                break
        return best

    def start_thing(self, ps: DoomPlayerState) -> tuple[float, float, float]:
        """Where player `ps` starts: its Doom player start (1-4); a fifth player shares the first."""
        wanted = ps.start_index + 1
        x = 0.0
        y = 0.0
        angle = 0.0
        found = False
        for thing in self.data.things:
            if thing.kind == wanted or (thing.kind == 1 and not found):
                x = thing.x
                y = thing.y
                angle = thing.angle
                found = True
                if thing.kind == wanted:
                    break
        return x, y, angle

    def deathmatch_starts(self) -> list[Vector]:
        """The map's deathmatch starts (thing 11, the first ten); a map without any uses its player starts.
        Python's (x, y, angle) tuples are vectors here."""
        starts: list[Vector] = []
        for thing in self.data.things:
            if thing.kind == 11 and len(starts) < MAX_DEATHMATCH_STARTS:
                starts.append(KismetMathLibrary.MakeVector(thing.x, thing.y, thing.angle))
        if not starts:
            for thing in self.data.things:
                if thing.kind in (1, 2, 3, 4):
                    starts.append(KismetMathLibrary.MakeVector(thing.x, thing.y, thing.angle))
        return starts

    def occupants(self, x: float, y: float, ignore: Actor) -> list[Actor]:
        """The living marines and monsters whose bodies overlap a marine standing at (x, y)."""
        found: list[Actor] = []
        for marine in self.marines():
            ps = marine.doom_state()
            if marine == ignore or ps is None or ps.dead or not ps.placed:
                continue
            mx, my = xy(marine)
            if abs(mx - x) < 32 and abs(my - y) < 32:
                found.append(marine)
        for enemy in self.enemies:
            if not valid(enemy) or enemy.dead:
                continue
            info, known = MONSTER_INFO.find(enemy.type_id)
            ex, ey = xy(enemy)
            reach = 16 + (info.radius if known and info.radius else 20)
            if abs(ex - x) < reach and abs(ey - y) < reach:
                found.append(enemy)
        return found

    def spawn_spot(self, ps: DoomPlayerState) -> tuple[float, float, float]:
        """Where `ps` (re)starts: its player start in co-op; in a deathmatch a random free deathmatch start.

        It tries SPAWN_TRIES random starts for an unoccupied one. When there is none
        the marine arrives on a random start anyway and telefrags whoever stands there.
        """
        if not self.match().random_spawns:
            x, y, angle = self.start_thing(ps)
            return x, y, angle
        starts = self.deathmatch_starts()
        marine = cast(DoomMarine, PlayerState.GetPawn(ps))
        for attempt in range(SPAWN_TRIES):
            spot = starts[rng.randrange(len(starts))]  # Python's random.choice
            if not self.occupants(spot.x, spot.y, marine):
                return spot.x, spot.y, spot.z
        spot = starts[rng.randrange(len(starts))]
        for victim in self.occupants(spot.x, spot.y, marine):
            rival = cast(DoomMarine, victim)
            if rival is not None:
                self.hurt(10000, rival, marine)
            else:
                cast(DoomDemon, victim).hurt(10000, marine)
        return spot.x, spot.y, spot.z

    def warp(self, marine: DoomMarine, x: float, y: float, angle: float) -> None:
        """Put a marine at map position (x, y) facing `angle` (map degrees), and tell its owner's screen."""
        location = vec(x, y, self.floor(x, y) + 29)
        Actor.K2_SetActorLocation(marine, location, False, True)
        movement = as_(CharacterMovementComponent, marine.CharacterMovement)
        MovementComponent.StopMovementImmediately(movement)
        CharacterMovementComponent.SetMovementMode(movement, EMovementMode.MOVE_Walking)
        controller = cast(DoomController, Pawn.GetController(marine))
        if controller is not None:
            controller.yaw = -angle
            Controller.SetControlRotation(controller, KismetMathLibrary.MakeRotator(0.0, 0.0, -angle))
            controller.owner_warp(x * SCALE, -y * SCALE, (self.floor(x, y) + 29) * SCALE, -angle)

    def place(self, ps: DoomPlayerState) -> bool:
        """Put the player's marine at its start; False while the marine or its controller is missing."""
        marine = cast(DoomMarine, PlayerState.GetPawn(ps))
        if marine is None or cast(DoomController, Pawn.GetController(marine)) is None:
            return False
        if not ps.placed:
            taken: set[int] = set()
            for other in self.players():
                if other != ps and other.placed:
                    taken.add(other.start_index)
            for i in range(net.MAX_PLAYERS):
                if i not in taken:
                    ps.start_index = i
                    break
            net.invalidate()
        x, y, angle = self.spawn_spot(ps)
        self.warp(marine, x, y, angle)
        ps.placed = True
        ps.has_last_xy = False
        return True

    def position(self) -> None:
        """(Re)start every player at its start."""
        for ps in self.players():
            ps.placed = False
        self.place_players()

    def place_players(self) -> None:
        """Place the players that have a marine and are not placed yet (joiners included)."""
        players = self.players()
        everyone = len(players) > 0
        for ps in players:
            if not ps.placed:
                self.place(ps)
            if not ps.placed:
                everyone = False
        self.positioned = everyone

    def respawn(self, ps: DoomPlayerState) -> None:
        """Rebirth: back at a start with the pistol, 50 bullets and no keys."""
        marine = cast(DoomMarine, PlayerState.GetPawn(ps))
        ps.reset(self.skill)
        if marine is not None:
            x, y, angle = self.spawn_spot(ps)
            self.effect("teleport", Actor.K2_GetActorLocation(marine))
            self.warp(marine, x, y, angle)
            self.effect("teleport", vec(x, y, self.floor(x, y)))
            self.sound("DSTELEPT", at=Actor.K2_GetActorLocation(marine))
        ps.placed = True
        ps.notify("YOU ARE BACK", 2.0)

    # -- the level -------------------------------------------------------------------------------------------

    def spawn_things(self) -> None:
        self.enemies.clear()
        self.sound_targets.clear()
        self.total_items = 0
        for thing_id, thing in enumerate(self.data.things):
            multiplayer_only = bool(thing.flags & 16)
            if not thing.flags & skill_flag(self.skill) or (multiplayer_only and not self.networked):
                continue
            kind = thing.kind
            if kind in (1, 2, 3, 4, 11):
                continue
            x = float(thing.x)
            y = float(thing.y)
            floor = self.floor(x, y)
            if kind in MONSTERS:
                if not self.with_monsters:
                    continue  # -nomonsters
                enemy = spawn(DoomDemon, vec(x, y, floor + 29), KismetMathLibrary.MakeRotator(0.0, 0.0, -thing.angle))
                monster = MONSTERS[kind]
                enemy.prefix = monster.prefix
                enemy.health = monster.health
                enemy.attack_sound = monster.attack_sound
                enemy.facing = thing.angle
                enemy.type_id = kind
                enemy.thing_id = thing_id
                enemy.spawn_x = x
                enemy.spawn_y = y
                enemy.spawn_z = floor + 29
                enemy.spawn_health = enemy.health
                movement = as_(CharacterMovementComponent, enemy.CharacterMovement)
                if kind in (3005, 3006):
                    CharacterMovementComponent.SetMovementMode(movement, EMovementMode.MOVE_Flying)
                enemy.flags = thing.flags
                enemy.ambush = bool(thing.flags & 8)
                enemy.reactiontime = MONSTER_INFO[kind].reactiontime
                movement.MaxWalkSpeed = walk_speed(kind, self.skill == 5)
                movement.MaxFlySpeed = walk_speed(kind, self.skill == 5)
                enemy.image(enemy.prefix + "A1")
                self.enemies.append(enemy)
                self.objects.append(enemy)
            elif kind == 2035:
                barrel = spawn(DoomBarrel, vec(x, y, floor + 21))
                barrel.thing_id = thing_id
                barrel.image("BAR1A0")
                self.objects.append(barrel)
            else:
                key = ITEMS.get(kind, DECOR.get(kind, ""))
                if key == "" or key not in self.data.sprites:
                    continue
                item = spawn(DoomSprite, vec(x, y, floor))
                item.kind = kind
                item.thing_id = thing_id
                item.image(key)
                self.objects.append(item)
                if kind in COUNT_ITEMS:
                    self.total_items += 1
        self.total = len(self.enemies)

    def restart(self) -> None:
        for obj in self.objects:
            if valid(obj):
                Actor.K2_DestroyActor(obj)
        self.objects.clear()
        self.respawn_queue.clear()
        for ps in self.players():
            ps.reset(self.skill)
            ps.reset_stats()
        self.switches.clear()
        self.switch_timers.clear()
        self.animation_frame = -1
        for buttons in self.button_materials.values():
            for button in buttons.items:
                MaterialInstanceDynamic.SetTextureParameterValue(button.material, "DoomTexture", self.texture(button.texture))
        self.secret_exit = False
        self.elapsed = 0.0
        self.level_clock = 0.0
        self.notice = map_heading(self.marker).upper()
        self.notice_timer = 4.0
        self.show_map = False
        self.won = False
        self.advance_timer = 0.0
        self.kills = 0
        self.item_count = 0
        self.secrets.clear()
        origin = KismetMathLibrary.MakeVector(0.0, 0.0, 0.0)
        for door in self.doors.values():
            door.height = 0.0
            door.timer = 0.0
            door.opened = False
            door.closed = 0.0
            door.reopen = False
            if door.actor:
                Actor.K2_SetActorLocation(door.actor, origin, False, True)
        for mover in self.movers.values():
            mover.offset = 0.0
            mover.goal = 0.0
            mover.wait = 0.0
            mover.active = False
            if mover.actor:
                Actor.K2_SetActorLocation(mover.actor, origin, False, True)
        for ceiling in self.ceilings.values():
            ceiling.offset = 0.0
            ceiling.goal = 0.0
            ceiling.active = False
            if ceiling.actor:
                Actor.K2_SetActorLocation(ceiling.actor, origin, False, True)
        geometry.refresh(self, False, [])
        self.triggered.clear()
        self.spawn_things()
        self.positioned = False
        self.position()
        self.music.play(music_name(self.marker))

    # -- what the players do ---------------------------------------------------------------------------------

    def pickup(self, kind: int, dropped: bool, who: DoomMarine) -> bool:
        ps = who.doom_state()
        return ps is not None and ps.pickup(kind, dropped)

    def hurt(self, damage: int, who: DoomMarine, source: Actor = None, environment: bool = False) -> None:
        """Hurt a marine. `source` is who did it (a marine's frag); `environment` is the level (-1 frag)."""
        ps = who.doom_state()
        if ps is not None:
            ps.hurt(damage, source, environment)

    def score_frag(self, victim: DoomPlayerState, source: Actor, environment: bool) -> None:
        """A marine died: its killer gets +1, and a suicide (itself or the level) -1.

        Vanilla counts frags in every network game (co-op included, where the intermission shows them);
        only the deathmatch shows them in the status bar and ends the level on them.
        """
        if not self.networked:
            return
        killer: DoomPlayerState = None
        marine = cast(DoomMarine, source)
        if marine is not None:
            killer = marine.doom_state()
        elif environment:
            killer = victim
        else:
            return  # a monster's kill is nobody's frag
        if valid(killer):
            killer.add_frag(victim.start_index)
            if self.match().count_frags:
                killer.notify(f"FRAGS {killer.frags}", 1.5)

    def item_taken(self, item: DoomSprite) -> None:
        """Altdeath: a taken item returns after 30 seconds in a fog (not the spheres or a drop)."""
        if self.match().item_respawn and not item.dropped and item.kind not in NO_RESPAWN_ITEMS:
            self.respawn_queue.append(RespawnEntry(self.elapsed + self.item_respawn_seconds, item))

    def respawn_items(self) -> None:
        """Put back the items whose time came (altdeath)."""
        if not self.respawn_queue:
            return
        waiting: list[RespawnEntry] = []
        for entry in self.respawn_queue:
            item = entry.item
            if not valid(item):
                continue
            if entry.due > self.elapsed:
                waiting.append(entry)
                continue
            where = Actor.K2_GetActorLocation(item)
            self.effect("item_fog", where)
            self.sound("DSITMBK", at=where)
            item.taken = False
            Actor.SetActorHiddenInGame(item, False)
            item.arm()
        self.respawn_queue = waiting

    def fire(self, ps: DoomPlayerState) -> None:
        if ps is None:
            return
        refire = False
        if ps.weapon in WEAPON_REFIRE:
            refire = ps.weapon_action == ps.weapon and ps.weapon_clock >= WEAPON_REFIRE[ps.weapon] * TIC
        if (ps.cooldown > 0 and not refire) or ps.dead or self.won or self.paused():
            return
        player = cast(DoomMarine, PlayerState.GetPawn(ps))
        if player is None:
            return
        weapon = WEAPONS[ps.weapon]
        if weapon.ammo and ps.ammo(weapon.ammo) < weapon.cost:
            chosen = "fist"
            for w in ["plasma", "chaingun", "shotgun", "pistol", "chainsaw", "fist"]:
                if w in ps.weapons and (not WEAPONS[w].ammo or ps.ammo(WEAPONS[w].ammo) >= WEAPONS[w].cost):
                    chosen = w
                    break
            ps.weapon = chosen
            ps.cooldown = 0.3
            return
        ps.cooldown = weapon_time(ps.weapon)
        ps.weapon_action = ps.weapon
        ps.weapon_clock = 0.0
        ps.weapon_event = 0
        ps.flash_variant = rng.randrange(2)
        ps.fired_weapon = ps.weapon
        ps.fire_serial += 1
        self.noise_alert(player)  # every weapon makes noise, fist and chainsaw included
        if ps.weapon == "bfg":
            self.sound(weapon.sound, at=Actor.K2_GetActorLocation(player))
        self.weapon_events(ps)

    def weapon_events(self, ps: DoomPlayerState) -> None:
        if ps is None or not ps.weapon_action or ps.dead or self.won:
            return
        if ps.weapon_action != ps.weapon:
            ps.weapon_action = ""
            return
        events = WEAPON_EVENTS[ps.weapon_action].items
        while ps.weapon_event < len(events) and ps.weapon_clock >= events[ps.weapon_event] * TIC:
            ps.weapon_event += 1
            self.weapon_shot(ps)

    def weapon_shot(self, ps: DoomPlayerState) -> None:
        if ps is None:
            return
        player = cast(DoomMarine, PlayerState.GetPawn(ps))
        if player is None:
            return
        weapon = WEAPONS[ps.weapon_action]
        if weapon.ammo:
            if ps.ammo(weapon.ammo) < weapon.cost:
                return
            ps.set_ammo(weapon.ammo, ps.ammo(weapon.ammo) - weapon.cost)
        start = SceneComponent.K2_GetComponentLocation(player.camera)
        if ps.weapon_action != "bfg":
            self.sound(weapon.sound, at=start)
        if ps.has_aim and not Pawn.IsLocallyControlled(player):
            # A remote player aims on its own screen and sends the direction.
            direction = ps.aim
        else:
            direction = self.aim_direction(player, ps.weapon_action)
        if lighting.active():
            lighting.muzzle(self, ps.weapon_action, start, direction)
        if weapon.projectile:
            bolt = spawn(DoomProjectile, start + direction * 32.0)
            bolt.configure(direction, player, weapon.projectile, weapon.speed, weapon.damage, weapon.radius, ps.weapon)
            self.objects.append(bolt)
        else:
            yaw = math.atan2(direction.y, direction.x)
            horizontal = math.hypot(direction.x, direction.y)
            ignore: list[Actor] = [player]
            for pellet in range(weapon.pellets):
                spread = (pellet - 3) * 0.01 if ps.weapon == "shotgun" else 0.0
                end = KismetMathLibrary.MakeVector(
                    start.x + math.cos(yaw + spread) * horizontal * weapon.length,
                    start.y + math.sin(yaw + spread) * horizontal * weapon.length,
                    start.z + direction.z * weapon.length,
                )
                hit, point = ray(start, end, ignore)
                rival = cast(DoomMarine, hit)
                demon = cast(DoomDemon, hit)
                barrel = cast(DoomBarrel, hit)
                rival_alive = False
                if rival is not None and self.networked:
                    rival_state = rival.doom_state()
                    rival_alive = rival_state is not None and not rival_state.dead
                if rival_alive or demon is not None or barrel is not None:
                    if rival_alive or demon is not None:
                        self.effect("blood", point)
                    damage = rng.randint(1, 3) * 5
                    if ps.weapon in ("fist", "chainsaw"):
                        damage = rng.randint(1, 10) * 2 * (10 if ps.berserk and ps.weapon == "fist" else 1)
                    if rival is not None:
                        self.hurt(damage, rival, player)
                    elif demon is not None:
                        demon.hurt(damage, player)
                    else:
                        barrel.hurt(damage, player)
                elif hit is not None:
                    self.effect("puff", point)
                    self.shoot_switch(point, player)

    def move_floors(self, delta_seconds: float) -> None:
        specials.tick(self, delta_seconds)
        geometry.refresh_changed(self)

    def trigger(self, index: int, who: DoomMarine = None) -> None:
        specials.activate(self, index, "walk", who)

    def cross_lines(self, start: Vector2D, end: Vector2D, who: DoomMarine = None) -> None:
        if start == end:
            return
        for index, line in enumerate(self.data.lines):
            if line.special not in specials.WALK:
                continue
            a = self.data.vertices[line.a]
            b = self.data.vertices[line.b]
            if segments_cross(start, end, a, b):
                if line.special in (39, 97, 125, 126):
                    # Enter from the front side; walking out must not teleport back.
                    dx = b.x - a.x
                    dy = b.y - a.y
                    if dx * (start.y - a.y) - dy * (start.x - a.x) > 0:
                        continue
                    if specials.activate(self, index, "walk", who):
                        return  # The remaining segment belongs to the old position.
                else:
                    self.trigger(index, who)

    def blast(self, source: Actor, radius: float, instigator: Actor = None) -> None:
        """Doom radius damage: bounding-box distance, actor radius, and map-only occlusion."""
        x, y = xy(source)
        targets: list[Actor] = []
        for obj in self.objects:
            if isinstance(obj, DoomDemon) or isinstance(obj, DoomBarrel):
                targets.append(obj)
        for marine in self.marines():
            targets.append(marine)
        for target in targets:
            if target == source or not valid(target):
                continue
            demon = cast(DoomDemon, target)
            barrel = cast(DoomBarrel, target)
            if demon is not None and demon.prefix in ("CYBR", "SPID"):
                continue
            tx, ty = xy(target)
            target_radius = 10.0
            if barrel is None:
                target_radius = CapsuleComponent.GetScaledCapsuleRadius(cast(Character, target).CapsuleComponent) / SCALE
            distance = max(abs(tx - x), abs(ty - y)) - target_radius
            damage = int(radius - max(0.0, distance))
            if damage <= 0:
                continue
            # Doom's sight test uses the map: another monster or barrel cannot shield a target.
            ignore: list[Actor] = [source]
            for other in targets:
                if other != target:
                    ignore.append(other)
            hit, point = ray(Actor.K2_GetActorLocation(source), Actor.K2_GetActorLocation(target), ignore)
            if hit is not None and hit != target:
                continue
            if barrel is not None:
                barrel.hurt(damage, instigator)
            elif demon is not None:
                demon.hurt(damage, instigator)
            else:
                self.hurt(damage, cast(DoomMarine, target), instigator)

    def open_door(self, index: int) -> None:
        door = self.doors.get(index)
        if door:
            door.opened = True
            door.timer = 5.0
            self.sound("DSDOROPN")

    def use(self, ps: DoomPlayerState, yaw: float = math.inf) -> None:
        """`yaw` is where a client looks (its own control rotation); math.inf stands for Python's None: the
        controller's, here."""
        if ps is None:
            return
        player = cast(DoomMarine, PlayerState.GetPawn(ps))
        if player is None or ps.dead or self.won:
            return
        if yaw == math.inf:
            controller = Pawn.GetController(player)
            yaw = Controller.GetControlRotation(controller).yaw
        px, py = xy(player)
        yaw = -math.radians(yaw)
        best = -1
        best_dist = math.inf
        for i, line in enumerate(self.data.lines):
            if not line.special or line.special in specials.WALK or line.special in specials.SHOOT or line.special in (48, 65535):
                continue
            a = self.data.vertices[line.a]
            b = self.data.vertices[line.b]
            dx = b.x - a.x
            dy = b.y - a.y
            t = max(0.0, min(1.0, ((px - a.x) * dx + (py - a.y) * dy) / max(1.0, dx * dx + dy * dy)))
            x = a.x + t * dx
            y = a.y + t * dy
            dist = math.hypot(x - px, y - py)
            if dist < 70 and (x - px) * math.cos(yaw) + (y - py) * math.sin(yaw) > -4 and dist < best_dist:
                best = i
                best_dist = dist
        if best < 0 or not specials.activate(self, best, "use", player):
            self.sound("DSNOWAY", who=ps)
        else:
            self.sound("DSSWTCHN", at=Actor.K2_GetActorLocation(player))

    def noise_graph(self) -> None:
        """Sector -> (neighbour sector, line, blocks sound) for every two-sided line (built on first use)."""
        if self.sound_graph_ready:
            return
        self.sound_graph.clear()
        for index, line in enumerate(self.data.lines):
            if line.left == 65535 or not line.flags & 4:
                continue
            a = self.data.sides[line.right].sector
            b = self.data.sides[line.left].sector
            blocks = bool(line.flags & 64)
            self.sound_graph[a].items.append(NoiseEdge(b, index, blocks))
            self.sound_graph[b].items.append(NoiseEdge(a, index, blocks))
        self.sound_graph_ready = True

    def noise_alert(self, source: Actor) -> None:
        """Wake the monsters that hear `source`: its sound spreads from sector to sector through open
        two-sided lines, and only one sound-blocking line may lie on the way."""
        self.noise_graph()
        x, y = xy(source)
        seen: dict[int, int] = {}  # sector -> sound-blocking lines crossed to reach it
        start = self.sector_at(x, y)
        seen[start] = 0
        stack: list[IntPair] = [IntPair(start, 0)]
        while stack:
            top = stack.pop()
            sector = top.a
            blocks = top.b
            self.sound_targets[sector] = source
            for edge in self.sound_graph[sector].items:
                line = self.data.lines[edge.line]
                front = self.data.sides[line.right].sector
                back = self.data.sides[line.left].sector
                opening = min(geometry.ceiling(self, front), geometry.ceiling(self, back)) - max(
                    self.sector_floor(front), self.sector_floor(back)
                )
                if opening <= 0:
                    continue
                if edge.blocks and blocks:
                    continue
                reached = blocks + (1 if edge.blocks else 0)
                if edge.other in seen and seen[edge.other] <= reached:
                    continue
                seen[edge.other] = reached
                stack.append(IntPair(edge.other, reached))

    def shoot_switch(self, point: Vector, who: DoomMarine = None) -> None:
        px = point.x / SCALE
        py = -point.y / SCALE
        for i, line in enumerate(self.data.lines):
            if line.special not in specials.SHOOT:
                continue
            a = self.data.vertices[line.a]
            b = self.data.vertices[line.b]
            dx = b.x - a.x
            dy = b.y - a.y
            t = max(0.0, min(1.0, ((px - a.x) * dx + (py - a.y) * dy) / max(1.0, dx * dx + dy * dy)))
            if math.hypot(a.x + t * dx - px, a.y + t * dy - py) < 4:
                specials.activate(self, i, "shoot", who)

    def build_portals(self) -> None:
        """Sector graph for the monsters' path search, built once per level from the two-sided linedefs."""
        # A monster fits through a line only if it is wider than its diameter; portal = line midpoint.
        narrowest = 16
        first = True
        for kind in MONSTER_INFO:
            radius = MONSTER_INFO[kind].radius
            if radius and (first or radius < narrowest):
                narrowest = radius
                first = False
        narrowest = 2 * narrowest
        self.portals.clear()
        for line in self.data.lines:
            if line.left == 65535 or line.right == 65535:
                continue
            front = self.data.sides[line.right].sector
            back = self.data.sides[line.left].sector
            a = self.data.vertices[line.a]
            b = self.data.vertices[line.b]
            if front == back or math.hypot(b.x - a.x, b.y - a.y) < narrowest:
                continue
            self.portals[front].items.append(Portal(back, (a.x + b.x) / 2, (a.y + b.y) / 2))
            self.portals[back].items.append(Portal(front, (a.x + b.x) / 2, (a.y + b.y) / 2))
        self.route_version = -1
        self.route_cache.clear()

    def portal_open(self, a: int, b: int) -> bool:
        """Can a monster walk between two adjacent sectors right now (live floors and ceilings)?"""
        floor_a = self.sector_floor(a)
        floor_b = self.sector_floor(b)
        if abs(floor_a - floor_b) > 24:
            return False
        return min(geometry.ceiling(self, a), geometry.ceiling(self, b)) - max(floor_a, floor_b) >= 56

    def route(self, start: Vector2D, end: Vector2D) -> list[Vector2D]:
        """Portal points from start to end over the sector graph, then the goal; [] when unreachable."""
        # The graph search is only used by the enemy AI; level geometry stays exact.
        if self.route_version != self.geo_version:
            self.route_version = self.geo_version
            self.route_cache.clear()
        origin = self.sector_at(start.x, start.y)
        goal = self.sector_at(end.x, end.y)
        path: list[Vector2D] = []
        if origin == goal:
            path.append(end)
            return path
        key = origin * 65536 + goal
        if key not in self.route_cache:
            found, points = self.search_portals(origin, goal, start, end)
            self.route_cache[key] = RoutePath(found, points)
        cached = self.route_cache[key]
        if not cached.found:
            return path
        path = cached.points
        path.append(end)
        return path

    def search_portals(self, origin: int, goal: int, start: Vector2D, end: Vector2D) -> tuple[bool, list[Vector2D]]:
        points: dict[int, Vector2D] = {}
        costs: dict[int, float] = {}
        parents: dict[int, int] = {}
        queue: list[HeapItem] = []
        closed: set[int] = set()
        path: list[Vector2D] = []
        points[origin] = start
        costs[origin] = 0.0
        pylib.heappush(queue, 0.0, origin)
        while queue:
            sector = pylib.heappop(queue).value
            if sector in closed:
                continue
            closed.add(sector)
            if sector == goal:
                while sector != origin:
                    path.append(points[sector])
                    sector = parents[sector]
                KismetArrayLibrary.Array_Reverse(path)
                return True, path
            here = points[sector]
            for portal in self.portals[sector].items:
                if portal.other in closed or not self.portal_open(sector, portal.other):
                    continue
                cost = costs[sector] + math.hypot(portal.x - here.x, portal.y - here.y)
                if cost < costs.get(portal.other, math.inf):
                    costs[portal.other] = cost
                    parents[portal.other] = sector
                    points[portal.other] = KismetMathLibrary.MakeVector2D(portal.x, portal.y)
                    pylib.heappush(queue, cost + math.hypot(end.x - portal.x, end.y - portal.y), portal.other)
        return False, path

    # -- the frame ---------------------------------------------------------------------------------------

    def tick(self, delta_seconds: float) -> None:
        if not self.loaded_map:
            return
        net.invalidate()
        self.route_budget = ROUTE_BUDGET
        self.place_players()
        self.notice_timer = max(0.0, self.notice_timer - delta_seconds)
        if self.paused():
            return
        players = self.players()
        for ps in players:
            ps.sync()
            ps.advance(delta_seconds)
        self.update_view(delta_seconds)
        for ps in players:
            if ps.fire_held and (ps.weapon_action == "plasma" or not ps.is_local()):
                # With the trigger held the rifle fires again at its refire tic, before its cool-down frame
                # (and no frame waits for the next input).
                self.fire(ps)
            self.weapon_events(ps)
        playing = False
        if self.networked:
            for ps in players:
                if not ps.dead:
                    playing = True
        else:
            primary = self.primary()
            playing = primary is None or not primary.dead
        if playing and not self.won:
            self.elapsed += delta_seconds
        # leveltime: runs always (the time limit ends a level of dead marines too) and times the crushers.
        self.level_clock += delta_seconds
        self.crush_now = specials.hurt_tic(self, delta_seconds)
        if int(self.elapsed) != self.cleanup_tick:
            self.cleanup_tick = int(self.elapsed)
            kept: list[Actor] = []
            for obj in self.objects:
                if valid(obj):
                    kept.append(obj)
            self.objects = kept
        campaign.tick_materials(self, delta_seconds)
        if lighting.active():
            lighting.tick(self, delta_seconds)
        for index, door in self.doors.items():
            target = door.target if door.opened else door.closed
            old = door.height
            delta = door.speed * delta_seconds
            door.height = min(target, old + delta) if target > old else max(target, old - delta)
            if door.height < old and specials.squeeze(
                self, index, self.data.sectors[index].ceiling + door.height, False
            ):
                door.height = old  # a thing in the way holds a closing door back...
                if not door.stays:
                    door.opened = True  # ...and reopens it
                    door.timer = 4.0
                    door.reopen = False
                    self.sound("DSDOROPN")
            if old != door.height:
                self.geo_dirty.add(index)
            if door.actor and old != door.height:
                Actor.K2_SetActorLocation(door.actor, KismetMathLibrary.MakeVector(0.0, 0.0, door.height * SCALE), False, True)
            if door.height == target and door.opened:
                door.timer -= delta_seconds
                if door.timer <= 0:
                    door.opened = False
            elif door.height == target and door.reopen:
                door.timer -= delta_seconds
                if door.timer <= 0:
                    door.opened = True
                    door.timer = math.inf
                    door.reopen = False
        self.move_floors(delta_seconds)
        for ps in players:
            player = cast(DoomMarine, PlayerState.GetPawn(ps))
            if player is None or ps.dead or self.won:
                continue
            x, y = xy(player)
            if ps.has_last_xy:
                self.cross_lines(ps.last_xy, KismetMathLibrary.MakeVector2D(x, y), player)
                x, y = xy(player)  # A crossed teleporter may have relocated the pawn.
            ps.last_xy = KismetMathLibrary.MakeVector2D(x, y)
            ps.has_last_xy = True
            sector = self.sector_at(x, y)
            special = self.data.sectors[sector].special
            if special == 9 and sector not in self.secrets:
                self.secrets.add(sector)  # the first marine in finds it: that marine gets the credit
                ps.secret_found += 1
            if special in (4, 5, 7, 11, 16) and int(self.elapsed / 0.9) != int((self.elapsed - delta_seconds) / 0.9):
                if ps.power(SUIT) <= 0 or special == 11:
                    self.hurt(20 if special in (4, 11, 16) else 10 if special == 5 else 5, player, None, True)
                if special == 11 and ps.health <= 10:
                    campaign.finish_level(self)
        if self.networked:
            self.respawn_items()
            self.network_rules(players, delta_seconds)
        self.publish()

    def publish(self) -> None:
        """Mirror what clients need into the replicated game state (only what changed is sent).

        Python remembers what it sent in a dict (`published`), one entry per field: here the game state's own
        fields hold the same values, since nothing else writes them."""
        gs = self.game_state()
        if gs is None or not Actor.HasAuthority(gs):
            return
        if gs.marker != self.marker:
            gs.marker = self.marker
        if gs.level_serial != self.level_serial:
            gs.level_serial = self.level_serial
        if gs.skill != self.skill:
            gs.skill = self.skill
        if gs.kills != self.kills:
            gs.kills = self.kills
        if gs.item_count != self.item_count:
            gs.item_count = self.item_count
        if gs.total != self.total:
            gs.total = self.total
        if gs.total_items != self.total_items:
            gs.total_items = self.total_items
        if gs.secret_count != len(self.secrets):
            gs.secret_count = len(self.secrets)
        if gs.won != self.won:
            gs.won = self.won
        if gs.finished_episode != self.finished_episode:
            gs.finished_episode = self.finished_episode
        if gs.match_name != self.match_name:
            gs.match_name = self.match_name
        if gs.secret_exit != self.secret_exit:
            gs.secret_exit = self.secret_exit
        switch_state = list(self.switches)
        KismetArrayLibrary.SortIntArray(switch_state)
        if not pylib.same_ints(gs.switch_state, switch_state):
            gs.switch_state = switch_state
        mover_state = geometry.mover_values(self)
        if not pylib.same_floats(gs.mover_state, mover_state):
            gs.mover_state = mover_state
        if abs(self.elapsed - gs.server_elapsed) >= 0.25 or (
            self.won and self.elapsed != gs.server_elapsed
        ):  # the intermission shows the exact time
            gs.server_elapsed = self.elapsed

    def network_rules(self, players: list[DoomPlayerState], delta_seconds: float) -> None:
        """Network rules: the dead are reborn; an exit, or a deathmatch limit, moves everyone on."""
        if self.match().count_frags and not self.won:
            top = 0  # Python's max(..., default=0)
            for i, ps in enumerate(players):
                top = ps.frags if i == 0 else max(top, ps.frags)
            if (self.fraglimit and top >= self.fraglimit) or (
                self.timelimit and self.level_clock >= self.timelimit * 60
            ):
                campaign.finish_level(self)
        for ps in players:
            if ps.dead and not self.won:
                ps.respawn_timer -= delta_seconds
                if ps.respawn_timer <= 0:
                    self.respawn(ps)
        if self.finished_episode:
            self.ending_timer -= delta_seconds
            if self.ending_timer <= 0:
                campaign.next_episode(self)
        elif self.won:
            if not self.advance_timer:  # Python's `self.advance_timer or ADVANCE_DELAY`
                self.advance_timer = ADVANCE_DELAY
            self.advance_timer -= delta_seconds
            if self.advance_timer <= 0:
                self.advance_timer = 0.0
                campaign.advance(self)
