"""The benchmarks of bench.py, run from inside a standalone game: a packaged game has no editor Python to drive
them, so this actor does what bench/blueprint_bench.py does in Play-In-Editor, frame by frame, and writes the
results to the log.

The game mode (`DoomGame`) spawns this runner when the command line has

    -BenchMap=E1M1 -BenchSeed=1 -BenchJobs=<name>:<count>[:<scene>];...
    -BenchFrame=<seed>:<dt>:<settle>:<frames>:<runs>

A job with a scene prepares it first (`prepare_<scene>`) and waits 30 frames; no `-BenchJobs` skips the functions,
no `-BenchFrame` the frame comparison. bench/run_cooked.py builds these from bench/benches.json and reads back the
lines that start with `DOOMBENCH`: from the log, or, as a Shipping game writes no log, from the save slot
`DoomBench`, which the runner writes at each stage (outside the timed calls), so that it also shows how far a run
got.
"""

from doom import bench, common
from doom.mode import DoomHangarMode


def num(value: float) -> str:
    """`value` to 15 significant digits, as `<mantissa>e<exponent>` (Blueprint's float to string keeps six
    decimals, too few for a time per frame or a checksum with a fraction)."""
    if value == 0.0:
        return "0"
    sign = ""
    size = value
    if value < 0:
        sign = "-"
        size = -value
    exponent = math.floor(math.log(size) / math.log(10.0))
    mantissa = size / math.pow(10.0, exponent)
    while mantissa >= 10.0:
        mantissa = mantissa / 10.0
        exponent += 1
    while mantissa < 1.0:
        mantissa = mantissa * 10.0
        exponent -= 1
    return sign + str(mantissa * 100000000.0) + "e" + str(exponent - 8)


_lines: list[str] = []  # every report line, saved at each stage


class BenchLog(SaveGame):
    """The report lines, in the save slot `DoomBench`."""

    lines: list[str]


def report(text: str) -> None:
    KismetSystemLibrary.PrintString(InString="DOOMBENCH " + text, bPrintToScreen=False, bPrintToLog=True)
    _lines.append("DOOMBENCH " + text)


def save_report() -> None:
    saved = cast(BenchLog, GameplayStatics.CreateSaveGameObject(BenchLog))
    saved.lines = _lines
    GameplayStatics.SaveGameToSlot(saved, "DoomBench", 0)


def option(line: str, name: str) -> str:
    """The value of `-<name>=` on the command line, or "" when it is not there."""
    value, found = KismetSystemLibrary.ParseParamValue(line, name + "=")
    if not found:
        return ""
    return value


