"""Local Ultimate Doom campaign rules and inventory."""

from doom import dataset
from doom.data import AmmoPickup, DoomSave, MatchRules, MonsterInfo, MonsterKind, StrList, WeaponInfo

# Episode and skill names are the data set's own menu graphics (lump names); without them, numbers.
EPISODE_GRAPHICS: list[str] = ["M_EPI1", "M_EPI2", "M_EPI3", "M_EPI4"]
SKILL_GRAPHICS: list[str] = ["M_JKILL", "M_ROUGH", "M_HURT", "M_ULTRA", "M_NMARE"]
E4_MUSIC: list[str] = ["E3M4", "E3M2", "E3M3", "E1M5", "E2M7", "E2M4", "E2M6", "E2M5", "E1M9"]
WEAPONS: dict[str, WeaponInfo] = {
    "fist": WeaponInfo(idle="PUNGA0", ammo="", cost=0, sound="DSPUNCH", length=128, pellets=1),
    "chainsaw": WeaponInfo(idle="SAWGC0", ammo="", cost=0, sound="DSSAWFUL", length=128, pellets=1),
    "pistol": WeaponInfo(idle="PISGA0", ammo="bullets", cost=1, sound="DSPISTOL", length=6000, pellets=1),
    "shotgun": WeaponInfo(idle="SHTGA0", ammo="shells", cost=1, sound="DSSHOTGN", length=6000, pellets=7),
    "chaingun": WeaponInfo(idle="CHGGA0", ammo="bullets", cost=1, sound="DSPISTOL", length=6000, pellets=1),
    "rocket": WeaponInfo(
        idle="MISGA0",
        ammo="rockets",
        cost=1,
        sound="DSRLAUNC",
        projectile="MISLA1",
        speed=700,
        damage=20,
        radius=128,
    ),
    "plasma": WeaponInfo(
        idle="PLSGA0",
        ammo="cells",
        cost=1,
        sound="DSPLASMA",
        projectile="PLSSA0",
        speed=875,
        damage=5,
        radius=0,
    ),
    "bfg": WeaponInfo(
        idle="BFGGA0",
        ammo="cells",
        cost=40,
        sound="DSBFG",
        projectile="BFS1A0",
        speed=875,
        damage=100,
        radius=0,
    ),
}
WEAPON_PICKUPS: dict[int, str] = {
    2001: "shotgun",
    2002: "chaingun",
    2003: "rocket",
    2004: "plasma",
    2005: "chainsaw",
    2006: "bfg",
}
AMMO_PICKUPS: dict[int, AmmoPickup] = {
    2007: ("bullets", 10),
    2048: ("bullets", 50),
    2008: ("shells", 4),
    2049: ("shells", 20),
    2010: ("rockets", 1),
    2046: ("rockets", 5),
    2047: ("cells", 20),
    17: ("cells", 100),
}
KEY_PICKUPS: dict[int, str] = {5: "blue", 40: "blue", 6: "yellow", 39: "yellow", 13: "red", 38: "red"}
AMMO_MAX: dict[str, int] = {"bullets": 200, "shells": 50, "rockets": 50, "cells": 300}
MONSTERS: dict[int, MonsterKind] = {
    3004: ("POSS", 20, "DSPISTOL"),
    9: ("SPOS", 30, "DSSHOTGN"),
    3001: ("TROO", 60, "DSFIRSHT"),
    3002: ("SARG", 150, "DSSGTATK"),
    58: ("SARG", 150, "DSSGTATK"),
    3005: ("HEAD", 400, "DSFIRSHT"),
    3006: ("SKUL", 100, "DSSKLATK"),
    3003: ("BOSS", 1000, "DSFIRSHT"),
    16: ("CYBR", 4000, "DSRLAUNC"),
    7: ("SPID", 3000, "DSSHOTGN"),
}

# Skull charge and the cacodemon bite run through the missile state, so their meleestate is empty.
MONSTER_INFO: dict[int, MonsterInfo] = {
    3004: MonsterInfo(8, 4, 20, 200, 8, False, True),
    9: MonsterInfo(8, 3, 20, 170, 8, False, True),
    3001: MonsterInfo(8, 3, 20, 200, 8, True, True),
    3002: MonsterInfo(10, 2, 30, 180, 8, True, False),
    58: MonsterInfo(10, 2, 30, 180, 8, True, False),
    3005: MonsterInfo(8, 3, 31, 128, 8, False, True),
    3006: MonsterInfo(8, 6, 16, 256, 8, False, True),
    3003: MonsterInfo(8, 3, 24, 50, 8, True, True),
    16: MonsterInfo(16, 3, 40, 20, 8, False, True),
    7: MonsterInfo(12, 3, 128, 40, 8, False, True),
}

