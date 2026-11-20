# Doom on Blueprints

The Blueprint twin of [unrealpy-freedoom](https://github.com/canestudios/unrealpy-freedoom): the same game,
function by function and with the same names, written as Unreal Engine 5.9 Blueprints instead of Python. It
exists to measure one thing: how fast the same logic runs in each language.

This project is Blueprint-only: no C++ module, no UnrealPy. **It ships no Doom data**; the data set is imported
in unrealpy-freedoom and brought over (below).

## Status

The port is in progress. The single-player game is ported whole: the title menu starts it, and `tests/smoke.py`
passes. The lit (Lumen) mode and the network game are not ported yet. What is here today:

| Part | State |
| --- | --- |
| Translator (typed Python source to Blueprint assets, through the editor's MCP server) | works |
| Data layer: structs, tables, baked maps | done |
| `rules`, `animation`, `visual`, `dataset`, `common` (logic) | ported |
| `level`: sector queries; `mode`: pathfinding, noise; `specials`: planning | ported |
| Benchmarks against the Python game | 53 functions and a whole-frame scene, all results equal, in the editor and in a packaged game |
| Packaging (Win64, launcher engine, no C++) | works (`bench/run_cooked.py` packages into `Saved/StagedBuilds`) |
| Level geometry, sprites, items, barrels, effects | ported, runs (every Freedoom map builds) |
| Marine, controller, player state, weapons, projectiles | ported, runs (keyboard and mouse input untested) |
| Monsters: waking, hunting, attacks, infighting | ported, runs |
| Doors, lifts, floors, exits, teleports, crushers | ported, runs (teleports untested) |
| Screen: status bar, weapon and muzzle flashes, screen flashes, invulnerability tint, automap (IDDT), intermission, episode end | ported, checked on screenshots against the Python game's |
| Menus (title, new game, load, save), cheat console, saves (quick save and load, autosave at level start) | ported, tested by calling the functions (the key handling is untested: nothing presses a key) |
| The menu's lighting rows and sliders | the menu logic is ported; the lit mode they switch is not, so they never show |
| Lighting (Lumen), networking (co-op, deathmatch, their intermissions) | not yet |

## How the Blueprints are written

Blueprint assets are binary, so their source of truth here is text: `Blueprints/doom/*.py`, one file per
module of the Python game. Each file is the Python game's module again in a typed subset of Python (it is
parsed, never run), and `tools/build.py` turns it into Blueprint assets:

- a module's functions become one Blueprint function library (`/Game/DoomBP/<module>`);
- a class becomes a Blueprint class with the same variables and functions; `class X(Struct)` a struct;
- a module's tables and variables live on the game instance (`DoomGlobals`), filled at start by the
  module's generated `init_tables`, as Python fills them at import;
- every Python local is a Blueprint local variable and every expression a tree of pure nodes, so a
  function runs the same steps in the same order as its source.

The translator writes the graphs in Epic's Graph DSL (the `BlueprintToolsets` plugin) and applies them through
the editor's MCP server (`ModelContextProtocol` plugin); the generated DSL of every function is kept in
`Saved/pybp/dsl` for reading. `.uasset` files are committed so the project opens without a build.

Where Blueprints cannot follow Python, the port does the nearest thing:

- **No multiple inheritance**: `LevelRuntime` is an actor class that `DoomHangarMode` derives from, and the
  engine's game mode is a thin shell that spawns it.
- **Structs are values**: what Python changes in place through a dict (doors, floors, ceilings) is an object
  class (`records.py`); read-only map data is structs.
- **No containers inside containers**: a list kept in a map is wrapped in a struct (`FrameList`, `IntList`).
- **No file or JSON reading**: maps are baked into `MapData` assets by `tools/bake.py`.
- **Python built-ins** written in C (`heapq`) are Blueprint functions here (`pylib`): those rows of the
  benchmark compare Blueprint against C.
- **No file writing either**: the Python game writes a save as JSON (`<data set>/saves/slot-<n>.json`). A Blueprint
  cannot write a file without a plugin, and the JSON plugin would keep the project from packaging without C++, so
  a save here is an engine `SaveGame` object (`DoomSave`) that `SaveGameToSlot` keeps in
  `Saved/SaveGames/<data set>-slot-<n>.sav`, in the engine's binary format. The slots (0 the autosave at level
  start, 1-5 the menu's, 5 the quick save), the content (the same fields, `snapshot` in `campaign.py`) and the
  refusal of a save made for other game data (`source_sha256`), another map or skill are the Python game's; the
  files are not interchangeable. Python's `finite` and `tuples` (infinite floats and tuples through JSON) have
  nothing to do here.
- **Keys are literals**: Python makes an input key from its name at run time; a Blueprint cannot (its Make Key
  node takes nothing), so the key maps (`common.KEYS`, `console.CHAR_KEYS`) are written out key by key.
- **The engine's debug keys**: the Python game's own `PlayerInput` class clears the engine's F1, F5 and F9 debug
  bindings (wireframe, shader complexity, screenshot); a Blueprint cannot subclass `PlayerInput`, so
  `Config/DefaultInput.ini` clears them for every player input.
- **The player's fields through the mode**: Python reads `mode.health`, `mode.weapon` and the like, which the
  mode forwards to the player state of the player at this machine; here the HUD, the menus and the saves read
  that player state (`mode.primary()`).

## Controls

WASD move, the mouse turns, left button fires, E uses, left Shift runs, 1-8 and the mouse wheel choose a weapon,
Tab shows the automap, R restarts the level, Enter goes on after an exit. Esc opens the menu (arrows or WASD
choose and change, Enter confirms, Esc goes back), F1 the cheat console (`HELP` lists the cheats), F5 saves to
slot 5 and F9 loads it.

## Requirements

- Unreal Engine 5.9 (Windows), launcher install.
- A checkout of unrealpy-freedoom next to this one, with the Freedoom data set imported (its README, "Import").
- Python 3.11+ for the tools (standard library only).

## Build

```powershell
python tools/ue_mcp.py start     # a headless editor serving MCP on http://127.0.0.1:8000/mcp
python tools/build.py            # translate Blueprints/doom and create/compile the assets (only what changed)
python tools/bake.py freedoom1   # copy the imported data set and bake its maps (once per data set)
python tools/ue_mcp.py stop
```

`python tools/build.py --check` translates without an editor (engine node pins are cached in
`tools/api_cache.json`); `--all` rewrites every function.

The project's default game mode, `DoomGame`, starts E1M1: press Play in the editor.

### Packaging

The launcher engine packages the project with its precompiled `UnrealGame`, compiling no C++, as long as the
project's code plugins for a game target are exactly the engine's default ones (UnrealBuildTool,
`RequiresTempTargetForCodePlugin` in `NativeProjects.cs`; otherwise it wants a code target built for the project).
Hence, in `BlueprintDoom.uproject`: the engine plugins that are on by default stay on (no
`DisableEnginePluginsByDefault`), no plugin outside that set is enabled, and `ModelContextProtocol` and `Cascade`,
which are on by default and have runtime modules, are not limited to the editor target. `Fab` is turned off: it is
on by default, but its module is missing from the launcher install, which fails the cook (it is editor-only, so the
rule does not see it).

```powershell
python bench/run_cooked.py --package-only   # cook, stage and pak a Win64 Development build into Saved/StagedBuilds
```

The package contains the Freedoom data cooked from `Content/FreedoomLocal`: it stays in `Saved`, never shared.

## Test

```powershell
python tests/smoke.py                # in a Play-In-Editor session of the running editor
python tests/smoke.py maps           # also load and build every map of the data set (minutes)
```

It checks what the Python game's own end-to-end test (`demo()` in `Python/doom/game.py`) checks, as far as the
port goes: the level is built and the marine stands on its floor, the monsters run, pickups, doors, kills,
monster attacks, barrels and their blast, the exit switch, walk-over lines and lifts, weapon aim, infighting,
waking up, the menu's lighting row and the lit mode's refusal, every console cheat, crushers and restarting. It
also fires every weapon once, checks the menu rows, and saves a game, changes it, loads it and compares the
level, the marine, every object, the doors and movers and the counters with what was saved. Each step searches
the editor log for Blueprint script errors. The docstring lists what is adapted or left out, and why.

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
(unrealpy-freedoom, untouched), then whole frames of one scripted scene. The Blueprints run twice: in the editor,
and in a packaged (cooked) game. Every side gets the same inputs and returns a checksum of what it computed; a
checksum that differs from Python's fails the comparison, so the benchmark is also the parity test of the port.

```powershell
python bench/run_python.py                                        # the Python side (about a minute)
python tools/ue_mcp.py start -nullrhi -UseFixedTimeStep -FPS=60   # an editor that steps by a fixed 1/60 s
python bench/blueprint_bench.py                                   # the Blueprints in Play-In-Editor (about 3 minutes)
python tools/ue_mcp.py stop
python bench/run_cooked.py                                        # the Blueprints in the packaged game (about a minute, plus packaging)
python bench/compare.py --save                                    # Saved/bench/report.md, and a dated copy in bench/results
```

- **Function by function.** `bench/benches.json` lists 53 functions, grouped by the kind of work.
  `Blueprints/doom/bench.py` and `bench/python_bench.py` run the same loop over each one: `count` calls, best
  of three, per call, net of the baseline loop named as its `base`. The second half runs on E1M1 loaded again
  at skill 3 from a seeded generator: the Python side puts the port's generator (`Blueprints/doom/rng.py`) in
  place of the `random` module's functions, so both games draw the same numbers. Where the two signatures
  differ (structs for tuples, a player state for "who"), the equivalent is called; the row's note says so.
- **Whole frames.** E1M1, skill 3, seed 1, every monster awake and hunting, the marine at its start in god
  mode, 600 frames of 1/60 s, five runs. The engine is paused and the benchmark calls the game's ticks itself
  (the game mode, the monsters, every other actor whose tick is enabled, the marine), timing them; only the
  character movement keeps ticking on its own, as engine work. The number is the game's own logic per frame,
  not the engine's frame. Every side needs the engine to step by the same fixed time for the scene to play out
  the same: `run_python.py` and `run_cooked.py` pass `-UseFixedTimeStep -FPS=60`, and the editor must be
  started with them.
- **The packaged game.** It has no editor Python, so a Blueprint drives it: the game mode `BenchGame`
  (`Blueprints/doom/benchrun.py`, the game plus a runner actor) calls the same functions of `bench.py` in the
  same order, one benchmark or one frame per engine frame, and writes the results to the log. `run_cooked.py`
  starts the game with `?game=/Game/DoomBP/BenchGame.BenchGame_C` and the list of benchmarks and their counts
  taken from `benches.json` on the command line, then reads the log back into `Saved/bench/blueprint-cooked.json`.
- `--trace` on the Python and editor runners keeps every monster's position after every frame; the report then
  says how far apart the two sides' monsters ever were.

Results of 2026-11-20, [full report](bench/results/2026-11-20-game-cooked.md), all on one machine with the
launcher's UE 5.9, without a renderer:

- **Python**: the Python game interpreted (Python 3.11) by `UnrealEditor-Cmd.exe -game`, uncooked.
- **Blueprint editor**: the Blueprints in the editor's Blueprint virtual machine, in a Play-In-Editor session
  of a headless editor. The editor compiles Blueprints with debugging data (tracepoints in the bytecode).
- **Blueprint cooked**: the same Blueprints cooked into a packaged Win64 Development build, run by the engine's
  precompiled `UnrealGame.exe` (`-nullrhi -UseFixedTimeStep -FPS=60`). The cook compiles Blueprints without
  debugging data. It is still the Blueprint virtual machine: UE 5 has no nativization.

All 53 checksums agree on all three sides. Time per call over Python's, by the report's kind of work:

| Kind of work | Blueprint editor / Python | Blueprint cooked / Python | Editor / cooked |
| --- | ---: | ---: | ---: |
| Loops (`empty`, `base_xy`, `base_player`) | 21x to 145x | 1.7x to 12x | 8.0x to 20x |
| Level queries and geometry | 14x to 43x | 4.3x to 13x | 2.1x to 4.3x |
| Animation and sprites | 6.1x to 101x | 2.9x to 28x | 2.1x to 5.7x |
| Scans over the map's lines and things | 31x to 157x | 4.6x to 33x | 3.2x to 7.9x |
| Monster AI and pathfinding | 1.7x to 31x | 0.8x to 6.4x | 2.1x to 5.5x |
| Calls into the engine (traces, sprites, materials, mesh sections, aim, blast) | 1.1x to 13x | 0.8x to 2.8x | 1.3x to 4.8x |
| Player state: `pickup`, `hurt` | 1.9x to 2.2x | 0.4x to 0.6x | 3.5x to 4.2x |
| Level setup: `plan_movers`, `build_portals`, the level's `build`, `restart` | 1.6x to 42x | 1.0x to 13x | 1.7x to 4.5x |
| Menus, console and saves | 3.1x to 106x | 0.7x to 22x | 2.3x to 4.8x |

The cooked Blueprints run 1.3x to 20x faster than the same Blueprints in the editor, 3.7x for the median
function; the gap is smallest where the time goes to the engine (mesh building, line traces) and largest on the
bare loops (`empty` 20x, `base_player` 12x). Below 1x, the cooked Blueprint is faster than the Python game: line
traces (`sees`), mesh sections (`refresh_door`), the player state (`pickup`, `hurt`) and a save's `snapshot`
(0.7x: the port copies fields into structs of a SaveGame object, Python builds a dict and makes it fit JSON).
Among the menus, the console and the saves, string work (the menu's rows, the console's line and its cheats)
runs 21x to 36x slower than Python in the editor and 5.6x to 9.8x cooked; a scan over every sector
(`secret_total`) 106x and 22x.

Whole frames, the game's own work in milliseconds per frame (median of five runs; the runs of each side are
within about 4% of each other):

