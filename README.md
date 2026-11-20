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
| Micro-benchmarks, with the same loops on the Python game | 21 functions, all results equal |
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

`bench/benches.json` lists the functions. `Blueprints/doom/bench.py` and `bench/python_bench.py` run the same
loop over each one, on the same map and inputs, and return the time and a checksum of the results.

```powershell
python bench/blueprint_bench.py      # in a Play-In-Editor session of the running editor
python bench/run_python.py           # starts the Python game (unrealpy-freedoom, untouched) and runs its side
python bench/compare.py              # the table, and Saved/bench/report.md
```

Each time is per call, net of the loop that drives it (the `base` loop named for it). A checksum that
differs fails the comparison: the benchmark is also the parity test of the port.

Both sides run in the same executable (`UnrealEditor`, uncooked): the Python game interpreted, the Blueprints
as the editor compiles them. Results are in [`bench/results`](bench/results).

## Trademarks

DOOM is a trademark of id Software / ZeniMax Media. This project is not affiliated with or endorsed by them, and
contains none of their data.
