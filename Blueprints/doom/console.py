"""Local Doom command console; explicit commands only, never Python/UE eval."""

from doom import campaign
from doom.common import xy
from doom.data import BeholdPower
from doom.hud import DoomHUD
from doom.mode import DoomHangarMode
from doom.player import DoomController
from doom.rules import music_name
from doom.state import INVISIBILITY, INVULNERABILITY, LIGHT_VISOR, SUIT, DoomPlayerState

# The character each key types. Python makes the keys from their names (`ue.Key(key_name=...)`): a Blueprint
# cannot, so each key is a literal of its own name.
CHAR_KEYS: dict[str, Key] = {
    "a": "A", "b": "B", "c": "C", "d": "D", "e": "E", "f": "F", "g": "G", "h": "H", "i": "I", "j": "J", "k": "K",
    "l": "L", "m": "M", "n": "N", "o": "O", "p": "P", "q": "Q", "r": "R", "s": "S", "t": "T", "u": "U", "v": "V",
    "w": "W", "x": "X", "y": "Y", "z": "Z",
    "0": "Zero", "1": "One", "2": "Two", "3": "Three", "4": "Four", "5": "Five", "6": "Six", "7": "Seven",
    "8": "Eight", "9": "Nine",
}
CONTROL_KEYS: dict[str, Key] = {
    "F1": "F1", "Escape": "Escape", "Enter": "Enter", "BackSpace": "BackSpace", "SpaceBar": "SpaceBar", "Up": "Up",
    "Down": "Down",
}


def initialize(mode: DoomHangarMode) -> None:
    mode.console_text = ""
    mode.console_lines = ["DOOM CONSOLE - F1 / ESC TO CLOSE - HELP FOR COMMANDS"]
    mode.console_history = []
    mode.console_history_index = 0


HELP = "IDDQD IDFA IDKFA IDCLEVxy IDCLIP IDBEHOLDx (V S I R A L) IDCHOPPERS | IDMYPOS IDDT IDMUSxy CLEAR HELP"
BEHOLD_POWERS: dict[str, BeholdPower] = {
    "v": BeholdPower(INVULNERABILITY, 30.0, "INVULNERABILITY"),
    "i": BeholdPower(INVISIBILITY, 60.0, "INVISIBILITY"),
    "r": BeholdPower(SUIT, 60.0, "RADIATION SUIT"),
    "l": BeholdPower(LIGHT_VISOR, 120.0, "LIGHT AMPLIFICATION"),
}
LOCAL_CHEATS: list[str] = ["idmypos", "iddt", "idmus"]  # what a machine does for itself: nothing here needs the server
ALL_WEAPONS: list[str] = ["fist", "chainsaw", "pistol", "shotgun", "chaingun", "rocket", "plasma", "bfg"]


def on_off(value: bool) -> str:
    return "ON" if value else "OFF"


def execute(mode: DoomHangarMode, text: str, controller: DoomController = None) -> str:
    """Run a console line on this machine. The cheats that change a marine run on the server for the player
    that typed them: here when this machine has authority; in a network game a client sends the line to the
    server (not ported yet). Position, automap and music commands are local to each machine."""
    command = "".join(text.strip().lower().split())
    if command == "help":
        return HELP
    if command == "clear":
        mode.console_lines = []
        return ""
    if command == "idmypos":
        return where_am_i(mode)
    if command == "iddt":
        mode.automap_level = (mode.automap_level + 1) % 3
        return str(
            ("MAP AS IT IS", "MAP SHOWS EVERY LINE", "MAP SHOWS EVERY LINE AND THING")[mode.automap_level]
        )
    if command.startswith("idmus"):
        return change_music(mode, command[5:])
    if Actor.HasAuthority(mode):
        ps = mode.primary()
        if ps is None:
            return "NO PLAYER"
        result = apply(mode, ps, command, True)
        if command.startswith("idclev") and result.startswith("WARPED"):
            mode.menu = "console"
        return result
    if controller is None or not command.startswith("id"):
        return "UNKNOWN COMMAND - TYPE HELP"
    # A client sends the cheat to the server (`controller.to_server_cheat`), which answers through the
    # controller's `owner_console`: the network game is not ported yet.
    return ""


def where_am_i(mode: DoomHangarMode) -> str:
    player = GameplayStatics.GetPlayerPawn(PlayerIndex=0)
    controller = GameplayStatics.GetPlayerController(PlayerIndex=0)
    if player is None or controller is None:
        return "NO PLAYER"
    x, y = xy(player)
    angle = -Controller.GetControlRotation(controller).yaw % 360
    return f"ANG={angle:.0f} X={x:.0f} Y={y:.0f}"


def change_music(mode: DoomHangarMode, digits: str) -> str:
    if len(digits) != 2 or not digits.isdigit() or digits[0] not in "1234" or digits[1] == "0":
        return "USAGE: IDMUSxy (EPISODE, MAP)"
    marker = f"E{digits[0]}M{digits[1]}"
    mode.music.play(music_name(marker))
    return f"CHANGING MUSIC TO {marker}"


