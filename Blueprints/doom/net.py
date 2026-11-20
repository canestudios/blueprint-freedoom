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
# The host's options, by their environment names. Python reads the environment, which a Blueprint cannot: here
# they are the `key=value` options of the host's map URL (`?listen?match=deathmatch`), which the engine's game
# mode is given and passes to `apply_args`.
_options: dict[str, str] = {}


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

OPTION_ENV: dict[str, str] = {
    "match": "DOOM_MATCH",
    "fraglimit": "DOOM_FRAGLIMIT",
    "timelimit": "DOOM_TIMELIMIT",
    "monsters": "DOOM_MONSTERS",
    "map": "DOOM_MAP",
}


def apply_args(args: list[str]) -> None:
    """Take `key=value` (or `--key=value`) host arguments into the options they are read from."""
    for arg in args:
        while arg.startswith("-"):  # Python's arg.lstrip("-")
            arg = arg[1:]
        at = arg.find("=")  # Python's partition("="): no "=" gives no value
        key = arg[:at] if at >= 0 else arg
        value = arg[at + 1:] if at >= 0 else ""
        if key.lower() in OPTION_ENV and value:
            _options[OPTION_ENV[key.lower()]] = value


def option(name: str) -> str:
    """One of the host's options, by its environment name (Python's `os.environ.get(name, "")`)."""
    return _options.get(name, "")


def _number(name: str, integral: bool, default: float) -> float:
    """The option as a number (`integral`: Python's `int`, else `float`), at least 0; the default when there is
    none, and the default with a warning when it is not a number."""
    text = option(name)
    if not text:
        return max(0.0, default)
    digits = text[1:] if text.startswith("-") else text
    if not (digits.isdigit() or (not integral and digits.replace(".", "", 1).isdigit())):
        KismetSystemLibrary.PrintString(InString=f"Doom: {name} is not a number: ignored", bPrintToScreen=False)
        return default
    return max(0.0, float(text))


def host_options() -> HostOptions:
    """The host's options DOOM_MATCH, DOOM_FRAGLIMIT, DOOM_TIMELIMIT, DOOM_MONSTERS and DOOM_MAP.

    Monsters default to off in deathmatch and altdeath (how people play) and to on in co-op.
    """
    match = option("DOOM_MATCH").strip().lower() or "coop"
    if match not in MATCH_RULES:
        KismetSystemLibrary.PrintString(
            InString=f"Doom: unknown DOOM_MATCH {match} (coop, deathmatch, altdeath): co-op", bPrintToScreen=False
        )
        match = "coop"
    monsters = option("DOOM_MONSTERS").strip().lower()
    return HostOptions(
        match,
        int(_number("DOOM_FRAGLIMIT", True, 0.0)),
        _number("DOOM_TIMELIMIT", False, 0.0),
        (monsters not in ("0", "false", "no", "off")) if monsters else match == "coop",
        option("DOOM_MAP").strip().upper() or "E1M1",
    )
