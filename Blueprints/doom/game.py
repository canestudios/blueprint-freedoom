"""Doom rebuilt as Blueprint gameplay. Start it with the game mode option
`?game=/Game/DoomBP/DoomGame.DoomGame_C` (the project's default).

The Python game's `play`, `host` and `join` are its entry points (`-UnrealPyRun=doom.game:host`). A Blueprint
game has no such entry point: the engine starts it with a map URL, which says it all. Play is the default map;
a host opens it with `?listen` and its options (`?listen?match=deathmatch?fraglimit=10`); a client opens the
host's address (`open 127.0.0.1`, or the address as the map on the command line). See the README.
"""

from doom import net
from doom.benchrun import BenchRunner, option
from doom.hud import DoomHUD
from doom.mode import DoomHangarMode
from doom.player import DoomController, DoomMarine
from doom.state import DoomGameState, DoomPlayerState


class DoomGame(GameModeBase):
    """The engine's game mode: it names the player classes and starts the simulation, which is
    `DoomHangarMode` (an actor of its own, so that it can share `LevelRuntime` with a client's game state), and
    the replicated `DoomGameState`."""

    default_pawn_class = DoomMarine
    player_controller_class = DoomController
    player_state_class = DoomPlayerState
    hud_class = DoomHUD

    def begin_play(self) -> None:
        # Python's `host` takes its options as arguments: here they are the options of the map URL.
        net.apply_args(as_(str, self.OptionsString).split("?"))
        # The simulation first: `mode_now` finds it before the game state, which a server also has.
        spawn(DoomHangarMode)
        spawn(DoomGameState)
        # bench/run_cooked.py asks for the benchmarks on the command line: a Shipping game takes no map URL
        # from there, so they cannot have a game mode of their own.
        if option(KismetSystemLibrary.GetCommandLine(), "BenchMap") != "":
            spawn(BenchRunner)