def apply(mode: DoomHangarMode, ps: DoomPlayerState, command: str, host: bool = False) -> str:
    """The cheats that change a marine, on the server. `ps` is the player that typed `command`; `host`
    is True for the host (and the single player), who alone may change the map."""
    if not command.startswith("id"):
        return "UNKNOWN COMMAND - TYPE HELP"
    if mode.networked and not mode.match().cheats:
        return "CHEATS ARE OFF IN THIS GAME"
    if ps.dead or mode.won:
        return "CHEATS REQUIRE A LIVE LEVEL"
    if command == "iddqd":
        ps.god_mode = not ps.god_mode
        if ps.god_mode:
            ps.health = max(ps.health, 100)
        return "GOD MODE ON" if ps.god_mode else "GOD MODE OFF"
    if command in ("idfa", "idkfa"):
        ps.armor, ps.armor_type = 200, 2
        ps.weapons.update(ALL_WEAPONS)
        for ammo in ("bullets", "shells", "rockets", "cells"):
            ps.set_ammo(ammo, campaign.ammo_limit(ps.backpack, ammo))  # Python: setattr(ps, ammo, ...)
        if command == "idkfa":
            ps.keys.update(("blue", "yellow", "red"))
            ps.key_kinds.update(blue=5, yellow=6, red=13)
        return "FULL ARSENAL" + (" AND KEYS" if command == "idkfa" else "")
    if command == "idclip":
        ps.noclip = not ps.noclip
        return "NOCLIP " + on_off(ps.noclip)
    if command == "idchoppers":
        ps.weapons.add("chainsaw")
        return "CHAINSAW"
    if command.startswith("idbehold"):
        return behold(ps, command[8:])
    if command.startswith("idclev"):
        if not host:
            return "ONLY THE HOST CAN CHANGE THE MAP"
        digits = command[6:]
        if len(digits) != 2 or not digits.isdigit():
            return "USAGE: IDCLEVxy (EPISODE, MAP)"
        marker = f"E{digits[0]}M{digits[1]}"
        if marker not in mode.maps:
            return "INVALID MAP"
        campaign.load_level(mode, marker, mode.skill)
        return f"WARPED TO {marker}"
    return "UNKNOWN COMMAND - TYPE HELP"


def behold(ps: DoomPlayerState, option: str) -> str:
    """IDBEHOLDx: toggle a power (V invulnerable, S berserk, I invisible, R suit, A map, L light amp)."""
    if option in BEHOLD_POWERS:
        field, seconds, name = BEHOLD_POWERS[option]
        on = ps.power(field) <= 0
        ps.set_power(field, seconds if on else 0.0)
        return f"{name} {on_off(on)}"
    if option == "s":
        ps.berserk = not ps.berserk
        if ps.berserk:
            ps.weapon = "fist"
        return "BERSERK " + on_off(ps.berserk)
    if option == "a":
        ps.all_map = not ps.all_map
        return "ALL MAP " + on_off(ps.all_map)
    return "INVULNERABILITY, BERSERK, INVISIBILITY, RADSUIT, ALLMAP, LIGHT: IDBEHOLD + V S I R A L"


def pressed(controller: DoomController, key: Key) -> bool:
    """`controller.was_input_key_just_pressed`, which Python binds to the name `pressed`."""
    return PlayerController.WasInputKeyJustPressed(controller, key)


def input_tick(mode: DoomHangarMode, controller: DoomController) -> None:
    if pressed(controller, CONTROL_KEYS["F1"]) or pressed(controller, CONTROL_KEYS["Escape"]):
        mode.menu = ""
        return
    if pressed(controller, CONTROL_KEYS["Enter"]):
        text = mode.console_text.strip()
        if text:
            mode.console_lines.append("> " + text)
            mode.console_history.append(text)
            mode.console_history = mode.console_history[-32:]
            result = execute(mode, text, controller)
            if result:
                mode.console_lines.append(result)
            mode.console_lines = mode.console_lines[-12:]
        mode.console_text = ""
        mode.console_history_index = len(mode.console_history)
        return
    if pressed(controller, CONTROL_KEYS["Up"]) or pressed(controller, CONTROL_KEYS["Down"]):
        step = -1 if pressed(controller, CONTROL_KEYS["Up"]) else 1
        mode.console_history_index = max(0, min(len(mode.console_history), mode.console_history_index + step))
        mode.console_text = (
            mode.console_history[mode.console_history_index]
            if mode.console_history_index < len(mode.console_history)
            else ""
        )
        return
    if pressed(controller, CONTROL_KEYS["BackSpace"]):
        mode.console_text = mode.console_text[:-1]
    if pressed(controller, CONTROL_KEYS["SpaceBar"]):
        mode.console_text = (mode.console_text + " ")[:80]
    for character, key in CHAR_KEYS.items():
        if pressed(controller, key):
            mode.console_text = (mode.console_text + character)[:80]


def draw(hud: DoomHUD, mode: DoomHangarMode, width: int, height: int) -> None:
    scale = max(0.75, min(width / 960, height / 720))
    line_height = 22 * scale
    panel_height = min(height * 0.65, line_height * 15)
    HUD.DrawRect(hud, KismetMathLibrary.MakeColor(0.015, 0.015, 0.015, 0.94), 0.0, 0.0, float(width), panel_height)
    color = KismetMathLibrary.MakeColor(0.85, 0.9, 0.75, 1.0)
    visible = max(1, int(panel_height / line_height) - 2)
    for index, text in enumerate(mode.console_lines[-visible:]):
        HUD.DrawText(hud, text, color, 14 * scale, (index + 0.5) * line_height, Scale=scale)
    HUD.DrawText(hud, "> " + mode.console_text + "_", color, 14 * scale, panel_height - line_height, Scale=scale)
