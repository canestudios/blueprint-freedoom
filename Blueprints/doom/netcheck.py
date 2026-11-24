"""The multiplayer menu's host and join, checked in a packaged game (no editor Python, so a Blueprint drives
them, as `benchrun` drives the benchmarks). The HUD spawns this actor on every machine when the command line has
`-NetCheck=host` or `-NetCheck=join`; tests/net_shipping.py starts one of each.

The host picks deathmatch on E1M2 with a frag limit of 10 on the multiplayer screen, presses HOST GAME, then
waits for the client to come and go. The client waits for the host, joins 127.0.0.1 as the JOIN row does, then
uses LEAVE GAME. Each saves what it saw to the save slot `DoomNetCheck-<role>` (a Shipping game writes no log)
and quits. The step it is at lives on the game instance, which outlives each travel.
"""

from doom import campaign, net
from doom.benchrun import BenchLog, option
from doom.common import mode_now
from doom.level import LevelRuntime
from doom.mode import DoomHangarMode
from doom.state import DoomGameState

_step: Global[int] = 0
_report: list[str] = []


def note(text: str) -> None:
    _report.append("NETCHECK " + text)


def finish(role: str) -> None:
    saved = cast(BenchLog, GameplayStatics.CreateSaveGameObject(BenchLog))
    saved.lines = _report
    GameplayStatics.SaveGameToSlot(saved, "DoomNetCheck-" + role, 0)
    KismetSystemLibrary.QuitGame(None, EQuitPreference.Quit, False)


class NetCheckRunner(Actor):
    """One step of the check per frame, in whichever world the game is in."""

    check_role: str
    since: float
    joined: bool

    def post_init(self) -> None:
        self.since = -1.0
        self.joined = False

    def begin_play(self) -> None:
        self.check_role = option(KismetSystemLibrary.GetCommandLine(), "NetCheck")

    def tick(self, delta_seconds: float) -> None:
        runtime = mode_now()
        if runtime is None or not runtime.loaded_map:
            return
        now = GameplayStatics.GetRealTimeSeconds()
        if self.since < 0:
            self.since = now
        if self.check_role == "host":
            self.host(runtime, now - self.since)
        elif self.check_role == "join":
            self.join(runtime, now - self.since)

    def host(self, runtime: LevelRuntime, waited: float) -> None:
        if _step == 0 and not runtime.networked:
            mode = cast(DoomHangarMode, runtime)
            campaign.enter_menu(mode, "multiplayer")
            campaign.change_host(mode, 0, 1)  # co-op -> deathmatch
            campaign.change_host(mode, 2, 1)  # E1M2
            campaign.change_host(mode, 4, 2)  # frag limit 10
            for row in campaign.menu_rows(mode):
                note("row " + row)
            _step = 1
            campaign.start_server(campaign.host_choice(mode))  # HOST GAME
        elif _step == 1 and runtime.networked:
            mode = cast(DoomHangarMode, runtime)
            players = len(net.players())
            if players >= 2:
                self.joined = True
            if (self.joined and players == 1) or waited > 120.0:
                note("game_options " + net.game_options())
                note("marker " + mode.marker)
                note("match " + mode.match_name)
                note("fraglimit " + str(mode.fraglimit))
                note("monsters " + str(mode.with_monsters))
                note("client_joined " + str(self.joined))
                note("client_left " + str(self.joined and players == 1))
                _step = 2
                finish("host")

    def join(self, runtime: LevelRuntime, waited: float) -> None:
        if _step == 0 and not runtime.networked and waited > 20.0:  # the host first
            mode = cast(DoomHangarMode, runtime)
            campaign.enter_menu(mode, "multiplayer")
            mode.join_address = "127.0.0.1"
            _step = 1
            campaign.connect(mode.join_address)  # Enter on the JOIN row
        elif _step == 1 and runtime.networked:
            players = len(net.players())
            state = cast(DoomGameState, runtime)
            synced = state is not None and state.synced
            if (players >= 2 and runtime.marker != "" and synced) or waited > 60.0:
                note("client " + str(net.is_client()))
                note("players " + str(players))
                note("marker " + runtime.marker)
                note("match " + runtime.match_name)
                note("synced " + str(synced))
                _step = 2
                campaign.leave_game()  # LEAVE GAME
        elif _step == 2 and not runtime.networked:
            note("back_to_title " + str(runtime.menu == "main"))
            _step = 3
            finish("join")
