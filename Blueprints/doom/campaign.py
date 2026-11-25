"""Campaign flow: level changes, menus, saves, the animated and switch textures.

The Python game reads the player's inventory through the game mode, which forwards each field to the
DoomPlayerState of the player at this machine (level.PLAYER_FIELDS); here the functions take or look up that
player state (`mode.primary()`).
"""

from doom import dataset, geometry, lighting, net, rng
from doom.common import KEYS, SCALE
from doom.data import AnimatedMaterial, CeilingState, DoomSave, DoorState, HostOptions, IntermissionRow, IntermissionStats, Inventory, MoverState, SavedThing
from doom.hud import DoomHUD
from doom.level import LevelRuntime
from doom.mode import DoomHangarMode
from doom.monsters import DoomDemon
from doom.player import DoomController
from doom.projectiles import DoomProjectile
from doom.rules import (
    AMMO_MAX,
    ANIMATIONS,
    EPISODE_GRAPHICS,
    MONSTERS,
    SKILL_GRAPHICS,
    WEAPONS,
    map_heading,
    next_map,
    par_time,
    read_save,
    save_path,
    write_save,
)
from doom.state import DoomPlayerState
from doom.world import DoomBarrel, DoomEffect, DoomSprite


def freeze(pawn: Actor, moving: bool, flying: bool) -> None:
    """Stop a character where it stands, or let it move again."""
    character = cast(Character, pawn)
    if character is None:
        return
    movement = as_(CharacterMovementComponent, character.CharacterMovement)
    if not moving:
        MovementComponent.StopMovementImmediately(movement)
        CharacterMovementComponent.SetMovementMode(movement, EMovementMode.MOVE_None)
    else:
        CharacterMovementComponent.SetMovementMode(
            movement, EMovementMode.MOVE_Flying if flying else EMovementMode.MOVE_Walking
        )


def enter_menu(mode: LevelRuntime, screen: str = "main") -> None:
    mode.menu = screen
    mode.menu_row = 1 if screen == "save" else 0
    if mode.networked:
        return  # a network game cannot be paused
    freeze(GameplayStatics.GetPlayerPawn(PlayerIndex=0), False, False)
    for enemy in cast(DoomHangarMode, mode).enemies:  # the single-player game's mode is the simulation
        if valid(enemy):
            freeze(enemy, False, False)


def leave_menu(mode: LevelRuntime) -> None:
    mode.menu = ""
    if mode.networked:
        return
    primary = mode.primary()
    if primary is not None and not primary.dead:
        freeze(GameplayStatics.GetPlayerPawn(PlayerIndex=0), True, False)
    for enemy in cast(DoomHangarMode, mode).enemies:  # the single-player game's mode is the simulation
        if valid(enemy) and not enemy.dead:
            freeze(enemy, True, enemy.type_id in (3005, 3006))


# -- the multiplayer screen: host a network game or join one -------------------------------------------------

MATCHES: list[str] = ["coop", "deathmatch", "altdeath"]
MATCH_NAMES: dict[str, str] = {"coop": "CO-OP", "deathmatch": "DEATHMATCH", "altdeath": "ALTDEATH"}
FRAG_LIMITS: list[int] = [0, 5, 10, 20, 50]
TIME_LIMITS: list[int] = [0, 5, 10, 15, 20, 30]  # minutes
HOST_ROW = 6  # the screen's rows above it change the host's options
JOIN_ROW = 7
ADDRESS_KEYS: dict[str, Key] = {
    "0": "Zero", "1": "One", "2": "Two", "3": "Three", "4": "Four", "5": "Five", "6": "Six", "7": "Seven",
    "8": "Eight", "9": "Nine",
    "a": "A", "b": "B", "c": "C", "d": "D", "e": "E", "f": "F", "g": "G", "h": "H", "i": "I", "j": "J", "k": "K",
    "l": "L", "m": "M", "n": "N", "o": "O", "p": "P", "q": "Q", "r": "R", "s": "S", "t": "T", "u": "U", "v": "V",
    "w": "W", "x": "X", "y": "Y", "z": "Z",
    ".": "Period", "-": "Hyphen",
}
EDIT_KEYS: dict[str, Key] = {"BackSpace": "BackSpace"}  # Python's BACKSPACE


def cycle(values: list[int], value: int, delta: int) -> int:
    """The value `delta` steps after `value` in `values`, round the end (Python's takes any tuple: the match
    names go through `cycle_match`)."""
    return values[(values.index(value) + delta) % len(values)]


def cycle_match(value: str, delta: int) -> str:
    """`cycle(MATCHES, value, delta)`."""
    return MATCHES[(MATCHES.index(value) + delta) % len(MATCHES)]


def host_choice(mode: DoomHangarMode) -> HostOptions:
    """The network game the multiplayer screen describes."""
    return HostOptions(
        mode.host_match,
        mode.host_fraglimit,
        float(mode.host_timelimit),
        mode.host_monsters,
        f"E{mode.selected_episode}M{mode.selected_map}",
    )


