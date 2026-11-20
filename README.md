# Doom on Blueprints

The Blueprint twin of [unrealpy-freedoom](https://github.com/canestudios/unrealpy-freedoom): the same game,
function by function and with the same names, written as Unreal Engine 5.9 Blueprints instead of Python. It
exists to measure one thing: how fast the same logic runs in each language.

This project is Blueprint-only: no C++ module, no UnrealPy. **It ships no Doom data**; the data set is imported
in unrealpy-freedoom and brought over (below).

## Status

The port is in progress. The single-player game runs: E1M1 starts in Play-In-Editor and `tests/smoke.py`
passes. What is here today:

| Part | State |
| --- | --- |
| Translator (typed Python source to Blueprint assets, through the editor's MCP server) | works |
| Data layer: structs, tables, baked maps | done |
| `rules`, `animation`, `visual`, `dataset`, `common` (logic) | ported |
| `level`: sector queries; `mode`: pathfinding, noise; `specials`: planning | ported |
| Benchmarks against the Python game | 46 functions and a whole-frame scene, all results equal, in the editor and in a packaged game |
| Packaging (Win64, launcher engine, no C++) | works (`bench/run_cooked.py` packages into `Saved/StagedBuilds`) |
| Level geometry, sprites, items, barrels, effects | ported, runs (every Freedoom map builds) |
| Marine, controller, player state, weapons, projectiles | ported, runs (keyboard and mouse input untested) |
| Monsters: waking, hunting, attacks, infighting | ported, runs |
| Doors, lifts, floors, exits, teleports, crushers | ported, runs (teleports untested) |
| Screen: a text status line and a title screen (Enter starts) | ported, untested (the test editor has no renderer) |
| Status bar, automap, full menus, cheat console, saves, lighting, networking | not yet |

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
waking up, crushers and restarting; and it fires every weapon once. Each step searches the editor log for
Blueprint script errors. The docstring lists what is adapted or left out, and why.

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

- **Function by function.** `bench/benches.json` lists 46 functions, grouped by the kind of work.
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

All 46 checksums agree on all three sides. Time per call over Python's, by kind of work:

| Kind of work | Blueprint editor / Python | Blueprint cooked / Python | Editor / cooked |
| --- | ---: | ---: | ---: |
| Loops, level queries, animation tables, sprite lookups | 13x to 113x | 1.6x to 27x | 2.7x to 13x |
| Scans over every line, sector, mover or object of the map | 33x to 160x | 4.6x to 33x | 3.2x to 8.4x |
| Monster AI and path search, apart from the two below | 5.4x to 32x | 1.3x to 6.6x | 3.1x to 5.6x |
| Monster AI that is mostly a line trace: `sees`, `look` | 1.7x to 3.1x | 0.8x to 1.0x | 2.1x to 2.9x |
| Calls that are mostly engine work: traces, sprites, materials, aim, blast | 2.3x to 13x | 1.0x to 2.7x | 2.3x to 4.9x |
| Building mesh sections: `refresh_door`, the level's `build` | 1.1x to 1.6x | 0.8x to 0.9x | 1.4x to 1.7x |
| Player state: `pickup`, `hurt` | 1.7x to 2.1x | 0.4x to 0.6x | 3.4x to 4.1x |
| Level setup: `plan_movers`, `build_portals`, `restart` | 5.7x to 44x | 1.3x to 13x | 2.5x to 4.5x |

The cooked Blueprints run 1.4x to 13x faster than the same Blueprints in the editor, 4x for the median
function; the gap is smallest where the time goes to the engine (mesh building, line traces) and largest on the
bare loops (`empty` 13x, `base_player` 11x). Below 1x, the cooked Blueprint is faster than the Python game.

Whole frames, the game's own work in milliseconds per frame (median of five runs; the runs of each side are
within about 2% of each other):

| Part | Python | Blueprint editor | Blueprint cooked | Editor / Python | Cooked / Python |
| --- | ---: | ---: | ---: | ---: | ---: |
| Game mode `tick` | 0.122 | 1.130 | 0.189 | 9.3x | 1.5x |
| 29 monsters' `tick` | 0.540 | 4.499 | 0.904 | 8.3x | 1.7x |
| Other actors' `tick` (about 23 a frame) | 0.118 | 1.753 | 0.330 | 14.9x | 2.8x |
| Marine `tick` | 0.004 | 0.024 | 0.004 | 6.6x | 1.1x |
| **Total** | **0.784** | **7.385** | **1.430** | **9.4x** | **1.8x** |

The Python game mode's tick includes 0.038 ms of work the port does not have yet (replicating the level and
the player state, the invulnerability tint). The scene ends in the same state on all three sides in every run:
kills, monsters' health, the generator's state, and the monsters' positions to within 0.1 map unit (the editor
and cooked runs end with every monster at most 0.081 map units from the Python runs').

The Python side is not a packaged game either: it runs in the editor's executable in `-game` mode. A few of the
functions run once by the same runner in an uncooked `UnrealEditor-Cmd.exe -game` came out between the editor
and the cooked figures (`empty` 0.42 us, `targets` 208 us, `think` 21 us a call), so not all of the editor's
overhead is Play-In-Editor; that run is not part of the report.

`tests/smoke.py` wants an editor started the usual way: in one started with `-UseFixedTimeStep`, its
starting-floor check finds the marine 32 units too high (not investigated).

## Trademarks

DOOM is a trademark of id Software / ZeniMax Media. This project is not affiliated with or endorsed by them, and
contains none of their data.