def run_bench(mode: DoomHangarMode, name: str, count: int) -> tuple[float, float, bool]:
    """bench_<name>(mode, count): its seconds and checksum, and whether such a benchmark exists."""
    seconds = 0.0
    checksum = 0.0
    if name == "empty":
        seconds, checksum = bench.bench_empty(mode, count)
    elif name == "base_xy":
        seconds, checksum = bench.bench_base_xy(mode, count)
    elif name == "locate_sector":
        seconds, checksum = bench.bench_locate_sector(mode, count)
    elif name == "sector_at":
        seconds, checksum = bench.bench_sector_at(mode, count)
    elif name == "floor":
        seconds, checksum = bench.bench_floor(mode, count)
    elif name == "sector_floor":
        seconds, checksum = bench.bench_sector_floor(mode, count)
    elif name == "ceiling":
        seconds, checksum = bench.bench_ceiling(mode, count)
    elif name == "neighbours":
        seconds, checksum = bench.bench_neighbours(mode, count)
    elif name == "state_frame":
        seconds, checksum = bench.bench_state_frame(mode, count)
    elif name == "weapon_frame":
        seconds, checksum = bench.bench_weapon_frame(mode, count)
    elif name == "view_rotation":
        seconds, checksum = bench.bench_view_rotation(mode, count)
    elif name == "sprite_view":
        seconds, checksum = bench.bench_sprite_view(mode, count)
    elif name == "find_sprite_view":
        seconds, checksum = bench.bench_find_sprite_view(mode, count)
    elif name == "segments_cross":
        seconds, checksum = bench.bench_segments_cross(mode, count)
    elif name == "portal_open":
        seconds, checksum = bench.bench_portal_open(mode, count)
    elif name == "search_portals":
        seconds, checksum = bench.bench_search_portals(mode, count)
    elif name == "route":
        seconds, checksum = bench.bench_route(mode, count)
    elif name == "noise_alert":
        seconds, checksum = bench.bench_noise_alert(mode, count)
    elif name == "targets":
        seconds, checksum = bench.bench_targets(mode, count)
    elif name == "plan_movers":
        seconds, checksum = bench.bench_plan_movers(mode, count)
    elif name == "build_portals":
        seconds, checksum = bench.bench_build_portals(mode, count)
    elif name == "weapon_time":
        seconds, checksum = bench.bench_weapon_time(mode, count)
    elif name == "sprite_material":
        seconds, checksum = bench.bench_sprite_material(mode, count)
    elif name == "show_sprite":
        seconds, checksum = bench.bench_show_sprite(mode, count)
    elif name == "ray":
        seconds, checksum = bench.bench_ray(mode, count)
    elif name == "sees":
        seconds, checksum = bench.bench_sees(mode, count)
    elif name == "closest_player":
        seconds, checksum = bench.bench_closest_player(mode, count)
    elif name == "in_reach":
        seconds, checksum = bench.bench_in_reach(mode, count)
    elif name == "look":
        seconds, checksum = bench.bench_look(mode, count)
    elif name == "think":
        seconds, checksum = bench.bench_think(mode, count)
    elif name == "tick_asleep":
        seconds, checksum = bench.bench_tick_asleep(mode, count)
    elif name == "tick_awake":
        seconds, checksum = bench.bench_tick_awake(mode, count)
    elif name == "cross_lines":
        seconds, checksum = bench.bench_cross_lines(mode, count)
    elif name == "use":
        seconds, checksum = bench.bench_use(mode, count)
    elif name == "squeeze":
        seconds, checksum = bench.bench_squeeze(mode, count)
    elif name == "refresh_all":
        seconds, checksum = bench.bench_refresh_all(mode, count)
    elif name == "refresh_door":
        seconds, checksum = bench.bench_refresh_door(mode, count)
    elif name == "tick_materials":
        seconds, checksum = bench.bench_tick_materials(mode, count)
    elif name == "specials_tick":
        seconds, checksum = bench.bench_specials_tick(mode, count)
    elif name == "aim_direction":
        seconds, checksum = bench.bench_aim_direction(mode, count)
    elif name == "blast":
        seconds, checksum = bench.bench_blast(mode, count)
    elif name == "base_player":
        seconds, checksum = bench.bench_base_player(mode, count)
    elif name == "pickup":
        seconds, checksum = bench.bench_pickup(mode, count)
    elif name == "hurt":
        seconds, checksum = bench.bench_hurt(mode, count)
    elif name == "build":
        seconds, checksum = bench.bench_build(mode, count)
    elif name == "restart":
        seconds, checksum = bench.bench_restart(mode, count)
    elif name == "menu_rows":
        seconds, checksum = bench.bench_menu_rows(mode, count)
    elif name == "console_execute":
        seconds, checksum = bench.bench_console_execute(mode, count)
    elif name == "console_apply":
        seconds, checksum = bench.bench_console_apply(mode, count)
    elif name == "current_ammo":
        seconds, checksum = bench.bench_current_ammo(mode, count)
    elif name == "secret_total":
        seconds, checksum = bench.bench_secret_total(mode, count)
    elif name == "where_am_i":
        seconds, checksum = bench.bench_where_am_i(mode, count)
    elif name == "snapshot":
        seconds, checksum = bench.bench_snapshot(mode, count)
    elif name == "mover_values":
        seconds, checksum = bench.bench_mover_values(mode, count)
    elif name == "intermission_stats":
        seconds, checksum = bench.bench_intermission_stats(mode, count)
    elif name == "surface_normals":
        seconds, checksum = bench.bench_surface_normals(mode, count)
    elif name == "sector_factor":
        seconds, checksum = bench.bench_sector_factor(mode, count)
    elif name == "hash_noise":
        seconds, checksum = bench.bench_hash_noise(mode, count)
    else:
        return 0.0, 0.0, False
    return seconds, checksum, True


def prepare(mode: DoomHangarMode, scene: str, seed: int) -> bool:
    """prepare_<scene>(mode, seed), and whether such a scene exists."""
    if scene == "scene":
        bench.prepare_scene(mode, seed)
        return True
    return False