def change_host(mode: DoomHangarMode, row: int, delta: int) -> None:
    """Left or right on one of the multiplayer screen's option rows."""
    if row == 0:
        mode.host_match = cycle_match(mode.host_match, delta)
        mode.host_monsters = mode.host_match == "coop"  # how people play each mode, as the options' default
    elif row == 1:
        mode.selected_episode = (mode.selected_episode - 1 + delta) % 4 + 1
    elif row == 2:
        mode.selected_map = (mode.selected_map - 1 + delta) % 9 + 1
    elif row == 3:
        mode.host_monsters = not mode.host_monsters
    elif row == 4:
        mode.host_fraglimit = cycle(FRAG_LIMITS, mode.host_fraglimit, delta)
    else:
        mode.host_timelimit = cycle(TIME_LIMITS, mode.host_timelimit, delta)


def start_server(options: HostOptions) -> None:
    """Become a listen server for `options`: the game travels to its first map with them in the URL (the
    project's default game mode is the game's)."""
    GameplayStatics.OpenLevel(LevelName="/Engine/Maps/Entry", bAbsolute=True, Options=net.travel_options(options))


def connect(address: str) -> None:
    """Join the listen server at `address`, a host name or an IP (UDP port 7777 unless `address:port`)."""
    GameplayStatics.OpenLevel(LevelName=address, bAbsolute=True, Options="")


def leave_game() -> None:
    """Leave a network game (a host ends it): back to the single-player title screen."""
    GameplayStatics.OpenLevel(LevelName="/Engine/Maps/Entry", bAbsolute=True, Options="")


def address_input(mode: DoomHangarMode, controller: DoomController) -> None:
    """Typing the host's address on the multiplayer screen: Enter joins, Escape stops typing."""
    if pressed(controller, "Escape"):
        mode.typing_address = False
        return
    if pressed(controller, "Enter"):
        mode.typing_address = False
        if mode.join_address:
            mode.notice = f"JOINING {mode.join_address.upper()}"
            mode.notice_timer = 10.0
            connect(mode.join_address)
        return
    if PlayerController.WasInputKeyJustPressed(controller, EDIT_KEYS["BackSpace"]):
        mode.join_address = mode.join_address[:-1]
    for character, key in ADDRESS_KEYS.items():
        if PlayerController.WasInputKeyJustPressed(controller, key):
            mode.join_address = (mode.join_address + character)[:64]


ENDING_DELAY = 12.0  # seconds a co-op game shows the end of an episode before the next one starts


def load_level(
    mode: DoomHangarMode,
    marker: str,
    skill: int,
    carry: Inventory = Inventory(),
    players: dict[int, Inventory] = {},
) -> None:
    """Start a map. `carry` is the single player's inventory; `players` the co-op ones by start index. An
    inventory whose `kept` flag is false is Python's None (a fresh start)."""
    if marker not in mode.maps or skill < 1 or skill > 5:
        return
    mode.music.stop()
    mode.clear_level()
    mode.marker = marker
    mode.skill = skill
    mode.level_serial += 1  # clients rebuild their copy of the level
    mode.load_data(marker)
    mode.build()
    mode.restart()
    # Co-op marines keep their own inventories; joiners and dead marines start fresh.
    if players:
        for ps in mode.players():
            saved, found = players.find(ps.start_index)
            if found and saved.kept:
                apply_inventory(ps, saved)
    elif carry.kept:
        primary = mode.primary()
        if primary is not None:
            apply_inventory(primary, carry)
    mode.menu = ""
    mode.started = True
    mode.finished_episode = False
    mode.secret_exit = False
    mode.notice = map_heading(marker).upper()
    mode.notice_timer = 3.0


def inventory(ps: DoomPlayerState) -> Inventory:
    """What a marine carries, as a value that outlives the level."""
    powers: list[float] = []
    for index in range(4):
        powers.append(ps.power(index))
    return Inventory(
        True, ps.god_mode, ps.health, ps.armor, ps.bullets, ps.shells, ps.rockets, ps.cells, ps.weapon,
        ps.backpack, ps.berserk, ps.armor_type, ps.all_map, list(ps.weapons), powers,
    )


def apply_inventory(ps: DoomPlayerState, state: Inventory) -> None:
    ps.god_mode = state.god_mode
    ps.health = state.health
    ps.armor = state.armor
    ps.bullets = state.bullets
    ps.shells = state.shells
    ps.rockets = state.rockets
    ps.cells = state.cells
    ps.weapon = state.weapon
    ps.backpack = state.backpack
    ps.berserk = state.berserk
    ps.armor_type = state.armor_type
    ps.all_map = state.all_map
    for index, seconds in enumerate(state.powers):
        ps.set_power(index, seconds)
    ps.weapons.clear()
    for weapon in state.weapons:
        ps.weapons.add(weapon)


def next_map_inventory(owner: DoomPlayerState) -> Inventory:
    """What a marine takes to the next map: health, armor, weapons and ammo stay; keys and powerups go, and
    so does the automap power."""
    kept = inventory(owner)
    kept.powers = [0.0, 0.0, 0.0, 0.0]  # invulnerability, invisibility, suit, light visor
    kept.berserk = False
    kept.all_map = False
    return kept


def carry_over(ps: DoomPlayerState) -> Inventory:
    """What a network marine takes to the next map. A marine that is dead when the exit is used starts the
    next map like a new one (pistol, 100 health): Python's None, an inventory whose `kept` flag is false here."""
    if ps.dead:
        return Inventory()
    return next_map_inventory(ps)


def ending_music(marker: str) -> str:
    return "D_VICTOR.mid" if marker[1] in "12" else "D_BUNNY.mid"


