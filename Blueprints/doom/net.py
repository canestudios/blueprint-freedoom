"""Co-op networking helpers: who runs the simulation, how actors replicate, who the players are.

The listen server (or the standalone game) owns the simulation; clients only render what replicates.
"""

from doom.data import HostOptions
from doom.player import DoomMarine
from doom.rules import MATCH_RULES
from doom.state import DoomPlayerState

MAX_PLAYERS = 4  # Doom player starts 1-4
NET_FREQUENCY = 35.0  # updates per second of the replicated gameplay actors (one Doom tic)
CULL_DISTANCE_SQUARED = 1.0e12  # the whole map is relevant to every player
_marines: list[DoomMarine] = []
_players: list[DoomPlayerState] = []
_marines_ready: Global[bool] = False
_players_ready: Global[bool] = False


def networked() -> bool:
    """True in a listen server or a client; False in the plain standalone game."""
    return not KismetSystemLibrary.IsStandalone()


def is_client() -> bool:
    """True on a remote client (no game mode, no simulation)."""
    return not KismetSystemLibrary.IsServer()


def replicate(actor: Actor, movement: bool = False) -> None:
    """Replicate a freshly spawned gameplay actor to every client, wherever they are on the map.

    Per-instance equivalents of the class's net options, as the Python game sets them.
    """
    Actor.SetReplicates(actor, True)
    Actor.SetReplicateMovement(actor, movement)
    actor.bAlwaysRelevant = True
    Actor.SetNetUpdateFrequency(actor, NET_FREQUENCY)
    Actor.SetNetCullDistanceSquared(actor, CULL_DISTANCE_SQUARED)


def invalidate() -> None:
    """Forget the cached player lists (the game mode does at the start of every frame)."""
    _marines_ready = False
    _players_ready = False


def marines() -> list[DoomMarine]:
    """Every marine of this world, in start order (what the simulation targets)."""
    if not _marines_ready:
        _marines.clear()
        for actor in GameplayStatics.GetAllActorsOfClass(ActorClass=DoomMarine):
            marine = cast(DoomMarine, actor)
            if valid(marine):
                at = len(_marines)
                order = marine.start_index()
                while at > 0 and _marines[at - 1].start_index() > order:
                    at -= 1
                _marines.insert(at, marine)
        _marines_ready = True
    return _marines


def players() -> list[DoomPlayerState]:
    """Every DoomPlayerState of this world, in start order."""
    if not _players_ready:
        _players.clear()
        for actor in GameplayStatics.GetAllActorsOfClass(ActorClass=DoomPlayerState):
            ps = cast(DoomPlayerState, actor)
            # A player who left stays around as an inactive state without a controller (on the server).
            if valid(ps) and not (Actor.HasAuthority(ps) and ps.player_controller() is None):
                at = len(_players)
                while at > 0 and _players[at - 1].start_index > ps.start_index:
                    at -= 1
                _players.insert(at, ps)
        _players_ready = True
    return _players


# -- the host's options -----------------------------------------------------------------------------------
# The host travels to the map with its options in the URL (`?listen?match=deathmatch?fraglimit=10`), from the
# multiplayer menu; the game mode reads them back from there. A URL works in every build: a Shipping game ignores a
# map URL on its command line, but not one it travels to.


def game_options() -> str:
    """The options of the URL the game travelled to (the game mode's), e.g. `?listen?match=altdeath`."""
    game_mode = GameplayStatics.GetGameMode()
    if game_mode is None:
        return ""
    return as_(str, game_mode.OptionsString)


def option(options: str, key: str) -> str:
    """One option of a URL's options, "" when it is not there."""
    return GameplayStatics.ParseOption(options, key)


def _number(text: str, integral: bool, default: float, key: str) -> float:
    """The option as a number (`integral`: Python's `int`, else `float`), at least 0; the default when there is
    none, and the default with a warning when it is not a number."""
    if not text:
        return max(0.0, default)
    digits = text[1:] if text.startswith("-") else text
    if not (digits.isdigit() or (not integral and digits.replace(".", "", 1).isdigit())):
        KismetSystemLibrary.PrintString(InString=f"Doom: the {key} option is not a number: ignored", bPrintToScreen=False)
        return default
    return max(0.0, float(text))


def host_options(options: str) -> HostOptions:
    """The host's options from a URL's options: match, fraglimit, timelimit (minutes), monsters and map.

    Monsters default to off in deathmatch and altdeath (how people play) and to on in co-op.
    """
    match = option(options, "match").strip().lower() or "coop"
    if match not in MATCH_RULES:
        KismetSystemLibrary.PrintString(
            InString=f"Doom: unknown match {match} (coop, deathmatch, altdeath): co-op", bPrintToScreen=False
        )
        match = "coop"
    monsters = option(options, "monsters").strip().lower()
    return HostOptions(
        match,
        int(_number(option(options, "fraglimit"), True, 0.0, "fraglimit")),
        _number(option(options, "timelimit"), False, 0.0, "timelimit"),
        (monsters not in ("0", "false", "no", "off")) if monsters else match == "coop",
        option(options, "map").strip().upper() or "E1M1",
    )


def travel_options(options: HostOptions) -> str:
    """The URL options a listen server travels with, which `host_options` reads back."""
    monsters = 1 if options.monsters else 0
    return (
        f"listen?match={options.match}?fraglimit={options.fraglimit}?timelimit={time_option(options.timelimit)}"
        f"?monsters={monsters}?map={options.map}"
    )


def time_option(minutes: float) -> str:
    """Minutes as Python's `{:g}` writes them here: whole minutes without a fraction."""
    if minutes == float(int(minutes)):
        return str(int(minutes))
    return str(minutes)