class BenchRunner(Actor):
    """Runs one step of the benchmarks per frame: a benchmark (its three runs), or one frame of the frame
    comparison. It ticks after everything else in the frame, as editor Python runs after the world's tick."""

    stage: str
    mode: DoomHangarMode
    map_name: str
    seed: int
    jobs: list[str]
    job: int
    prepared: list[str]
    frame_seed: int
    dt: float
    settle: int
    frames: int
    runs: int
    run: int
    frame: int
    last_frame: int
    wait: int

    def post_init(self) -> None:
        self.stage = "start"
        self.job = 0
        self.run = 0
        self.frame = 0
        self.wait = 0
        self.runs = 0
        Actor.SetTickGroup(self, ETickingGroup.TG_PostUpdateWork)
        Actor.SetTickableWhenPaused(self, True)

    def begin_play(self) -> None:
        line = KismetSystemLibrary.GetCommandLine()
        self.map_name = option(line, "BenchMap")
        self.seed = int(option(line, "BenchSeed"))
        jobs = option(line, "BenchJobs")
        self.jobs.clear()
        if jobs != "":
            self.jobs = jobs.split(";")
        frame = option(line, "BenchFrame")
        if frame != "":
            parts = frame.split(":")
            self.frame_seed = int(parts[0])
            self.dt = float(parts[1])
            self.settle = int(parts[2])
            self.frames = int(parts[3])
            self.runs = int(parts[4])
        report("begin")
        save_report()

    def tick(self, delta_seconds: float) -> None:
        if self.wait > 0:
            self.wait -= 1
            if self.wait > 0:
                return
        if self.stage == "start":
            self.start()
        elif self.stage == "jobs":
            self.next_job()
        elif self.stage == "frames":
            self.next_run()
        elif self.stage == "settle":
            self.begin_frames()
        elif self.stage == "step":
            self.step()
        elif self.stage == "done":
            self.stage = "quit"
            report("done")
            save_report()
            KismetSystemLibrary.QuitGame(None, EQuitPreference.Quit, False)

    def start(self) -> None:
        """Once the game has loaded its map: the benchmarks' own setup (bench.setup), as the editor runner does
        before its first benchmark."""
        self.mode = cast(DoomHangarMode, GameplayStatics.GetActorOfClass(ActorClass=DoomHangarMode))
        if self.mode is None or not self.mode.loaded_map:
            return
        report("engine " + KismetSystemLibrary.GetEngineVersion())
        report("command_line " + KismetSystemLibrary.GetCommandLine())
        if self.jobs:
            report("job setup 1 " + num(bench.setup(self.mode, self.map_name)) + " 0")
        save_report()
        self.stage = "jobs"

    def next_job(self) -> None:
        if self.job >= len(self.jobs):
            self.stage = "frames"
            return
        parts = self.jobs[self.job].split(":")
        name = parts[0]
        count = int(parts[1])
        if len(parts) > 2 and parts[2] not in self.prepared:
            self.prepared.append(parts[2])
            if not prepare(self.mode, parts[2], self.seed):
                report("error unknown scene " + parts[2])
            self.wait = 30  # the things drop onto their floors
            return
        best = 0.0
        checksum = 0.0
        known = True
        for attempt in range(3):
            seconds, checksum, known = run_bench(self.mode, name, count)
            if attempt == 0 or seconds < best:
                best = seconds
        if known:
            report("job " + name + " " + str(count) + " " + num(best) + " " + num(checksum))
        else:
            report("error unknown benchmark " + name)
        save_report()
        self.job += 1

    def next_run(self) -> None:
        if self.run >= self.runs:
            self.stage = "done"
            return
        bench.frame_setup(self.mode, self.frame_seed)
        self.wait = self.settle
        self.stage = "settle"

    def begin_frames(self) -> None:
        bench.frame_begin(self.mode)
        self.frame = 0
        self.last_frame = KismetSystemLibrary.GetFrameCount()
        self.stage = "step"

    def step(self) -> None:
        """One frame of the frame comparison: the engine frames since the last one, the world's delta, the times
        of frame_step; after the last frame the scene's result and every monster's position."""
        now = KismetSystemLibrary.GetFrameCount()
        gap = now - self.last_frame
        self.last_frame = now
        delta = GameplayStatics.GetWorldDeltaSeconds()
        mode_s, monsters_s, others_s, marines_s, ticked = bench.frame_step(self.mode, self.dt)
        report(
            "step " + str(self.run) + " " + str(gap) + " " + num(delta) + " " + num(mode_s) + " " + num(monsters_s)
            + " " + num(others_s) + " " + num(marines_s) + " " + num(ticked)
        )
        self.frame += 1
        if self.frame < self.frames:
            return
        kills, awake, dead, health, objects, state, positions, clock = bench.frame_result(self.mode)
        report(
            "result " + str(self.run) + " " + num(kills) + " " + num(awake) + " " + num(dead) + " " + num(health)
            + " " + num(objects) + " " + num(state) + " " + num(positions) + " " + num(clock)
        )
        where = "where " + str(self.run)
        for enemy in self.mode.enemies:
            x, y = common.xy(enemy)
            where = where + " " + num(x) + " " + num(y)
        report(where)
        save_report()
        bench.frame_end(self.mode)
        self.run += 1
        self.stage = "frames"