def finish_level(mode: DoomHangarMode, secret: bool = False) -> None:
    if mode.won:
        return
    mode.won = True
    mode.secret_exit = secret
    mode.music.play("D_INTER.mid")
    for player in mode.marines():
        MovementComponent.StopMovementImmediately(as_(CharacterMovementComponent, player.CharacterMovement))


def advance(mode: DoomHangarMode) -> None:
    if mode.networked and mode.finished_episode:
        return  # the episode's end is on the screens: the server moves on by itself
    marker = next_map(mode.marker, mode.secret_exit)
    if marker == "":
        mode.finished_episode = True
        mode.music.play(ending_music(mode.marker))
        if mode.networked:  # nobody pauses: every screen shows the end, then the next episode begins
            mode.ending_timer = ENDING_DELAY
        else:
            mode.menu = "ending"
        return
    if mode.networked:
        # Python's `carried` is None without carry-over: an empty map here.
        carried: dict[int, Inventory] = {}
        if mode.match().carry_inventory:
            for ps in mode.players():
                carried[ps.start_index] = carry_over(ps)
        load_level(mode, marker, mode.skill, players=carried)
        return
    primary = mode.primary()
    kept = Inventory()  # Python's next_map_inventory(mode), which reads the player at this machine
    if primary is not None:
        kept = next_map_inventory(primary)
    load_level(mode, marker, mode.skill, kept)
    save_game(mode, 0)


def next_episode(mode: DoomHangarMode) -> None:
    """A co-op game after the end of an episode: the first map of the next one (E4 returns to E1), all new."""
    load_level(mode, f"E{int(mode.marker[1]) % 4 + 1}M1", mode.skill)


def secret_total(mode: LevelRuntime) -> int:
    return int(sum(sector.special == 9 for sector in mode.data.sectors))


def intermission_stats(mode: LevelRuntime) -> IntermissionStats:
    """The network intermission: percentages per marine, or a deathmatch's frags."""
    total_kills = max(1, mode.total)
    total_items = max(1, mode.total_items)
    total_secrets = max(1, secret_total(mode))
    rows: list[IntermissionRow] = []
    for ps in net.players():
        rows.append(IntermissionRow(
            ps.start_index + 1,
            ps.kills,
            ps.items,
            ps.secret_found,
            ps.kills * 100 // total_kills,
            ps.items * 100 // total_items,
            ps.secret_found * 100 // total_secrets,
            ps.frags,
            list(ps.frag_table),  # deathmatch: how often it killed each marine (by start)
        ))
    return IntermissionStats(mode.marker, rows, int(mode.elapsed), par_time(mode.marker), mode.match().count_frags)


# -- saves -----------------------------------------------------------------------------------------------------
# Both games fill an engine SaveGame. Python's (savegame.DoomSave) keeps its dicts as lists of structs that carry
# their key, as UnrealPy properties have no maps, and the random module's 625-word state; this one keeps maps
# and its generator's single number.


def thing_id(obj: Actor) -> int:
    """`getattr(obj, "thing_id", -1)`: the map thing an object was spawned for (-1: none)."""
    demon = cast(DoomDemon, obj)
    if demon is not None:
        return demon.thing_id
    sprite = cast(DoomSprite, obj)
    if sprite is not None:
        return sprite.thing_id
    barrel = cast(DoomBarrel, obj)
    if barrel is not None:
        return barrel.thing_id
    return -1


def object_fields(obj: Actor) -> SavedThing:
    """The fields of Python's list that `obj` has (Python reads them by name, with `hasattr` and `getattr`)."""
    saved = SavedThing()
    demon = cast(DoomDemon, obj)
    if demon is not None:
        saved.prefix = demon.prefix
        saved.health = demon.health
        saved.dead = demon.dead
        saved.awake = demon.awake
        saved.clock = demon.clock
        saved.frame = demon.frame
        saved.anim = demon.anim
        saved.anim_time = demon.anim_time
        saved.fired = demon.fired
        saved.action_event = demon.action_event
        saved.facing = demon.facing
        saved.charge_time = demon.charge_time
        saved.charge_direction = demon.charge_direction
        saved.spawn_x = demon.spawn_x
        saved.spawn_y = demon.spawn_y
        saved.spawn_z = demon.spawn_z
        saved.spawn_health = demon.spawn_health
        saved.type_id = demon.type_id
    barrel = cast(DoomBarrel, obj)
    if barrel is not None:
        saved.health = barrel.health
        saved.clock = barrel.clock
        saved.key = barrel.key
        saved.exploded = barrel.exploded
    sprite = cast(DoomSprite, obj)
    if sprite is not None:
        saved.kind = sprite.kind
        saved.key = sprite.key
        saved.taken = sprite.taken
        saved.dropped = sprite.dropped
    projectile = cast(DoomProjectile, obj)
    if projectile is not None:
        saved.age = projectile.age
        saved.dx = projectile.dx
        saved.dy = projectile.dy
        saved.dz = projectile.dz
        saved.speed = projectile.speed
        saved.damage = projectile.damage
        saved.radius = projectile.radius
        saved.weapon = projectile.weapon
        saved.friendly = projectile.friendly
        saved.stage = projectile.stage
        saved.family = projectile.family
        saved.sprayed = projectile.sprayed
    return saved


