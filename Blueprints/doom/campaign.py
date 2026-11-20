"""Campaign flow: level changes, the animated and switch textures."""

from doom.data import AnimatedMaterial, Inventory
from doom.level import LevelRuntime
from doom.mode import DoomHangarMode
from doom.player import DoomController
from doom.rules import AMMO_MAX, ANIMATIONS, map_heading, music_name, next_map
from doom.state import DoomPlayerState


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


def ammo_limit(backpack: bool, ammo: str) -> int:
    return AMMO_MAX[ammo] * (2 if backpack else 1)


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


def enter_menu(mode: DoomHangarMode, screen: str = "main") -> None:
    mode.menu = screen
    mode.menu_row = 1 if screen == "save" else 0
    if mode.networked:
        return  # a network game cannot be paused
    freeze(GameplayStatics.GetPlayerPawn(PlayerIndex=0), False, False)
    for enemy in mode.enemies:
        if valid(enemy):
            freeze(enemy, False, False)


def leave_menu(mode: DoomHangarMode) -> None:
    mode.menu = ""
    if mode.networked:
        return
    primary = mode.primary()
    if primary is not None and not primary.dead:
        freeze(GameplayStatics.GetPlayerPawn(PlayerIndex=0), True, False)
    for enemy in mode.enemies:
        if valid(enemy) and not enemy.dead:
            freeze(enemy, True, enemy.type_id in (3005, 3006))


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


def load_level(mode: DoomHangarMode, marker: str, skill: int, carry: Inventory) -> None:
    """Start a map. `carry` is the single player's inventory (its `kept` flag false for a fresh start)."""
    if marker not in mode.maps or skill < 1 or skill > 5:
        return
    mode.music.stop()
    mode.clear_level()
    mode.marker = marker
    mode.skill = skill
    mode.level_serial += 1
    mode.load_data(marker)
    mode.build()
    mode.restart()
    if carry.kept:
        primary = mode.primary()
        if primary is not None:
            apply_inventory(primary, carry)
    mode.menu = ""
    mode.started = True
    mode.finished_episode = False
    mode.secret_exit = False
    mode.notice = map_heading(marker).upper()
    mode.notice_timer = 3.0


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
    marker = next_map(mode.marker, mode.secret_exit)
    if marker == "":
        mode.finished_episode = True
        mode.music.play(ending_music(mode.marker))
        mode.menu = "ending"
        return
    primary = mode.primary()
    carried = Inventory()
    if primary is not None:
        carried = inventory(primary)
    load_level(mode, marker, mode.skill, carried)


def menu_input(mode: DoomHangarMode, controller: DoomController) -> None:
    """The title screen and the pause: Enter starts or resumes (the Python game's full menus are not
    ported yet)."""
    if PlayerController.WasInputKeyJustPressed(controller, "Enter"):
        if mode.menu == "ending":
            load_level(mode, "E" + str(int(mode.marker[1]) % 4 + 1) + "M1", mode.skill, Inventory())
            return
        if not mode.started:
            mode.started = True
            mode.music.play(music_name(mode.marker))
        leave_menu(mode)
    elif PlayerController.WasInputKeyJustPressed(controller, "Escape") and mode.started and mode.menu != "ending":
        leave_menu(mode)