# Doom mobjinfo heights (map units): what must fit between a sector's floor and ceiling.
MONSTER_HEIGHT: dict[int, int] = {
    3004: 56, 9: 56, 3001: 56, 3002: 56, 58: 56, 3005: 56, 3006: 56, 3003: 64, 16: 110, 7: 100
}
MARINE_HEIGHT = 56
BARREL_HEIGHT = 42
ITEM_HEIGHT = 16
# Ceiling specials that crush (Doom's crushAndRaise, fastCrushAndRaise, silentCrushAndRaise, lowerAndCrush),
# and those that slow to 1/8 speed while they squeeze something (the fast ones do not).
CRUSHERS: set[int] = {6, 25, 44, 49, 72, 73, 77, 141}
SLOWING_CRUSHERS: set[int] = {25, 44, 49, 72, 73, 141}

DEATH_FRAMES: dict[str, str] = {
    "POSS": "HIJKL",
    "SPOS": "HIJKL",
    "TROO": "IJKLM",
    "SARG": "IJKLMN",
    "HEAD": "GHIJKL",
    "SKUL": "FGHIJK",
    "BOSS": "IJKLMNO",
    "CYBR": "HIJKLMNOP",
    "SPID": "JKLMNOPQRS",
}
THING_SPRITES: dict[int, str] = {
    5: "BKEYA0",
    6: "YKEYA0",
    13: "RKEYA0",
    38: "RSKUA0",
    39: "YSKUA0",
    40: "BSKUA0",
    8: "BPAKA0",
    2010: "ROCKA0",
    17: "CELPA0",
    2004: "PLASA0",
    2006: "BFUGA0",
    2047: "CELLA0",
    2013: "SOULA0",
    2022: "PINVA0",
    2024: "PINSA0",
    2025: "SUITA0",
    2026: "PMAPA0",
    2045: "PVISA0",
    10: "PLAYW0",
    12: "PLAYW0",
    15: "PLAYN0",
    18: "POSSL0",
    19: "SPOSL0",
    20: "TROOM0",
    21: "SARGN0",
    22: "HEADL0",
    23: "SKULK0",
    25: "POL1A0",
    26: "POL6A0",
    27: "POL4A0",
    28: "POL2A0",
    29: "POL3A0",
    30: "COL1A0",
    31: "COL2A0",
    32: "COL3A0",
    33: "COL4A0",
    34: "CANDA0",
    36: "COL5A0",
    37: "COL6A0",
    41: "CEYEA0",
    42: "FSKUA0",
    43: "TRE1A0",
    44: "TBLUA0",
    45: "TGRNA0",
    46: "TREDA0",
    47: "SMITA0",
    49: "GOR1A0",
    50: "GOR2A0",
    51: "GOR3A0",
    52: "GOR4A0",
    53: "GOR5A0",
    54: "TRE2A0",
    55: "SMBTA0",
    56: "SMGTA0",
    57: "SMRTA0",
    59: "GOR2A0",
    60: "GOR4A0",
    61: "GOR3A0",
    62: "GOR5A0",
    63: "GOR1A0",
    70: "FCANA0",
}
COUNT_ITEMS: set[int] = {2014, 2015, 2018, 2019, 2013, 2022, 2023, 2024, 2025, 2026, 2045}
ANIMATIONS: list[StrList] = [
    StrList(["NUKAGE1", "NUKAGE2", "NUKAGE3"]),
    StrList(["FWATER1", "FWATER2", "FWATER3", "FWATER4"]),
    StrList(["SWATER1", "SWATER2", "SWATER3", "SWATER4"]),
    StrList(["LAVA1", "LAVA2", "LAVA3", "LAVA4"]),
    StrList(["BLOOD1", "BLOOD2", "BLOOD3"]),
    StrList([
        "FIREWALA", "FIREWALB", "FIREWALC", "FIREWALD", "FIREWALE", "FIREWALF",
        "FIREWALG", "FIREWALH", "FIREWALI", "FIREWALJ", "FIREWALK", "FIREWALL",
    ]),
    StrList(["FIREBLU1", "FIREBLU2"]),
    StrList(["FIREMAG1", "FIREMAG2", "FIREMAG3"]),
    StrList(["FIRELAVA", "FIRELAV2", "FIRELAV3"]),
    StrList(["GSTFONT1", "GSTFONT2", "GSTFONT3"]),
]
# Doom key-locked manual doors (card and skull keys share a colour).
LOCKS: dict[int, str] = {
    26: "blue",
    27: "yellow",
    28: "red",
    32: "blue",
    33: "red",
    34: "yellow",
    99: "blue",
    133: "blue",
    134: "red",
    135: "red",
    136: "yellow",
    137: "yellow",
}
MANUAL_DOORS: set[int] = {1, 26, 27, 28, 31, 32, 33, 34, 117, 118}
EXIT_SPECIALS: set[int] = {11, 51, 52, 124}
SECRET_EXITS: set[int] = {51, 124}