def set_object_fields(obj: Actor, saved: SavedThing) -> None:
    """Give `obj` the saved fields of its kind (Python sets each saved field by name with `setattr`)."""
    demon = cast(DoomDemon, obj)
    if demon is not None:
        demon.prefix = saved.prefix
        demon.health = saved.health
        demon.dead = saved.dead
        demon.awake = saved.awake
        demon.clock = saved.clock
        demon.frame = saved.frame
        demon.anim = saved.anim
        demon.anim_time = saved.anim_time
        demon.fired = saved.fired
        demon.action_event = saved.action_event
        demon.facing = saved.facing
        demon.charge_time = saved.charge_time
        demon.charge_direction = saved.charge_direction
        demon.spawn_x = saved.spawn_x
        demon.spawn_y = saved.spawn_y
        demon.spawn_z = saved.spawn_z
        demon.spawn_health = saved.spawn_health
        demon.type_id = saved.type_id
    barrel = cast(DoomBarrel, obj)
    if barrel is not None:
        barrel.health = saved.health
        barrel.clock = saved.clock
        barrel.key = saved.key
        barrel.exploded = saved.exploded
    sprite = cast(DoomSprite, obj)
    if sprite is not None:
        sprite.kind = saved.kind
        sprite.key = saved.key
        sprite.taken = saved.taken
        sprite.dropped = saved.dropped
    projectile = cast(DoomProjectile, obj)
    if projectile is not None:
        projectile.age = saved.age
        projectile.dx = saved.dx
        projectile.dy = saved.dy
        projectile.dz = saved.dz
        projectile.speed = saved.speed
        projectile.damage = saved.damage
        projectile.radius = saved.radius
        projectile.weapon = saved.weapon
        projectile.friendly = saved.friendly
        projectile.stage = saved.stage
        projectile.family = saved.family
        projectile.sprayed = saved.sprayed
        projectile.configured = True  # Python's projectile flies once it has these fields; the port's waits for this


def snapshot(mode: DoomHangarMode) -> DoomSave:
    player = GameplayStatics.GetPlayerPawn(PlayerIndex=0)
    controller = GameplayStatics.GetPlayerController(PlayerIndex=0)
    ps = mode.primary()
    state = cast(DoomSave, GameplayStatics.CreateSaveGameObject(DoomSave))
    for obj in mode.objects:
        if not valid(obj):
            continue
        if isinstance(obj, DoomEffect):
            continue  # Transient decorations do not participate in saved gameplay state.
        role = "enemy" if isinstance(obj, DoomDemon) else "barrel" if isinstance(obj, DoomBarrel) else "item"
        if isinstance(obj, DoomProjectile):
            role = "projectile"
        # Python's projectile keeps its shooter as the engine's owner of the actor; the port's as `shooter`.
        owner = Actor.GetOwner(obj)
        projectile = cast(DoomProjectile, obj)
        if projectile is not None:
            owner = projectile.shooter
        saved = object_fields(obj)
        saved.role = role
        saved.id = thing_id(obj)
        saved.position = Actor.K2_GetActorLocation(obj)
        saved.hidden = as_(bool, obj.bHidden)
        saved.owner_id = thing_id(owner) if owner is not None else -1
        state.objects.append(saved)
    state.source_sha256 = mode.data.source_sha256
    state.map = mode.marker
    state.skill = mode.skill
    state.inventory = inventory(ps)
    # Python sorts the sets (keys, secrets, triggered, switches) for a stable file; a list of them keeps the same.
    state.keys = list(ps.keys)
    state.key_kinds = ps.key_kinds
    state.player = Actor.K2_GetActorLocation(player)
    state.rotation = Controller.GetControlRotation(controller)
    state.elapsed = mode.elapsed
    state.cooldown = ps.cooldown
    state.weapon_action = ps.weapon_action
    state.weapon_clock = ps.weapon_clock
    state.weapon_event = ps.weapon_event
    state.flash_variant = ps.flash_variant
    state.pickup_flash = ps.pickup_flash
    state.berserk_flash = ps.berserk_flash
    state.kills = mode.kills
    state.item_count = mode.item_count
    state.secrets = list(mode.secrets)
    state.triggered = list(mode.triggered)
    state.switches = list(mode.switches)
    state.switch_timers = mode.switch_timers
    state.won = mode.won
    state.secret_exit = mode.secret_exit
    state.dead = ps.dead
    for index, door in mode.doors.items():
        state.doors[index] = DoorState(
            door.height, door.target, door.opened, door.timer, door.closed, door.speed, door.reopen, door.stays
        )
    for index, mover in mode.movers.items():
        state.movers[index] = MoverState(
            mover.kind, mover.speed, mover.target, mover.offset, mover.goal, mover.wait, mover.active, mover.high
        )
    for index, ceiling in mode.ceilings.items():
        state.ceilings[index] = CeilingState(
            ceiling.offset, ceiling.goal, ceiling.speed, ceiling.active, ceiling.low, ceiling.high, ceiling.cycle,
            ceiling.crush, ceiling.slows, ceiling.base_speed,
        )
    state.random_state = rng._state
    return state


def save_game(mode: DoomHangarMode, slot: int) -> bool:
    if mode.networked:
        mode.notice = "SAVING IS SINGLE-PLAYER ONLY"
        mode.notice_timer = 3.0
        return False
    primary = mode.primary()
    if not mode.started or (primary is not None and primary.dead):
        mode.notice = "START A GAME BEFORE SAVING"
        mode.notice_timer = 3.0
        return False
    error = write_save(dataset.save_root(), slot, snapshot(mode))
    if error:
        mode.notice = f"SAVE FAILED: {error}"
        mode.notice_timer = 4.0
        return False
    mode.notice = f"SAVED SLOT {slot}"
    mode.notice_timer = 2.0
    return True


