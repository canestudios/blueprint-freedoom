"""Who plays: the marines and player states of this world. Only the standalone game is ported so far."""

from doom.player import DoomMarine
from doom.state import DoomPlayerState

MAX_PLAYERS = 4  # Doom player starts 1-4
_marines: list[DoomMarine] = []
_players: list[DoomPlayerState] = []
_marines_ready: Global[bool] = False
_players_ready: Global[bool] = False


def networked() -> bool:
    """True in a listen server or a client; False in the plain standalone game."""
    return not KismetSystemLibrary.IsStandalone()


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
            if valid(ps):
                at = len(_players)
                while at > 0 and _players[at - 1].start_index > ps.start_index:
                    at -= 1
                _players.insert(at, ps)
        _players_ready = True
    return _players
