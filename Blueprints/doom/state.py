from doom import campaign, net
from doom.common import ITEMS, mode_now
from doom.rules import AMMO_PICKUPS, COUNT_ITEMS, KEY_PICKUPS, WEAPON_PICKUPS, WEAPONS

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

    health: int
    armor: int
    armor_type: int
    bullets: int
    shells: int
    rockets: int
    cells: int
    weapon: str
    backpack: bool
    berserk: bool
    all_map: bool
    dead: bool
    god_mode: bool
    kills: int  # this level's score, credited to the marine that earned it
    items: int
    secret_found: int
    frags: int  # 0 in co-op; deathmatch: kills of others minus suicides
    # Deathmatch: how often this marine killed each marine (by start index); its own entry is suicides.
    frag_table: list[int]
    noclip: bool
    start_index: int
    power_until: list[float]
    fire_serial: int
    fired_weapon: str
    flash_variant: int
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

    # -- the server's side -----------------------------------------------------------------------------------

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

    def flash(self, kind: str) -> None:
        """Tell the owner's screen."""
        if kind == "pain":
            self.pain = 0.25
        elif kind == "pickup":
            self.pickup_flash = 0.3
        elif kind == "berserk":
            self.berserk_flash = 4.0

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
        mode.sound("DSWPNUP" if kind in WEAPON_PICKUPS else "DSITEMUP", 1.0)
        self.notify("PICKED UP " + ITEMS.get(kind, "ITEM"), 1.5)
        self.flash("pickup")
        return True

    def hurt(self, damage: int, source: Actor = None, environment: bool = False) -> None:
        """Damage from `source` (a marine, a monster...); `environment` for the level (nukage, crushers).

        In a deathmatch the marine that brings this one to 0 health gets a frag; the level, or the marine
        itself, costs one. Telefrags (10000) go through invulnerability and god mode.
        """
        mode = mode_now()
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
        mode.sound("DSPLPAIN", 0.8)
        if self.health == 0:
            self.dead = True
            self.respawn_timer = RESPAWN_DELAY
            mode.sound("DSPLDETH", 0.8)
            mode.score_frag(self, source, environment)
            if not net.networked():
                mode.music.stop()
