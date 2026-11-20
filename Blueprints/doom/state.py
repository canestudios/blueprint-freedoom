"""Replicated Doom state: what each player carries (`DoomPlayerState`) and what the level shows.

The game mode only exists on the server. Both classes (`DoomGameState` is the level's) exist on every machine
and replicate, so clients can draw the HUD and build the level from them. The server (or the standalone
game) owns and mutates all of it.
"""

from doom import campaign, geometry, lighting, net, pylib
from doom.common import ITEMS, SCALE, clear_cache, mode_now, player_now, weapon_time
from doom.level import LevelRuntime
from doom.mode import DoomHangarMode
from doom.monsters import DoomDemon
from doom.player import DoomController, DoomMarine
from doom.projectiles import DoomProjectile
from doom.rules import AMMO_PICKUPS, COUNT_ITEMS, KEY_PICKUPS, WEAPON_PICKUPS, WEAPONS, music_name
from doom.world import DoomBarrel, DoomSprite

WEAPON_ORDER: list[str] = ["fist", "chainsaw", "pistol", "shotgun", "chaingun", "rocket", "plasma", "bfg"]
KEY_COLOURS: list[str] = ["blue", "yellow", "red"]
RESPAWN_DELAY = 3.0  # seconds a dead co-op player waits before coming back
# The powerups, by their index in `power_until`.
INVULNERABILITY = 0
INVISIBILITY = 1
SUIT = 2
LIGHT_VISOR = 3


def level_time() -> float:
    mode = mode_now()
    return mode.elapsed if mode is not None else 0.0