def load_game(mode: DoomHangarMode, slot: int) -> bool:
    if mode.networked:
        mode.notice = "LOADING IS SINGLE-PLAYER ONLY"
        mode.notice_timer = 3.0
        return False
    state, error = read_save(dataset.save_root(), slot, mode.data.source_sha256)
    if error:
        mode.notice = f"LOAD FAILED: {error}"
        mode.notice_timer = 4.0
        return False
    load_level(mode, state.map, state.skill)
    ps = mode.primary()
    # Powerups are kept as expiry times on the level clock, so the clock is restored before them.
    mode.elapsed = state.elapsed
    apply_inventory(ps, state.inventory)
    ps.keys = set(state.keys)
    ps.key_kinds = state.key_kinds
    ps.weapon_action = state.weapon_action
    ps.weapon_clock = state.weapon_clock
    ps.weapon_event = state.weapon_event
    ps.flash_variant = state.flash_variant
    ps.pickup_flash = state.pickup_flash
    ps.berserk_flash = state.berserk_flash
    ps.cooldown = state.cooldown
    mode.kills = state.kills
    mode.item_count = state.item_count
    mode.won = state.won
    mode.secret_exit = state.secret_exit
    ps.dead = state.dead
    mode.secrets, mode.triggered = set(state.secrets), set(state.triggered)
    mode.switch_timers = state.switch_timers
    for i in state.switches:
        set_switch(mode, i, False)
    # Python updates the doors, movers and ceilings in one loop, by the collection's name.
    for index, saved_door in state.doors.items():
        door = mode.doors[index]
        door.height = saved_door.height
        door.target = saved_door.target
        door.opened = saved_door.opened
        door.timer = saved_door.timer
        door.closed = saved_door.closed
        door.speed = saved_door.speed
        door.reopen = saved_door.reopen
        door.stays = saved_door.stays
        if door.actor:
            Actor.K2_SetActorLocation(door.actor, KismetMathLibrary.MakeVector(0.0, 0.0, door.height * SCALE), False, True)
    for index, saved_mover in state.movers.items():
        mover = mode.movers[index]
        mover.kind = saved_mover.kind
        mover.speed = saved_mover.speed
        mover.target = saved_mover.target
        mover.offset = saved_mover.offset
        mover.goal = saved_mover.goal
        mover.wait = saved_mover.wait
        mover.active = saved_mover.active
        mover.high = saved_mover.high
        if mover.actor:
            Actor.K2_SetActorLocation(mover.actor, KismetMathLibrary.MakeVector(0.0, 0.0, mover.offset * SCALE), False, True)
    for index, saved_ceiling in state.ceilings.items():
        ceiling = mode.ceilings[index]
        ceiling.offset = saved_ceiling.offset
        ceiling.goal = saved_ceiling.goal
        ceiling.speed = saved_ceiling.speed
        ceiling.active = saved_ceiling.active
        ceiling.low = saved_ceiling.low
        ceiling.high = saved_ceiling.high
        ceiling.cycle = saved_ceiling.cycle
        ceiling.crush = saved_ceiling.crush
        ceiling.slows = saved_ceiling.slows
        ceiling.base_speed = saved_ceiling.base_speed
        if ceiling.actor:
            Actor.K2_SetActorLocation(
                ceiling.actor, KismetMathLibrary.MakeVector(0.0, 0.0, ceiling.offset * SCALE), False, True
            )
    existing: dict[int, Actor] = {thing_id(obj): obj for obj in mode.objects if thing_id(obj) >= 0}
    retained: list[Actor] = []
    for saved in state.objects:
        obj: Actor = None
        if saved.id >= 0 and saved.id in existing:
            obj = existing[saved.id]
            existing.pop(saved.id)
        if obj is None:
            if saved.role == "enemy":
                obj = spawn(DoomDemon, saved.position)
            elif saved.role == "barrel":
                obj = spawn(DoomBarrel, saved.position)
            elif saved.role == "projectile":
                obj = spawn(DoomProjectile, saved.position)
            else:
                obj = spawn(DoomSprite, saved.position)
        demon = cast(DoomDemon, obj)
        sprite = cast(DoomSprite, obj)
        barrel = cast(DoomBarrel, obj)
        if demon is not None:
            demon.thing_id = saved.id
        elif sprite is not None:
            sprite.thing_id = saved.id
        elif barrel is not None:
            barrel.thing_id = saved.id
        Actor.K2_SetActorLocation(obj, saved.position, False, True)
        set_object_fields(obj, saved)
        if demon is not None:
            demon.attack_sound = MONSTERS[demon.type_id].attack_sound
            demon.frame = ""
            demon.image(saved.frame if saved.frame else demon.prefix + "A1")
            if demon.dead:
                CharacterMovementComponent.SetMovementMode(
                    as_(CharacterMovementComponent, demon.CharacterMovement), EMovementMode.MOVE_None
                )
                PrimitiveComponent.SetCollisionEnabled(demon.CapsuleComponent, ECollisionEnabled.NoCollision)
        else:
            if sprite is not None:
                sprite.key = ""
                sprite.image(saved.key if saved.key else "BAR1A0")
            elif barrel is not None:
                barrel.key = ""
                barrel.image(saved.key if saved.key else "BAR1A0")
            Actor.SetActorHiddenInGame(obj, saved.hidden)
            if barrel is not None and barrel.exploded:
                PrimitiveComponent.SetCollisionEnabled(barrel.body, ECollisionEnabled.NoCollision)
        retained.append(obj)
    for obj in existing.values():
        Actor.K2_DestroyActor(obj)
    mode.objects = retained
    mode.enemies = [cast(DoomDemon, obj) for obj in retained if isinstance(obj, DoomDemon)]
    by_id: dict[int, Actor] = {thing_id(obj): obj for obj in retained if thing_id(obj) >= 0}
    # Python walks the objects and their saved states together (zip).
    for i, obj in enumerate(retained):
        saved = state.objects[i]
        projectile = cast(DoomProjectile, obj)
        if projectile is not None and not projectile.friendly:
            projectile.shooter = by_id.get(saved.owner_id)
    player = GameplayStatics.GetPlayerPawn(PlayerIndex=0)
    controller = cast(DoomController, GameplayStatics.GetPlayerController(PlayerIndex=0))
    Actor.K2_SetActorLocation(player, state.player, False, True)
    MovementComponent.StopMovementImmediately(as_(CharacterMovementComponent, cast(Character, player).CharacterMovement))
    Controller.SetControlRotation(controller, state.rotation)
    controller.yaw = state.rotation.yaw
    ps.has_last_xy = False  # Python's `mode.last_xy = None`
    rng._state = state.random_state
    mode.notice = f"LOADED SLOT {slot}"
    mode.notice_timer = 2.0
    geometry.refresh(mode, False, [])
    return True


