"""Doom rebuilt as Blueprint gameplay. Start it with the game mode option
`?game=/Game/DoomBP/DoomGame.DoomGame_C` (the project's default)."""

from doom.hud import DoomHUD
from doom.mode import DoomHangarMode
from doom.player import DoomController, DoomMarine
from doom.state import DoomPlayerState


class DoomGame(GameModeBase):
    """The engine's game mode: it names the player classes and starts the simulation, which is
    `DoomHangarMode` (an actor of its own, so that it can share `LevelRuntime` with a client's game state)."""

    default_pawn_class = DoomMarine
    player_controller_class = DoomController
    player_state_class = DoomPlayerState
    hud_class = DoomHUD

    def begin_play(self) -> None:
        spawn(DoomHangarMode)