class DoomPlayerState(PlayerState):
    """One marine's inventory. The server owns it; every client gets a replica (the owner's HUD reads it)."""

    health: int = replicated(100)
    armor: int = replicated(0)
    armor_type: int = replicated(1)
    bullets: int = replicated(50)
    shells: int = replicated(0)
    rockets: int = replicated(0)
    cells: int = replicated(0)
    weapon: str = replicated("pistol")
    # The sets do not replicate (no engine container that does): `sync` encodes them for the clients.
    weapon_bits: int = rep_notify(0, "on_weapon_bits")
    key_kinds_rep: list[int] = rep_notify([0, 0, 0], "on_keys")
    backpack: bool = replicated(False)
    berserk: bool = replicated(False)
    all_map: bool = replicated(False)
    dead: bool = replicated(False)
    god_mode: bool = replicated(False)
    kills: int = replicated(0)  # this level's score, credited to the marine that earned it
    items: int = replicated(0)
    secret_found: int = replicated(0)
    frags: int = replicated(0)  # 0 in co-op; deathmatch: kills of others minus suicides
    # Deathmatch: how often this marine killed each marine (by start index); its own entry is suicides.
    frag_table: list[int] = replicated([0, 0, 0, 0])
    noclip: bool = rep_notify(False, "on_noclip")
    start_index: int = replicated(0)
    power_until: list[float] = replicated([0.0, 0.0, 0.0, 0.0])
    fire_serial: int = rep_notify(0, "on_fire")
    fired_weapon: str = replicated("pistol")
    flash_variant: int = replicated(0)
    pain_serial: int = rep_notify(0, "on_pain")
    pickup_serial: int = rep_notify(0, "on_pickup_flash")
    berserk_serial: int = rep_notify(0, "on_berserk_flash")
    aim: Vector  # a remote client's aim, sent with its input (Python's None: `has_aim` false)
    has_aim: bool
    weapons: set[str]
    keys: set[str]
    key_kinds: dict[str, int]
    cooldown: float
    weapon_clock: float
    weapon_action: str
    weapon_event: int
    fire_held: bool
    pain: float
    pickup_flash: float
    berserk_flash: float
    last_xy: Vector2D
    has_last_xy: bool
    respawn_timer: float
    placed: bool

    def post_init(self) -> None:
        self.health = 100
        self.armor_type = 1
        self.bullets = 50
        self.weapon = "pistol"
        self.fired_weapon = "pistol"
        self.weapons = {"fist", "pistol"}
        self.keys.clear()
        self.key_kinds.clear()
        self.frag_table = [0, 0, 0, 0]
        self.power_until = [0.0, 0.0, 0.0, 0.0]
        self.cooldown = 0.0
        self.weapon_clock = 0.0
        self.weapon_action = ""
        self.weapon_event = 0
        self.fire_held = False
        self.pain = 0.0
        self.pickup_flash = 0.0
        self.berserk_flash = 0.0
        self.has_last_xy = False
        self.respawn_timer = 0.0
        self.placed = False
        self.has_aim = False

    def begin_play(self) -> None:
        if Actor.HasAuthority(self):
            Actor.SetNetUpdateFrequency(self, net.NET_FREQUENCY)  # Unreal's default for player states is once a second

    def power(self, index: int) -> float:
        """A powerup's seconds left, kept as an expiry time on the level clock."""
        return max(0.0, self.power_until[index] - level_time())

    def set_power(self, index: int, seconds: float) -> None:
        self.power_until[index] = level_time() + seconds if seconds > 0 else 0.0

    def ammo(self, name: str) -> int:
        """The count of one kind of ammo (what the Python game reads with getattr)."""
        if name == "bullets":
            return self.bullets
        if name == "shells":
            return self.shells
        if name == "rockets":
            return self.rockets
        if name == "cells":
            return self.cells
        return 0

    def set_ammo(self, name: str, value: int) -> None:
        if name == "bullets":
            self.bullets = value
        elif name == "shells":
            self.shells = value
        elif name == "rockets":
            self.rockets = value
        elif name == "cells":
            self.cells = value

    # -- replication callbacks (clients) ---------------------------------------------------------------------

    def on_weapon_bits(self) -> None:
        self.weapons.clear()
        bit = 1  # Python's `1 << i`: the translator shifts by constants only
        for name in WEAPON_ORDER:
            if self.weapon_bits & bit:
                self.weapons.add(name)
            bit *= 2

    def on_keys(self) -> None:
        self.keys.clear()
        self.key_kinds.clear()
        for i, name in enumerate(KEY_COLOURS):
            kind = self.key_kinds_rep[i] if i < len(self.key_kinds_rep) else 0
            if kind:
                self.keys.add(name)
                self.key_kinds[name] = kind

    def on_fire(self) -> None:
        """The server fired this player's weapon: play the same animation here."""
        self.weapon_action = self.fired_weapon
        self.weapon_clock = 0.0
        self.weapon_event = 0
        self.cooldown = weapon_time(self.fired_weapon)

    def on_pain(self) -> None:
        self.pain = 0.25

    def on_noclip(self) -> None:
        marine = cast(DoomMarine, PlayerState.GetPawn(self))
        if marine is not None:
            marine.apply_noclip()

    def on_pickup_flash(self) -> None:
        self.pickup_flash = 0.3

    def on_berserk_flash(self) -> None:
        self.berserk_flash = 4.0

    # -- the owner's screen ----------------------------------------------------------------------------------

    def player_controller(self) -> DoomController:
        return cast(DoomController, Actor.GetOwner(self))

    def notify(self, text: str, seconds: float = 1.5) -> None:
        controller = self.player_controller()
        if controller is not None:
            controller.owner_notice(text, seconds)

    def hear(self, key: str, volume: float) -> None:
        controller = self.player_controller()
        if controller is not None:
            controller.owner_sound(key, volume)

    def is_local(self) -> bool:
        controller = self.player_controller()
        return controller is not None and Controller.IsLocalController(controller)

    def advance(self, delta_seconds: float) -> None:
        """Local timers of the screen and the weapon animation."""
        self.cooldown = max(0.0, self.cooldown - delta_seconds)
        self.weapon_clock += delta_seconds
        if self.pain > 0:
            self.pain = max(0.0, self.pain - delta_seconds)
        if self.pickup_flash > 0:
            self.pickup_flash = max(0.0, self.pickup_flash - delta_seconds)
        if self.berserk_flash > 0:
            self.berserk_flash = max(0.0, self.berserk_flash - delta_seconds)

    def tick(self, delta_seconds: float) -> None:
        """A client's replica keeps its own timers; the server's copy is advanced by the game mode."""
        if not Actor.HasAuthority(self):
            self.advance(delta_seconds)

    # -- the server's side -----------------------------------------------------------------------------------

    def sync(self) -> None:
        """Encode the sets into their replicated forms (the server calls this every frame)."""
        bits = 0
        bit = 1  # Python's `1 << i`: the translator shifts by constants only
        for name in WEAPON_ORDER:
            if name in self.weapons:
                bits += bit
            bit *= 2
        if bits != self.weapon_bits:
            self.weapon_bits = bits
        kinds: list[int] = []
        for name in KEY_COLOURS:
            kind = self.key_kinds.get(name, 0)
            kinds.append(kind if kind else (1 if name in self.keys else 0))
        if not pylib.same_ints(kinds, self.key_kinds_rep):
            self.key_kinds_rep = kinds

    def reset_stats(self) -> None:
        """A new level starts the score again (a rebirth in the middle of a level keeps it)."""
        self.kills = 0
        self.items = 0
        self.secret_found = 0
        self.frags = 0
        self.frag_table = [0, 0, 0, 0]

    def add_frag(self, victim_index: int) -> None:
        """This marine killed the marine with start index `victim_index` (itself: a suicide, -1 frag)."""
        self.frag_table[victim_index % len(self.frag_table)] += 1
        own = self.start_index % len(self.frag_table)
        total = 0
        for i, n in enumerate(self.frag_table):
            if i != own:
                total += n
        self.frags = total - self.frag_table[own]

    def reset(self, skill: int) -> None:
        """Doom's player start of a level: pistol, 50 bullets, 100 health."""
        self.health = 100
        self.armor = 0
        self.bullets = 50
        self.shells = 0
        self.god_mode = False
        self.weapon = "pistol"
        self.rockets = 0
        self.cells = 0
        self.armor_type = 1
        self.keys.clear()
        self.key_kinds.clear()
        self.backpack = False
        self.berserk = False
        self.all_map = False
        self.power_until = [0.0, 0.0, 0.0, 0.0]
        self.weapons = {"fist", "pistol"}
        self.cooldown = 0.0
        self.pain = 0.0
        self.pickup_flash = 0.0
        self.berserk_flash = 0.0
        self.weapon_action = ""
        self.weapon_clock = 0.0
        self.weapon_event = 0
        self.fire_held = False
        self.flash_variant = 0
        self.dead = False
        self.has_last_xy = False
        self.respawn_timer = 0.0
        self.sync()

    def flash(self, kind: str) -> None:
        """Tell the owner's screen: the counters replicate, the host's own screen reads the fields."""
        if kind == "pain":
            self.pain = 0.25
            self.pain_serial += 1
        elif kind == "pickup":
            self.pickup_flash = 0.3
            self.pickup_serial += 1
        elif kind == "berserk":
            self.berserk_flash = 4.0
            self.berserk_serial += 1

    def pickup(self, kind: int, dropped: bool = False) -> bool:
        mode = mode_now()
        netgame = net.networked()
        stay = netgame and mode.match().weapons_stay
        multiplier = 2 if mode.skill in (1, 5) else 1
        if kind in KEY_PICKUPS:
            colour = KEY_PICKUPS[kind]
            if netgame and colour in self.keys:
                return False
            self.keys.add(colour)
            self.key_kinds[colour] = kind
        elif kind in WEAPON_PICKUPS:
            weapon = WEAPON_PICKUPS[kind]
            ammo = WEAPONS[weapon].ammo
            new_weapon = weapon not in self.weapons
            if stay and not dropped and not new_weapon:
                return False  # Weapons that stay on the floor: each marine takes one, once per life.
            if not new_weapon and (not ammo or self.ammo(ammo) >= campaign.ammo_limit(self.backpack, ammo)):
                return False
            self.weapons.add(weapon)
            if new_weapon:
                self.weapon = weapon
            if ammo:
                clips = 1 if dropped else mode.match().stay_clips if stay else 2
                amounts: dict[str, int] = {"bullets": 10, "shells": 4, "rockets": 1, "cells": 20}
                amount = amounts[ammo] * clips * multiplier
                self.set_ammo(ammo, min(campaign.ammo_limit(self.backpack, ammo), self.ammo(ammo) + amount))
        elif kind in AMMO_PICKUPS:
            ammo = AMMO_PICKUPS[kind].ammo
            amount = AMMO_PICKUPS[kind].amount
            if kind == 2007 and dropped:
                amount //= 2
            if self.ammo(ammo) >= campaign.ammo_limit(self.backpack, ammo):
                return False
            self.set_ammo(ammo, min(campaign.ammo_limit(self.backpack, ammo), self.ammo(ammo) + amount * multiplier))
        elif kind == 8:
            self.backpack = True
            self.set_ammo("bullets", min(campaign.ammo_limit(True, "bullets"), self.bullets + 10 * multiplier))
            self.set_ammo("shells", min(campaign.ammo_limit(True, "shells"), self.shells + 4 * multiplier))
            self.set_ammo("rockets", min(campaign.ammo_limit(True, "rockets"), self.rockets + 1 * multiplier))
            self.set_ammo("cells", min(campaign.ammo_limit(True, "cells"), self.cells + 20 * multiplier))
        elif kind in (2011, 2012):
            if self.health >= 100:
                return False
            self.health = min(100, self.health + (10 if kind == 2011 else 25))
        elif kind == 2014:
            self.health = min(200, self.health + 1)
        elif kind == 2015:
            self.armor = min(200, self.armor + 1)
        elif kind in (2018, 2019):
            if self.armor >= (100 if kind == 2018 else 200):
                return False
            self.armor_type = 1 if kind == 2018 else 2
            self.armor = 100 * self.armor_type
        elif kind == 2013:
            self.health = min(200, self.health + 100)
        elif kind == 2023:
            self.health = max(100, self.health)
            self.berserk = True
            self.weapon = "fist"
            self.flash("berserk")
        elif kind == 2022:
            self.set_power(INVULNERABILITY, 30.0)
        elif kind == 2024:
            self.set_power(INVISIBILITY, 60.0)
        elif kind == 2025:
            self.set_power(SUIT, 60.0)
        elif kind == 2045:
            self.set_power(LIGHT_VISOR, 120.0)
        elif kind == 2026:
            self.all_map = True
        else:
            return False
        if kind in COUNT_ITEMS:
            mode.item_count += 1
            self.items += 1
        mode.sound("DSWPNUP" if kind in WEAPON_PICKUPS else "DSITEMUP", 1.0, who=self)
        self.notify("PICKED UP " + ITEMS.get(kind, "ITEM"), 1.5)
        self.flash("pickup")
        return True

    def hurt(self, damage: int, source: Actor = None, environment: bool = False) -> None:
        """Damage from `source` (a marine, a monster...); `environment` for the level (nukage, crushers).

        In a deathmatch the marine that brings this one to 0 health gets a frag; the level, or the marine
        itself, costs one. Telefrags (10000) go through invulnerability and god mode.
        """
        mode = cast(DoomHangarMode, mode_now())  # damage is the simulation's: the game mode's
        if self.dead or mode.won:
            return
        if (self.power(INVULNERABILITY) > 0 or self.god_mode) and damage < 1000:
            return
        if mode.skill == 1:
            damage = max(1, damage // 2)
        absorb = min(self.armor, damage // (2 if self.armor_type == 2 else 3))
        self.armor -= absorb
        self.health = max(0, self.health - damage + absorb)
        self.flash("pain")
        pawn = PlayerState.GetPawn(self)
        at = KismetMathLibrary.MakeVector(1.0e30, 0.0, 0.0)  # Python's None without a pawn: no place
        if pawn is not None:
            at = Actor.K2_GetActorLocation(pawn)
        mode.sound("DSPLPAIN", at=at)
        if self.health == 0:
            self.dead = True
            self.respawn_timer = RESPAWN_DELAY
            mode.sound("DSPLDETH", at=at)
            mode.score_frag(self, source, environment)
            if not net.networked():
                mode.music.stop()


class DoomGameState(LevelRuntime):
    """What every machine needs to show the level: which map, the moving sectors, the switches, the totals.

    On the server the game mode writes it each frame; on a client it builds the level from the replicated
    map and applies the moving sectors to its own native geometry.

    Python's game state is the engine's (the game mode's `game_state_class`). A Blueprint class has one parent,
    and this one is a `LevelRuntime`: it is a replicated actor that the engine's game mode (`DoomGame`) spawns
    next to the simulation, and the engine keeps its own plain game state.
    """

    mover_state: list[float] = rep_notify([], "on_movers")
    switch_state: list[int] = rep_notify([], "on_switches")
    secret_count: int = replicated(0)
    server_elapsed: float = replicated(0.0)
    built_serial: int  # Python's `built` tuple: the serial and the map this machine built
    built_marker: str
    synced: bool
    intermission_music: bool
    ending_music: bool
    local_switches: set[int]
    things_scan: float
    thing_actors: list[Actor]

    def post_init(self) -> None:
        self.init_common()
        self.networked = True
        self.menu = ""
        self.started = True
        self.testing = False
        self.positioned = True
        self.ready = False
        self.loaded_map = False  # Python's `loaded_map` is a property that reads `ready`
        self.built_serial = -1
        self.built_marker = ""
        self.synced = False
        self.intermission_music = False
        self.ending_music = False
        self.local_switches.clear()
        self.maps.clear()
        self.things_scan = -9.0
        self.thing_actors.clear()
        # Python's `secrets` is a property here, a range of `secret_count`; nothing reads a client's secrets.

    def begin_play(self) -> None:
        if Actor.HasAuthority(self):
            net.replicate(self)
        else:
            lighting.start(self)  # a client's screen settings and lighting; the server's mode did its own

    def end_play(self, reason: EEndPlayReason) -> None:
        clear_cache()

    def things(self) -> list[Actor]:
        """A client has no object list: the replicated things in the world (rescanned twice a second)."""
        if self.elapsed - self.things_scan >= 0.5 or self.elapsed < self.things_scan:
            self.things_scan = self.elapsed
            self.thing_actors.clear()
            for actor in GameplayStatics.GetAllActorsOfClass(ActorClass=DoomSprite):
                if valid(actor):  # projectiles too (they are sprites): Python lists them twice
                    self.thing_actors.append(actor)
            for actor in GameplayStatics.GetAllActorsOfClass(ActorClass=DoomBarrel):
                if valid(actor):
                    self.thing_actors.append(actor)
            for actor in GameplayStatics.GetAllActorsOfClass(ActorClass=DoomDemon):
                if valid(actor):
                    self.thing_actors.append(actor)
            for actor in GameplayStatics.GetAllActorsOfClass(ActorClass=DoomProjectile):
                if valid(actor):
                    self.thing_actors.append(actor)
        return self.thing_actors

    # -- level on a client -----------------------------------------------------------------------------------

    def on_level(self) -> None:
        self.synced = False  # tick() rebuilds as soon as both the map and its serial arrived

    def rebuild(self) -> None:
        self.ready = False
        self.loaded_map = False
        self.clear_level()
        self.switches.clear()
        self.local_switches.clear()
        self.switch_timers.clear()
        self.load_data(self.marker)
        self.build()
        self.ready = True
        self.loaded_map = True
        self.built_serial = self.level_serial
        self.built_marker = self.marker
        self.intermission_music = False
        self.ending_music = False
        self.music.play(music_name(self.marker))  # music is local: each machine plays its own
        self.on_movers()
        self.on_switches()
        # Python calls `apply_replicated` on every actor that has one: these classes' actors.
        for actor in GameplayStatics.GetAllActorsOfClass(ActorClass=DoomDemon):
            cast(DoomDemon, actor).apply_replicated()
        for actor in GameplayStatics.GetAllActorsOfClass(ActorClass=DoomSprite):
            cast(DoomSprite, actor).apply_replicated()
        for actor in GameplayStatics.GetAllActorsOfClass(ActorClass=DoomBarrel):
            cast(DoomBarrel, actor).apply_replicated()

    def on_movers(self) -> None:
        """The moving sectors arrived: put the doors, floors and ceilings where the server has them."""
        if not self.ready:
            return
        values = self.mover_state
        if not values:
            return
        order = geometry.mover_order(self)
        if len(values) != len(order):
            return
        for i, entry in enumerate(order):
            geometry.set_mover(self, entry.kind, entry.index, values[i])
        geometry.refresh_changed(self)

    def on_switches(self) -> None:
        if not self.ready:
            return
        wanted: set[int] = set(self.switch_state)
        for index in wanted:
            if index not in self.local_switches:
                campaign.set_switch(self, index, False)
        for index in self.local_switches:
            if index not in wanted:
                for button in self.button_materials[index].items:
                    MaterialInstanceDynamic.SetTextureParameterValue(
                        button.material, "DoomTexture", self.texture(button.texture)
                    )
        self.local_switches = wanted
        self.switches = set(wanted)

    def tick(self, delta_seconds: float) -> None:
        if Actor.HasAuthority(self):
            return  # the server's game mode drives everything; this is only its replicated mirror
        if self.marker and (self.built_serial != self.level_serial or self.built_marker != self.marker):
            self.rebuild()
        if not self.ready:
            return
        if not self.synced or abs(self.elapsed - self.server_elapsed) > 0.5:
            self.elapsed = self.server_elapsed
            self.synced = True
        if self.won:
            self.elapsed = self.server_elapsed  # the clock stops at the exit
        else:
            self.elapsed += delta_seconds
        self.notice_timer = max(0.0, self.notice_timer - delta_seconds)
        if self.finished_episode and not self.ending_music:
            self.ending_music = True
            self.music.play(campaign.ending_music(self.marker))
        elif self.won and not self.finished_episode and not self.intermission_music:
            self.intermission_music = True
            self.music.play("D_INTER.mid")
        campaign.tick_materials(self, delta_seconds, True)
        if lighting.active():
            lighting.tick(self, delta_seconds)
        self.update_view(delta_seconds)

    # -- multicast events ------------------------------------------------------------------------------------

    @multicast
    def mc_sound(self, key: str, volume: float, x: float, y: float, z: float, positional: bool) -> None:
        """A one-shot sound, played on every machine; quieter the farther the listener is from `(x, y, z)`."""
        mode = mode_now()
        if mode is None or not mode.ready:
            return
        if positional:
            listener = player_now()
            if listener is not None:
                p = Actor.K2_GetActorLocation(listener)
                distance = math.sqrt((p.x - x) ** 2 + (p.y - y) ** 2 + (p.z - z) ** 2) / SCALE
                volume *= max(0.0, min(1.0, 1.0 - (distance - 160.0) / 1040.0))
        if volume > 0.01:
            mode.play_sound(key, volume)

    @multicast
    def mc_effect(self, name: str, x: float, y: float, z: float) -> None:
        mode = mode_now()
        if mode is None or not mode.ready:
            return
        mode.spawn_effect(name, KismetMathLibrary.MakeVector(x, y, z))