def slot_label(slot: int) -> str:
    """A save slot's row of the menu: its map, skill and time (Python's reads the slot once, until it is written
    again)."""
    path = save_path(dataset.save_root(), slot)
    if not path or not GameplayStatics.DoesSaveGameExist(path, 0):
        return f"{slot}: EMPTY"
    state = cast(DoomSave, GameplayStatics.LoadGameFromSlot(path, 0))
    if state is None:
        return f"{slot}: EMPTY"
    return f"{slot}: {state.map} / SKILL {state.skill} / {int(state.elapsed)}s"


# -- menus -----------------------------------------------------------------------------------------------------


def setup_graphics(mode: DoomHangarMode) -> dict[int, str]:
    """Setup-menu rows whose choice shows as the data set's menu graphic: row index -> lump name."""
    choices: dict[int, str] = {
        0: EPISODE_GRAPHICS[mode.selected_episode - 1], 2: SKILL_GRAPHICS[mode.selected_skill - 1]
    }
    return {row: lump for row, lump in choices.items() if lump in mode.data.sprites}


def draw_graphic(hud: DoomHUD, mode: LevelRuntime, lump: str, x: float, y: float, scale: float) -> None:
    """A menu graphic at its own proportions, `scale` times its size in the 320-wide original."""
    info = mode.data.sprites[lump]
    width, height = info.width, info.height
    hud.image(mode, lump, x, y, width * scale, height * scale)


def menu_rows(mode: LevelRuntime) -> list[str]:
    if mode.menu == "setup":
        sim = cast(DoomHangarMode, mode)  # only the single-player menu has this screen
        e, m = sim.selected_episode, sim.selected_map
        return [
            f"EPISODE: {e}",
            f"MAP: {map_heading(f'E{e}M{m}')}",
            f"DIFFICULTY: {sim.selected_skill}",
            "START GAME",
        ]
    if mode.menu in ("save", "load"):
        return [slot_label(i) for i in range(6)]
    if mode.menu == "multiplayer":
        host = cast(DoomHangarMode, mode)  # only the single-player menu has this screen
        e, m = host.selected_episode, host.selected_map
        frags = str(host.host_fraglimit) if host.host_fraglimit else "NONE"
        return [
            f"GAME: {MATCH_NAMES[host.host_match]}",
            f"EPISODE: {e}",
            f"MAP: {map_heading(f'E{e}M{m}')}",
            "MONSTERS: " + ("ON" if host.host_monsters else "OFF"),
            f"FRAG LIMIT: {frags}",
            "TIME LIMIT: " + (f"{host.host_timelimit} MIN" if host.host_timelimit else "NONE"),
            "HOST GAME",
            "JOIN: " + host.join_address.upper() + ("_" if host.typing_address else ""),
        ]
    rows: list[str] = (
        ["RESUME"] if mode.networked else ["NEW GAME / SELECT MAP", "LOAD GAME", "SAVE GAME", "MULTIPLAYER", "RESUME"]
    )
    if lighting.supported():
        rows.append("LIGHTING: " + ("LIT" if lighting.active() else "CLASSIC"))
        rows.extend(lighting.slider_rows())
    if mode.networked:
        return [*rows, "LEAVE GAME", "QUIT"]
    return [*rows, "QUIT"]


def pressed(controller: DoomController, key: str) -> bool:
    """Whether a key of KEYS went down this frame (a function nested in `menu_input` in Python)."""
    return PlayerController.WasInputKeyJustPressed(controller, KEYS[key])