def map_title(marker: str) -> str:
    """The map's title from the data set, else its marker (E1M1)."""
    title = dataset.manifest().map_names.get(marker, "")
    return title if title else marker


def map_heading(marker: str) -> str:
    """`E1M1: TITLE`, or just the marker when the data set names no title."""
    title = map_title(marker)
    return marker if title == marker else f"{marker}: {title}"


def music_name(marker: str) -> str:
    return "D_" + (E4_MUSIC[int(marker[3]) - 1] if marker[1] == "4" else marker) + ".mid"


COOP: MatchRules = MatchRules(
    "coop", weapons_stay=True, carry_inventory=True, count_frags=False, cheats=True, stay_clips=2
)
DEATHMATCH: MatchRules = MatchRules(
    "deathmatch",
    weapons_stay=True,
    carry_inventory=False,
    count_frags=True,
    cheats=False,
    stay_clips=5,
    random_spawns=True,
)
ALTDEATH: MatchRules = MatchRules(
    "altdeath",
    weapons_stay=False,
    carry_inventory=False,
    count_frags=True,
    cheats=False,
    stay_clips=2,
    random_spawns=True,
    item_respawn=True,
)
MATCH_RULES: dict[str, MatchRules] = {"coop": COOP, "deathmatch": DEATHMATCH, "altdeath": ALTDEATH}
ITEM_RESPAWN_SECONDS = 30.0  # altdeath: how long a taken item stays away
NO_RESPAWN_ITEMS: list[int] = [2022, 2024]  # invulnerability and invisibility never come back
MAX_DEATHMATCH_STARTS = 10  # Doom keeps the first ten deathmatch starts of a map
SPAWN_TRIES = 20  # random deathmatch starts tried for a free one


def par_time(marker: str) -> int:
    """Seconds of par for a map, from the data set (the intermission shows it next to the time); 0 when
    the data set sets none."""
    par = dataset.manifest().par_times.get(marker, 0)
    return par if par > 0 else 0


def next_map(marker: str, secret: bool = False) -> str:
    """The map after `marker`; "" after the last one of an episode."""
    episode = int(marker[1])
    level = int(marker[3])
    if secret:
        return f"E{episode}M9"
    if level == 8:
        return ""
    if level == 9:
        after: list[int] = [4, 6, 7, 3]
        return f"E{episode}M{after[episode - 1]}"
    return f"E{episode}M{level + 1}"


def skill_flag(skill: int) -> int:
    return 1 if skill <= 2 else 2 if skill == 3 else 4


# Saves. Python writes a slot as JSON to <save_root>/saves/slot-<n>.json and raises when something is wrong; a
# Blueprint can write no file of its own (the JSON plugin would keep the project from packaging without C++), so a
# slot is an engine SaveGame object (data.DoomSave) that the engine stores in Saved/SaveGames, and these functions
# return what went wrong as text ("" when nothing did) where Python raises.


def save_path(folder: str, slot: int) -> str:
    """The slot's name for SaveGameToSlot ("" for a slot that does not exist)."""
    if not 0 <= slot <= 5:
        return ""
    return folder + "-slot-" + str(slot)


def write_save(folder: str, slot: int, state: DoomSave) -> str:
    """Store a snapshot in a slot. Python writes a temporary file and renames it over the slot's; the engine
    writes the slot's file in place."""
    path = save_path(folder, slot)
    if not path:
        return "Invalid save slot"
    state.version = 1
    if not GameplayStatics.SaveGameToSlot(state, path, 0):
        return "could not write " + path
    return ""


def read_save(folder: str, slot: int, source_sha256: str) -> tuple[DoomSave, str]:
    """The snapshot in a slot, refused when it was made for other game data, a map or a skill that does not
    exist."""
    path = save_path(folder, slot)
    if not path:
        return None, "Invalid save slot"
    if not GameplayStatics.DoesSaveGameExist(path, 0):
        return None, "no save in " + path  # Python's is the OSError of the missing file
    state = cast(DoomSave, GameplayStatics.LoadGameFromSlot(path, 0))
    if state is None:
        return None, "Invalid save data: expected an object"
    if state.version != 1 or state.source_sha256 != source_sha256:
        return None, "Save belongs to another game data version"
    # Python's list of the maps is a comprehension with two `for`s.
    maps: list[str] = []
    for e in range(1, 5):
        for m in range(1, 10):
            maps.append(f"E{e}M{m}")
    if state.map not in maps:
        return None, "Invalid saved map"
    if state.skill not in range(1, 6):
        return None, "Invalid saved difficulty"
    return state, ""
