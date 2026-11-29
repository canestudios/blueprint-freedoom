# Doom on Blueprints

The Blueprint twin of [unrealpy-freedoom](https://github.com/canestudios/unrealpy-freedoom): the same game,
function by function and with the same names, written as Unreal Engine Blueprints instead of Python. It
exists to measure one thing: how fast the same logic runs in each language.

`main` is a UE 5.8 project. The Blueprints are generated with UE 5.9 on the `experiment/wasm` branch, which is
this project on UE 5.9, and converted for 5.8 ([Build](#build)).

This project is Blueprint-only: no C++ module, no UnrealPy. **It ships no Doom data**; the data set is imported
in unrealpy-freedoom and brought over (below).

## Results at a glance

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bench/frame-dark.svg">
  <img src="docs/bench/frame-light.svg" width="800" alt="One frame of game logic with 29 monsters hunting, Shipping builds: UnrealPy Native 0.68 ms (1.3 times faster than UnrealPy), UnrealPy 0.88 ms, Blueprints 1.18 ms (1.3 times slower).">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bench/functions-dark.svg">
  <img src="docs/bench/functions-light.svg" width="800" alt="UnrealPy is faster in 50 of the 58 functions, 52 with Native modules. Blueprint time over UnrealPy time, median per kind of work: animation and sprites 5.5 times, bare loops 4.4, scans over the map 4.3, network and lit mode 4.1, menus, console and saves 3.3, level setup 2.9, level queries 2.5, monster AI 1.2, calls into the engine 1.2, player state 0.52.">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/bench/native-dark.svg">
  <img src="docs/bench/native-light.svg" width="800" alt="Native modules make the same Python 1.3 times faster on a whole frame. Median gain per kind of work: animation and sprites 1.9 times, network and lit mode 1.8, bare loops 1.6, level queries 1.5, monster AI 1.4, scans over the map 1.4, level setup 1.4, menus, console and saves 1.3, calls into the engine 1.3, player state 1.2.">
</picture>

Both games run the same functions on the same inputs, and every result matches (the benchmark fails
otherwise). Every side is a Shipping build: the Python game packaged with UnrealPy's defaults (its modules as
bytecode) and with **Native Modules** (the same modules compiled with Cython), and the Blueprint game packaged,
its graphs written the way Blueprints are meant to be written ([Blueprint idioms](docs/port.md#blueprint-idioms)). The engine
is UE 5.8 and UnrealPy a development build of [the plugin](https://unrealpy.canestudios.xyz/docs/getting-started/installation/) for UE 5.8.
Measured on a laptop with a 13th Gen Intel Core i7-13650HX (14 cores, 20 threads) and 64 GB of DDR5-4800 RAM;
nothing is drawn, so no GPU takes part. On UE 5.9 (`experiment/wasm`, with a UE 5.9 development build of UnrealPy) the
[same benchmark](bench/results/2026-11-25-shipping.md) gave 0.85, 0.67 and 1.16 ms a frame. What the numbers say:

- **Game logic runs faster in UnrealPy.** A whole frame of the game, every monster hunting, takes 0.88 ms in
  UnrealPy and 1.18 ms as Blueprints. Work that stays inside the game's own code (map scans, animation tables,
  pathfinding, string work, plain loops) takes 2× to 9× longer as Blueprints: `weapon_frame` 7.4×,
  `targets` 7.3×, `secret_total` 6.9×, `find_sprite_view` 6.2×, `state_frame` 4.5×, `route` 2.4×.
- **Native Modules make the same Python faster again, unchanged.** Compiled with Cython, the frame takes
  0.68 ms, 1.7× faster than the Blueprints, and UnrealPy wins 52 of the 58 functions. Pure Python gains
  most (`state_frame` 2.4×, `targets` 2.1×), code that calls the engine least (`ray` 1.03×).
- **Cython's annotation typing does not speed it up.** With every module UnrealPy can compile compiled with
  annotation typing (**Native Annotation Typing**: the game's modules, UnrealPy's `ue` package,
  `typing_extensions`), the frame takes the same time within 2% (0.73 ms against 0.71 ms untyped, measured
  [before UnrealPy's dispatch fast paths](bench/results/2026-11-25-shipping-savegame.md)) and the median function
  is 0.5% slower. Functions that take numbers but work on the map's Python lists and dicts get slower,
  up to 1.7× (`sector_at`): a typed number becomes a C double, and turns back into a new Python object wherever
  it meets one. First measured in the [annotation typing report](bench/results/2026-11-24-annotation-typing.md).
- **Idiomatic Blueprints narrow the gap; they do not close it.** The Blueprints were first a line-by-line port
  of the Python game. Writing them as Blueprints are meant to be written ([Blueprint idioms](docs/port.md#blueprint-idioms))
  made the Blueprint frame 19% faster (1.44 ms in [the literal port](bench/results/2026-11-25-shipping-literal-port.md),
  1.23 ms after [a first pass](bench/results/2026-11-25-shipping-idiomatic1.md), 1.21 ms after
  [a second](bench/results/2026-11-25-shipping-idiomatic2.md), 1.16 ms after the last, all on UE 5.9) and the median
  function 1.18× as fast:
  `find_sprite_view` 2.7×, `targets` 2.5×, `use` 2.3×, `secret_total` 1.8×, `weapon_time` 1.7×. Reading an array
  in place pays where a loop would copy large structs: `secret_total`, a loop over the map's sectors, took 84 µs
  while it copied each sector out of the array and takes 48 µs reading it in place. What remains is the virtual
  machine's own cost per node: the same loop still takes 6.9× as long as in bytecode Python.
- **Engine work costs about the same.** Where the time goes into the engine, both sides call the same C++:
  `ray` 1.1×, `refresh_door` 1.0×, the level's `build` 1.1×; `aim_direction`, a fan of line traces, 0.72×
  favours the Blueprints. Monster AI, which traces lines to the marine, is close: `sees` 0.78× and `look` 0.83×
  favour the Blueprints, `tick_awake` 1.2× UnrealPy.
- **Blueprints win at reading and writing engine objects field by field.** Each property of an engine object
  that Python touches is a trip through UnrealPy's binding; a Blueprint reads it in place. `pickup` and `hurt`,
  which set several replicated fields of the player state, run 1.7× and 2.2× as fast as Blueprints (1.4× and
  2.0× against Native). A save's `snapshot`, which fills an engine SaveGame object on both sides, runs 1.7× as
  fast as a Blueprint than in bytecode Python (1.3× against Native): Python builds each of the save's structs
  (one per thing, door and floor) and hands them to the binding, where the port writes the fields in place.

The [full report](bench/results/2026-11-27-shipping.md) has every function's times on every side;
[Benchmark](#benchmark) explains how they are taken.

## Status

The whole game is ported: the single-player game, the network game (co-op, deathmatch and altdeath on a listen
server) and the lit (Lumen) mode. `tests/smoke.py` and `tests/net.py` pass. What is here today:

| Part | State |
| --- | --- |
| Translator (typed Python source to Blueprint assets, through the editor's MCP server) | works on UE 5.9 (`experiment/wasm`); `main` checks the translation without an editor |
| Data layer: structs, tables, baked maps | done |
| `rules`, `animation`, `visual`, `dataset`, `common` (logic) | ported |
| `level`: sector queries; `mode`: pathfinding, noise; `specials`: planning | ported |
| Benchmarks against the Python game | 58 functions (five of the network game and the lit mode) and a whole-frame scene, all results equal, in Shipping packages of both games (UnrealPy with and without Native Modules) |
| Packaging (Win64, launcher engine, no C++) | works (`bench/run_cooked.py` packages into `Saved/StagedBuilds`) |
| Level geometry, sprites, items, barrels, effects | ported, runs (every Freedoom map builds) |
| Marine, controller, player state, weapons, projectiles | ported, runs (keyboard and mouse input untested) |
| Monsters: waking, hunting, attacks, infighting | ported, runs |
| Doors, lifts, floors, exits, teleports, crushers | ported, runs (teleports untested) |
| Screen: status bar, weapon and muzzle flashes, screen flashes, invulnerability tint, automap (IDDT), intermission, episode end | ported, checked on screenshots against the Python game's |
| Menus (title, new game, load, save), cheat console, saves (quick save and load, autosave at level start) | ported, tested by calling the functions (the key handling is untested: nothing presses a key) |
| Network game: co-op, deathmatch, altdeath, their intermissions, client cheats, item respawn | ported, tested with a listen server and a client in one Play-In-Editor session (`tests/net.py`) |
| Lighting (Lumen): lit materials, lights, flashes, the menu's rows and sliders | ported; off by default, as the project's settings leave Lumen off (see [Lit mode](#lit-mode)) |

## How the Blueprints are written

Blueprint assets are binary, so their source of truth here is text: `Blueprints/doom/*.py`, one file per
module of the Python game. Each file is the Python game's module again in a typed subset of Python (it is
parsed, never run), and `tools/build.py` turns it into Blueprint assets:

- a module's functions become one Blueprint function library (`/Game/DoomBP/<module>`);
- a class becomes a Blueprint class with the same variables and functions; `class X(Struct)` a struct;
- a module's tables and variables live on the game instance (`DoomGlobals`): a table of plain constants is
  its Class Default, and the module's generated `init_tables` fills the others at start, as Python fills them
  at import;
- a Python local is a Blueprint local variable (or a wire, where it only names a value read in place:
  below) and every expression a tree of pure nodes, so a function runs the same steps in the same order as its
  source.

The translator writes the graphs in Epic's Graph DSL (the `BlueprintToolsets` plugin) and applies them through
the editor's MCP server (`ModelContextProtocol` plugin); the generated DSL of every function is kept in
`Saved/pybp/dsl` for reading. `.uasset` files are committed so the project opens without a build. The Graph DSL
comes with UE 5.9, so the translator runs on `experiment/wasm`, and `main`'s assets are converted from there.

[How the port is written](docs/port.md) has the rest: the Blueprint idioms the graphs use, and what the port
does where Blueprints cannot follow Python.

## Requirements

- Unreal Engine 5.8 (Windows), launcher install.
- A checkout of [unrealpy-freedoom](https://github.com/canestudios/unrealpy-freedoom) with [UnrealPy for UE 5.8](https://unrealpy.canestudios.xyz/docs/getting-started/installation/) installed and the
  Freedoom data set imported by UE 5.8 (see its README, “Import”). UnrealPy is needed there only, for the
  import and for the Python side of the benchmark: this project does not use it.
  The bake reads the extraction from `Content/Python/unrealpy/doom_local_freedoom1` and the imported assets
  from `Content/FreedoomLocal`. The tools look for a sibling checkout by default and accept `--source`
  for a checkout elsewhere.
- Python 3.11+ for the tools (standard library only).
- To change the Blueprints: UE 5.9 as well, and Visual Studio ([tools/downgrade](tools/downgrade/README.md)).

## Build

The Blueprint assets are committed. Bring the data set in once:

```powershell
python tools/ue_mcp.py start     # a headless editor serving MCP on http://127.0.0.1:8000/mcp
python tools/bake.py freedoom1   # copy the imported data set and bake its maps (once per data set)
python tools/ue_mcp.py stop
```

`tools/ue_mcp.py` runs editor Python through the project's own MCP tool (`Content/Python/doom_tools.py`), since
UE 5.8's toolsets run Python only in a sandbox.

### Changing the Blueprints

`tools/build.py` writes the graphs with UE 5.9's Blueprint toolsets, so it runs on `experiment/wasm`; on `main`,
`python tools/build.py --check` still translates without an editor (engine node pins are cached in
`tools/api_cache.json`). Change `Blueprints/doom` on both branches, build on `experiment/wasm`
(`python tools/build.py`, `--all` rewrites every function), then convert its assets here:

```powershell
python tools/downgrade/convert.py --source C:\path\to\blueprint-freedoom-experiment
```

UE 5.8 cannot load assets saved by 5.9, so the converter rebuilds each struct and Blueprint in 5.8 from a text
export made in 5.9, and checks that the result matches its source ([tools/downgrade](tools/downgrade/README.md)).

The project's default game mode, `DoomGame`, starts E1M1: press Play in the editor.

### Packaging

The launcher engine packages the project with its precompiled `UnrealGame`, compiling no C++, as long as the
project's code plugins for a game target are exactly the engine's default ones (UnrealBuildTool,
`RequiresTempTargetForCodePlugin` in `NativeProjects.cs`; otherwise it wants a code target built for the project).
Hence, in `BlueprintDoom.uproject`: the engine plugins that are on by default stay on (no
`DisableEnginePluginsByDefault`), no plugin outside that set is enabled for the game, and `Cascade`, which is on by
default and has runtime modules, is not limited to the editor target. `ModelContextProtocol` also has runtime
modules but is off by default in UE 5.8, so it is enabled for the editor target only. `Fab` is turned off: it is
on by default, but its module is missing from the launcher install, which fails the cook (it is editor-only, so the
rule does not see it).

```powershell
python bench/run_cooked.py --package-only   # cook, stage and pak a Win64 Development build into Saved/StagedBuilds
```

The package contains the Freedoom data cooked from `Content/FreedoomLocal`: it stays in `Saved`, never shared.

## Controls

WASD move, the mouse turns, left button fires, E uses, left Shift runs, 1-8 and the mouse wheel choose a weapon,
Tab shows the automap, R restarts the level, Enter goes on after an exit. Esc opens the menu (arrows or WASD
choose and change, Enter confirms, Esc goes back), F1 the cheat console (`HELP` lists the cheats), F5 saves to
slot 5 and F9 loads it.

## Network game

Co-op, deathmatch and altdeath as the Python game plays them ([its multiplayer notes](https://github.com/canestudios/unrealpy-freedoom#multiplayer): the
server simulates, the clients build the level from their own copy of the map and show what replicates).

Both games host and join from the main menu's **MULTIPLAYER** screen: the game (co-op, deathmatch, altdeath), the
episode and map, monsters and the frag and time limits, then **HOST GAME**, a listen server on that map; or the
host's address typed on the **JOIN** row. **LEAVE GAME** in a network game's menu goes back to the single-player
title. The host travels with its options in the map's URL (`campaign.start_server`, `net.travel_options`), where
the game mode reads them (`net.host_options`), so it works in every build, Shipping included.
`tests/net_shipping.py` checks it with two processes of the Shipping package.

In the editor or a Development package, the engine's own URLs on the command line do the same:

```powershell
$ue = "C:\Program Files\Epic Games\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe"
# the host: a listen server on the default map (UDP port 7777), with its options
& $ue "$PWD\BlueprintDoom.uproject" "/Engine/Maps/Entry?listen?match=deathmatch?fraglimit=10" -game -windowed -ResX=1280 -ResY=720
# every other player: the host's address as the map
& $ue "$PWD\BlueprintDoom.uproject" 192.168.1.20 -game -windowed -ResX=1280 -ResY=720
```

A Development package takes the same arguments (`BlueprintDoom.exe /Engine/Maps/Entry?listen...`), and `open
<address>` in the engine console joins from a running game. A Shipping package does neither (the engine ignores a
map or an address on a client build's command line and has no console there): its players use the menu. In the editor, Play-In-Editor with "Play As Listen
Server" and two or more players runs a host and clients in one process. Such an in-process server takes no URL
options (the play settings' "Server Game Options" are for a server in a process of its own), so the host
travels to the map with them: `servertravel /Engine/Maps/Entry?match=altdeath` in its console, which is what
`tests/net.py` does.

| Option | Python's environment variable | Values |
| --- | --- | --- |
| `match` | `DOOM_MATCH` | `coop` (default), `deathmatch`, `altdeath` |
| `monsters` | `DOOM_MONSTERS` | `0` or `1`; default `1` in co-op, `0` in the deathmatch modes |
| `fraglimit` | `DOOM_FRAGLIMIT` | frags that end the level, `0` for none (default) |
| `timelimit` | `DOOM_TIMELIMIT` | minutes that end the level, `0` for none (default) |
| `map` | `DOOM_MAP` | the first map, e.g. `E1M5` (default `E1M1`) |

```powershell
python tests/net.py                  # co-op and deathmatch, each a listen server and a client in Play-In-Editor
python tests/net_shipping.py         # the menu's host and join, in two processes of the Shipping package
```

## Lit mode

`lighting.py` is the Python game's lit (Lumen) mode (its README's "Lighting"): at the first level start the game
reads the engine's console variables and lights the level with Lumen only when Lumen global illumination and
reflections, hardware ray tracing and the compute skin cache are all on, and the lit materials exist. This
project leaves them off, as the Python project does, so the game keeps Doom's flat look, the menu shows no
`LIGHTING` row, and the tests and benchmarks run the classic look. To get the lit look, turn on what the Python
README lists (Project Settings, Rendering: Lumen GI and reflections, hardware ray tracing, the skin cache;
Windows: DirectX 12 with SM6) and restart the editor; or, without changing the project, give them on the command
line:

```powershell
& $ue "$PWD\BlueprintDoom.uproject" -game -dx12 "-ini:Engine:[/Script/Engine.RendererSettings]:r.DynamicGlobalIlluminationMethod=1,[/Script/Engine.RendererSettings]:r.ReflectionMethod=1,[/Script/Engine.RendererSettings]:r.RayTracing=True,[/Script/Engine.RendererSettings]:r.Lumen.HardwareRayTracing=True,[/Script/Engine.RendererSettings]:r.SkinCache.CompileShaders=True"
```

`-DOOM_LIGHTING=unlit` keeps the classic look where the lit one could run, `-DOOM_LIGHTING=lit` logs what is
missing where it cannot (Python's environment variable `DOOM_LIGHTING`). Where it is supported, the menu's
`LIGHTING: LIT / CLASSIC` row switches the look in the running level and the three sliders appear, as in Python.

```powershell
python tools/ue_mcp.py start -dx12 -sm6 -RenderOffscreen <the -ini: argument of: python tests/lit.py --command>
python tests/lit.py --shots          # Saved/screens/lit
```

`tests/lit.py` checks what the Python game's `demo()` checks of the lit mode (the menu row, the switch both
ways, the sliders' steps and their values kept in the classic look, the reset) and what the lit mode makes: the
sun, the sky light and the exposure volume (its bias overridden), the sector, panel and thing lights (E1M1: 19
sector and panel lights, 30 on things), the lit materials on every surface and sprite, a muzzle flash, and after
the switch to the classic look no light left, the flat materials back and Lumen's methods at 0. It passes on
the benchmark laptop (RTX 4060, DirectX 12 SM6, ray tracing tier 1.1) and, but for the screenshots, in an editor without a
renderer given the same settings. [`docs/screens`](docs/screens) has its shots: `lit-1-game` (the lit look: the
ceiling lamps light the room, corners fall dark), `lit-2-sliders` (world brightness x3, lights x0.25, +0.5 EV),
`lit-3-classic` (after the switch: the flat look, as `03-game-firing`) and `lit-4-again`.

The engine's own defaults target DirectX 12 SM5 only, where ray tracing is off ("Ray tracing is disabled. Reason:
not supported by current RHI"): the lit look needs SM6 as well (`-sm6`, and SM6 among the targeted shader
formats, which the `-ini:` argument adds).

[What the lit mode does differently from Python's](docs/port.md#lit-mode).

## Test

```powershell
python tests/smoke.py                # in a Play-In-Editor session of the running editor
python tests/smoke.py maps           # also load and build every map of the data set (minutes)
```

It checks what the Python game's own end-to-end test (`demo()` in `Content/Python/unrealpy/doom/game.py`) checks, as far as the
port goes: the level is built and the marine stands on its floor, the monsters run, pickups, doors, kills,
monster attacks, barrels and their blast, the exit switch, walk-over lines and lifts, weapon aim, infighting,
waking up, the menu's lighting row and the lit mode's refusal, every console cheat, crushers and restarting. It
also fires every weapon once, checks the menu rows, and saves a game, changes it, loads it and compares the
level, the marine, every object, the doors and movers and the counters with what was saved. Each step searches
the editor log for Blueprint script errors. The docstring lists what is adapted or left out, and why. Start the
editor the usual way for it: in one started with `-UseFixedTimeStep`, its starting-floor check finds the marine
32 units too high.

```powershell
python tests/net.py                  # a listen server and a client in one Play-In-Editor session (minutes)
```

The network test checks, on both machines, what the Python game's multiplayer notes describe: the client builds the level from
its own copy of the map and its runtime is its game state; the marines stand at different player starts; a
monster killed on the server dies on the client and the kill count follows; a door opened on the server opens on
the client (the mover state); a pickup taken disappears on both; the client's remote calls (`to_server_aim`,
`to_server_fire`) make the server shoot, hurt and kill a monster, the kill is the client's marine's and the
shot's animation and the ammo reach the client; a client's cheat runs on the server, answers in the client's
console, and `IDCLEV` is refused to a client; the exit reaches the client, its intermission has a row per marine
with the kill credited, the server moves on after eight seconds and the client builds E1M2. For deathmatch
(`?match=deathmatch?fraglimit=2`): the mode reaches the client, no monsters, the marines start at deathmatch
starts, a frag is counted, put in the frag table and replicated, the dead marine comes back after three seconds
at a deathmatch start with the pistol and 50 bullets, a suicide costs a frag, and the frag limit ends the level
on both machines with the frag matrix on the client. Not covered: two processes over a real network (Play-In-
Editor runs both in one process, through the engine's net driver all the same), input from keys (the remote
calls are called as the controller's tick calls them), altdeath's item respawn, the time limit, the episode's
end in a network game, a client joining a game already running, and Nightmare's respawns.

On UE 5.8, a function editor Python calls runs on the calling machine with everything it calls, remote calls
included (UE 5.9 sends a game world's remote calls over the network). So the test has the engine make the calls
that must cross the network on its next tick (`remote` in `tests/net.py`: a deferred `KE` console command). During
the deathmatch group's `servertravel`, the reconnecting client trips one of the engine's `ensureAlways` on every
move it sends (a reference to the other PIE instance's geometry, dropped either way), and each one captures a
callstack: the test has it reported once while the host travels.

The screens need a renderer, which the test editor does not have:

```powershell
python tools/ue_mcp.py start -RenderOffscreen
python tests/screens.py              # Saved/screens: title, setup, game, status bar, automap, console, ...
```

[`docs/screens`](docs/screens) holds them (Freedoom's data, BSD-licensed). They were checked against the same
screens of the Python game, set up the same way and shot with the same engine screenshot: the title and setup
menus and the episode's end differ in a few dozen pixels by one level of colour, the status bar and the automap
with IDDT's things are identical, the console and the intermission differ only where the 3D view shows through
or the time is another second, and the weapon frame and the 3D view differ by how far each game's clock had run
when the shot was taken (neither steps by a fixed time there).

## Benchmark

The same work is timed in both games: the port's Blueprint functions against the Python game's own functions
(unrealpy-freedoom, untouched), then whole frames of one scripted scene, in Shipping builds: the Python game in
two packages (UnrealPy's defaults, and Native Modules) and the Blueprints in one. Every side gets the same inputs and returns a checksum of what it computed; a checksum
that differs fails the comparison, so the benchmark is also the parity test of the port. Run it on an idle
machine: nothing else building, cooking or playing. The Python game is packaged from an unrealpy-freedoom checkout
(`--source`, the one next to this one by default) whose plugins are [UnrealPy](https://unrealpy.canestudios.xyz/docs/getting-started/installation/)'s UE 5.8 builds and whose data set
was imported by UE 5.8. Use `--package` to rebuild a flavor after updating the source checkout.

```powershell
python bench/run_packaged_python.py                               # UnrealPy: packages the first time, then about a minute
python bench/run_packaged_python.py --native                      # UnrealPy Native
python bench/run_cooked.py --shipping                             # the Blueprints in a Shipping package
python bench/run_packaged_python.py --typed                       # optional: UnrealPy Native with annotation typing
python bench/compare.py --save                                    # Saved/bench/report.md, and a dated copy in bench/results
python bench/charts.py                                            # the charts above, from the newest report in bench/results
```

- **Function by function.** `bench/benches.json` lists 58 functions, grouped by the kind of work.
  `Blueprints/doom/bench.py` and `bench/python_bench.py` run the same loop over each one: `count` calls, best
  of three, per call, net of the baseline loop named as its `base`. The second half runs on E1M1 loaded again
  at skill 3 from a seeded generator: the Python side puts the port's generator (`Blueprints/doom/rng.py`) in
  place of the `random` module's functions, so both games draw the same numbers. Where the two signatures
  differ (structs for tuples, a player state for "who"), the equivalent is called; the row's note says so.
- **Whole frames.** E1M1, skill 3, seed 1, every monster awake and hunting, the marine at its start in god
  mode, 300 frames of 1/30 s, five runs. The engine is paused and the benchmark calls the game's ticks itself
  (the game mode, the monsters, every other actor whose tick is enabled, the marine), timing them; only the
  character movement keeps ticking on its own, as engine work. The number is the game's own logic per frame,
  not the engine's frame. Every side steps by the same fixed time (`-UseFixedTimeStep`), 1/30 s because a
  Shipping game takes no `-FPS`. The game's state at the end must match exactly on every side; the monsters'
  positions, which the engine's movement decides and does not repeat exactly from run to run at that step,
  within 16 map units (they agree to within 6).
- **The packaged Python game.** A Shipping game runs only its StartupModule (no `-UnrealPyRun`), so
  `run_packaged_python.py` archives the committed unrealpy-freedoom checkout into `Saved/pybench` and adds
  `doombench` under the copy's `Content/Python/unrealpy`. The startup module writes the results to a file and
  quits. The runner copies the extracted data and links the imported `Content/FreedoomLocal` assets.
  The copy's `Config/DefaultUnrealPy.ini` picks the flavor: no `NativeModules` (UnrealPy still
  compiles its own `ue` package with Cython, as every package does), or the game's modules and the benchmarks,
  or (`--typed`) all of them and `typing_extensions` with annotation typing. Annotation typing takes an annotation
  at its word (a built-in type means exactly that type; `float` becomes a C double), so it needs annotations that
  hold at run time: the game's did once its sector graphs were annotated `defaultdict` (unrealpy-freedoom
  9fdc9a7), and `typing_extensions` comes from canestudios' fork (`4.16.0+cython.1`), whose 4.16.0 raised at
  import. Only `doom.wad` stays untyped: Cython cannot compile its sRGB curve typed. With `BENCH_KEEP_GOING` set,
  `python_bench.py` records the traceback of a benchmark that raises and goes on, which shows every function a
  build breaks in one run.
- **The packaged Blueprint game.** It has no editor Python, so a Blueprint drives it: the game mode spawns
  `BenchRunner` (`Blueprints/doom/benchrun.py`) when the command line names benchmarks (a Shipping game takes
  no map URL, so no game mode of its own), and it calls the same functions of `bench.py` in the same order, one
  benchmark or one frame per engine frame. A Shipping game writes no log: the runner saves its report lines to
  the save slot `DoomBench`, which `run_cooked.py` reads back into `Saved/bench/blueprint-shipping.json`.
- The Blueprints also run in the editor (`bench/blueprint_bench.py`, in an editor started with
  `-nullrhi -UseFixedTimeStep -FPS=30`; `--trace` keeps every monster's position after every frame), and
  `compare.py --all` adds that side and the earlier ones below. None of them is a Shipping build.

[Earlier results](docs/earlier-results.md): the editor and Development-build measurements from before the
Shipping builds, kept as they were measured.

## Licences and contact

Cane Studios’ Blueprint sources, tools and documentation use the [MIT License](LICENSE). The repository contains
no game data. The screenshots in [`docs/screens`](docs/screens) show [Freedoom](https://freedoom.github.io/)'s
artwork, the work of the Freedoom contributors under its [BSD licence](FREEDOOM-COPYING.txt). Unreal Engine and
UnrealPy keep their own licences.

[contact@canestudios.xyz](mailto:contact@canestudios.xyz)

## Trademarks

DOOM is a trademark of id Software / ZeniMax Media. This project is not affiliated with or endorsed by them, and
contains none of their data.