def menu_input(mode: LevelRuntime, controller: DoomController) -> None:
    if mode.menu == "ending":
        if pressed(controller, "Enter") or pressed(controller, "Escape"):
            enter_menu(mode)
        return
    if mode.menu == "multiplayer" and cast(DoomHangarMode, mode).typing_address:
        address_input(cast(DoomHangarMode, mode), controller)
        return
    rows = menu_rows(mode)
    if pressed(controller, "Up") or pressed(controller, "W"):
        mode.menu_row = (mode.menu_row - 1) % len(rows)
    if pressed(controller, "Down") or pressed(controller, "S"):
        mode.menu_row = (mode.menu_row + 1) % len(rows)
    delta = int(pressed(controller, "Right") or pressed(controller, "D")) - int(
        pressed(controller, "Left") or pressed(controller, "A")
    )
    # The single-player menus' screens change the simulation (a client's menu has only the main screen).
    sim = cast(DoomHangarMode, mode)
    if mode.menu == "setup" and delta and mode.menu_row < 3:
        # Python picks the field and its limit by the row and sets it by name (setattr).
        if mode.menu_row == 0:
            sim.selected_episode = (sim.selected_episode - 1 + delta) % 4 + 1
        elif mode.menu_row == 1:
            sim.selected_map = (sim.selected_map - 1 + delta) % 9 + 1
        else:
            sim.selected_skill = (sim.selected_skill - 1 + delta) % 5 + 1
    if mode.menu == "multiplayer" and delta and mode.menu_row < HOST_ROW:
        change_host(sim, mode.menu_row, delta)
    row = rows[mode.menu_row]
    if mode.menu == "main" and delta and row.startswith("LIGHTING"):
        lighting.toggle(mode)
        return
    slider = lighting.slider_key(row) if mode.menu == "main" else ""
    if bool(slider) and delta:
        lighting.adjust(mode, slider, delta)
        return
    if pressed(controller, "Escape"):
        if mode.menu != "main":
            enter_menu(mode)
        elif mode.started:
            leave_menu(mode)
        return
    if not pressed(controller, "Enter"):
        return
    if mode.networked and mode.menu == "main":
        if row == "RESUME":
            leave_menu(mode)
        elif row.startswith("LIGHTING"):
            lighting.toggle(mode)
        elif bool(slider) or row == lighting.RESET_ROW:
            lighting.reset(mode, slider)
        elif row == "LEAVE GAME":
            leave_game()
        else:
            KismetSystemLibrary.ExecuteConsoleCommand(Command="quit")
        return
    if mode.menu == "setup":
        if mode.menu_row == 3:
            load_level(sim, f"E{sim.selected_episode}M{sim.selected_map}", sim.selected_skill)
            save_game(sim, 0)
    elif mode.menu == "save":
        if mode.menu_row != 0 and save_game(sim, mode.menu_row):
            leave_menu(mode)
    elif mode.menu == "load":
        load_game(sim, mode.menu_row)
    elif mode.menu == "multiplayer":
        if mode.menu_row == HOST_ROW:
            start_server(host_choice(sim))
        elif mode.menu_row == JOIN_ROW:
            sim.typing_address = True
            mode.notice = "TYPE THE HOST'S ADDRESS, ENTER TO JOIN"
            mode.notice_timer = 10.0
    elif row == "NEW GAME / SELECT MAP":
        enter_menu(mode, "setup")
    elif row == "LOAD GAME":
        enter_menu(mode, "load")
    elif row == "SAVE GAME":
        enter_menu(mode, "save")
    elif row == "MULTIPLAYER":
        sim.typing_address = False
        enter_menu(mode, "multiplayer")
    elif row == "RESUME":
        if mode.started:
            leave_menu(mode)
    elif row.startswith("LIGHTING"):
        lighting.toggle(mode)
    elif bool(slider) or row == lighting.RESET_ROW:
        lighting.reset(mode, slider)  # Enter on a slider resets it, on the last row all of them
    else:
        mode.music.stop()
        KismetSystemLibrary.ExecuteConsoleCommand(Command="quit")


def draw_menu(hud: DoomHUD, mode: LevelRuntime, width: int, height: int) -> None:
    HUD.DrawRect(hud, KismetMathLibrary.MakeColor(0.04, 0.01, 0.01, 1.0), 0.0, 0.0, float(width), float(height))
    scale = min(width / 800, height / 600)
    x, y = width * 0.12, height * 0.25
    red, white = KismetMathLibrary.MakeColor(0.85, 0.15, 0.08, 1.0), KismetMathLibrary.MakeColor(1.0, 1.0, 1.0, 1.0)
    # Use the original title art, with the menu below it; the game data remains local.
    if "M_DOOM" in mode.data.sprites:
        hud.image(mode, "M_DOOM", width / 2 - 140 * scale, 22 * scale, 280 * scale, 120 * scale)
    else:
        HUD.DrawText(hud, "ULTIMATE DOOM", red, x, 40 * scale, Scale=3 * scale)
    if mode.menu == "ending":
        HUD.DrawText(hud, f"EPISODE {mode.marker[1]} COMPLETE", red, x, y, Scale=2 * scale)
        lump = EPISODE_GRAPHICS[int(mode.marker[1]) - 1]
        if lump in mode.data.sprites:
            draw_graphic(hud, mode, lump, x, y + 55 * scale, 2 * scale)
        HUD.DrawText(hud, "ENTER: RETURN TO MENU", white, x, y + 150 * scale, Scale=scale)
        return
    rows = menu_rows(mode)
    step, text = (48, 1.5) if len(rows) <= 6 else (34, 1.15)  # the lighting sliders add rows
    graphics: dict[int, str] = {}
    if mode.menu == "setup":  # Python's `setup_graphics(mode) if mode.menu == "setup" else {}`
        graphics = setup_graphics(cast(DoomHangarMode, mode))
    for i, row in enumerate(rows):
        colour = red if i == mode.menu_row else white
        if i in graphics:
            row = row.split(":")[0] + ":"
            draw_graphic(hud, mode, graphics[i], x + 150 * scale, y + i * step * scale - 2 * scale, 1.6 * scale)
        HUD.DrawText(hud, ("> " if i == mode.menu_row else "  ") + row, colour, x, y + i * step * scale,
                     Scale=text * scale)
        slider = lighting.slider_key(row) if mode.menu == "main" else ""
        if bool(slider):
            draw_thermometer(hud, mode, slider, x + 330 * scale, y + i * step * scale, scale, colour)
    HUD.DrawText(hud, "ARROWS: SELECT / CHANGE    ENTER: CONFIRM    ESC: BACK", white, x, height - 95 * scale,
                 Scale=scale)
    HUD.DrawText(hud, "IN GAME: ESC MENU   F5 QUICKSAVE   F9 QUICKLOAD   1-7 WEAPONS", white, x,
                 height - 65 * scale, Scale=scale)
    if mode.notice_timer > 0:
        HUD.DrawText(hud, mode.notice, white, x, height - 35 * scale, Scale=scale)