| Part | Python | Blueprint editor | Blueprint cooked | Editor / Python | Cooked / Python |
| --- | ---: | ---: | ---: | ---: | ---: |
| Game mode `tick` | 0.119 | 1.117 | 0.189 | 9.4x | 1.6x |
| 29 monsters' `tick` | 0.529 | 4.411 | 0.892 | 8.3x | 1.7x |
| Other actors' `tick` (about 23 a frame) | 0.114 | 1.767 | 0.327 | 15.5x | 2.9x |
| Marine `tick` | 0.004 | 0.024 | 0.004 | 6.3x | 1.0x |
| **Total** | **0.768** | **7.315** | **1.415** | **9.5x** | **1.8x** |

The game mode's tick now includes the invulnerability tint (`update_view`) on both sides. The Python one also
includes 0.029 ms of work the port does not have yet (replicating the level and the player state). The scene
ends in the same state on all three sides in every run: kills, monsters' health, the generator's state, and the
monsters' positions to within 0.1 map unit (the editor and cooked runs end with every monster at most 0.081 map
units from the Python runs').

Two fixes came out of the port and went into both games afterwards (the Python game's are on its branch
`t3/blueprint-benchmark`): a monster's tick read two positions it never used, and loading a save lost the
powerups' remaining time. [Measured again with them](bench/results/2026-11-20-game-cooked-after-fixes.md), all
53 checksums still agree and the frame takes 0.752 ms in Python, 7.300 ms in the editor and 1.412 ms cooked
(the monsters' ticks 0.511, 4.392 and 0.884 ms).

The Python side is not a packaged game either: it runs in the editor's executable in `-game` mode. A few of the
functions run once by the same runner in an uncooked `UnrealEditor-Cmd.exe -game` came out between the editor
and the cooked figures (`empty` 0.42 us, `targets` 208 us, `think` 21 us a call), so not all of the editor's
overhead is Play-In-Editor; that run is not part of the report.

`tests/smoke.py` wants an editor started the usual way: in one started with `-UseFixedTimeStep`, its
starting-floor check finds the marine 32 units too high (not investigated).

## Trademarks

DOOM is a trademark of id Software / ZeniMax Media. This project is not affiliated with or endorsed by them, and
contains none of their data.