def draw_thermometer(
    hud: DoomHUD, mode: LevelRuntime, key: str, x: float, y: float, scale: float, colour: LinearColor
) -> None:
    """Doom's options-menu slider (M_THERM* graphics, a plain bar without them)."""
    index, count = lighting.slider_position(key)
    parts: list[str] = ["M_THERML", "M_THERMM", "M_THERMR", "M_THERMO"]
    if all(p in mode.data.sprites for p in parts):
        cell, height = 8 * 2 * scale, mode.data.sprites["M_THERML"].height * 2 * scale
        hud.image(mode, "M_THERML", x, y, cell, height)
        for i in range(8):
            hud.image(mode, "M_THERMM", x + cell * (i + 1), y, cell, height)
        hud.image(mode, "M_THERMR", x + cell * 9, y, cell, height)
        knob = cell * (1 + 8 * index / (count - 1))
        hud.image(mode, "M_THERMO", x + knob, y, cell, height)
        end = x + cell * 10
    else:
        length, end = 160 * scale, x + 160 * scale
        HUD.DrawRect(hud, KismetMathLibrary.MakeColor(0.25, 0.25, 0.25, 1.0), x, y + 8 * scale, length, 6 * scale)
        HUD.DrawRect(hud, colour, x + (length - 8 * scale) * index / (count - 1), y, 8 * scale, 22 * scale)
    HUD.DrawText(hud, lighting.slider_text(key), colour, end + 12 * scale, y, Scale=scale)


def current_ammo(ps: DoomPlayerState) -> int:
    """The ammo of the weapon in hand (Python reads it through the mode, which forwards to the player state)."""
    ammo = WEAPONS[ps.weapon].ammo
    return ps.ammo(ammo) if ammo else 0


def ammo_limit(backpack: bool, ammo: str) -> int:
    return AMMO_MAX[ammo] * (2 if backpack else 1)


def register_animation(mode: LevelRuntime, material: MaterialInstanceDynamic, key: str) -> None:
    for group in ANIMATIONS:
        if key in group.items:
            complete = True
            for frame in group.items:
                if frame not in mode.data.textures:
                    complete = False
            if complete:
                mode.animated_materials.append(AnimatedMaterial(material, group.items, group.items.index(key)))
                return


def set_switch(mode: LevelRuntime, index: int, repeat: bool) -> None:
    for button in mode.button_materials[index].items:
        replacement = ("SW2" if button.texture.startswith("SW1") else "SW1") + button.texture[3:]
        if replacement in mode.data.textures:
            MaterialInstanceDynamic.SetTextureParameterValue(button.material, "DoomTexture", mode.texture(replacement))
    mode.switches.add(index)
    if repeat:
        mode.switch_timers[index] = 1.0


def tick_materials(mode: LevelRuntime, dt: float, local: bool = False) -> None:
    """Animate textures and scrolling walls; `local` (a client) leaves the switches to the server's state."""
    frame = int(mode.elapsed / (8 / 35))
    if frame != mode.animation_frame:
        mode.animation_frame = frame
        for animated in mode.animated_materials:
            MaterialInstanceDynamic.SetTextureParameterValue(
                animated.material,
                "DoomTexture",
                mode.texture(animated.frames[(frame + animated.phase) % len(animated.frames)]),
            )
    for scroll in mode.scroll_materials.values():
        MaterialInstanceDynamic.SetScalarParameterValue(
            scroll.material, "DoomScrollX", (mode.elapsed * 35 / scroll.width) % 1
        )
    if local:
        return
    for index in list(mode.switch_timers):
        mode.switch_timers[index] -= dt
        if mode.switch_timers[index] <= 0:
            for button in mode.button_materials[index].items:
                MaterialInstanceDynamic.SetTextureParameterValue(
                    button.material, "DoomTexture", mode.texture(button.texture)
                )
            mode.switch_timers.pop(index)
            mode.switches.discard(index)
