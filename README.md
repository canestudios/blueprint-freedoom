# Doom on Blueprints

The Blueprint twin of [unrealpy-freedoom](https://github.com/canestudios/unrealpy-freedoom): the same game,
function by function and with the same names, written as Unreal Engine Blueprints instead of Python. It
exists to measure one thing: how fast the same logic runs in each language.

`main` is a UE 5.8 project. The Blueprints are generated with UE 5.9 on the `experiment/wasm` branch and
converted for 5.8 ([Build](#build)).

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
its graphs written the way Blueprints are meant to be written ([Blueprint idioms](#blueprint-idioms)). The engine
is UE 5.8 and UnrealPy its UE 5.8 build from cogitator's `t3/unrealpy-multiple-python-versions` at 6560d27.
Measured on a laptop with a 13th Gen Intel Core i7-13650HX (14 cores, 20 threads) and 64 GB of DDR5-4800 RAM;
nothing is drawn, so no GPU takes part. On UE 5.9 (`experiment/wasm`, UnrealPy from cogitator's `feat/wasm`) the
[same benchmark](bench/results/2026-11-25-shipping.md) gave 0.85, 0.67 and 1.16 ms a frame. What the numbers say:

- **Game logic runs faster in UnrealPy.** A whole frame of the game, every monster hunting, takes 0.88 ms in
  UnrealPy and 1.18 ms as Blueprints. Work that stays inside the game's own code (map scans, animation tables,
  pathfinding, string work, plain loops) takes 2× to 8× longer as Blueprints: `weapon_frame` 7.4×,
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
  of the Python game. Writing them as Blueprints are meant to be written ([Blueprint idioms](#blueprint-idioms))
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
| Translator (typed Python source to Blueprint assets, through the editor's MCP server) | works |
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

### Blueprint idioms

The graphs do those steps the way a Blueprint does them, not the way Python's interpreter does.

Reading data:

- **Arrays are read in place.** `items[i]` is a **Get (a ref)**, and a loop that only reads its array (also
  the loop of a generator or a comprehension) is a For Each Loop whose element pin is left unwired, its index
  feeding a Get (a ref): the loop reads each struct or string where it lies. A loop that changes a struct
  element, rebinds its variable or keeps it after the loop copies the element, as Python's list of values here
  needs. A loop over objects copies each one: Get (a ref) fetches an object with a call that copies it at every
  read, so one copy per turn is the cheaper way.
- **The level's data is read where it lies.** `sector = data.sectors[i]`, where the map's data is only read
  afterwards, is a wire from the Get (a ref), not a local holding a copy, as long as nothing its index or the
  map data reads may change before the last read (no assignment, no call to a function that may change such a
  member). Most of these reads qualify; a few stay copies (a vertex swapped with another, a sector read around
  calls that could load another map). An element assigned to a local elsewhere is a copy there.
- **An engine struct is broken once.** A Vector's or a Rotator's members come from one Break node that the
  block's statements share, as a struct of the sources does, not from a member read each time; so do the outputs
  of a pure engine function that breaks a value (`BreakHitResult(hit).Location`).
- **Identifiers are Names**: the kinds of moving sector (`door`, `floor`, `ceiling`) and the actions of the
  special lines (`lift`, `crush`...), which a Name compares and copies as a number.
- **Constant tables are Class Defaults.** The module tables of plain numbers, booleans and strings (56 of
  them) are written out as the game instance's Class Defaults, not built by statements at start.
- **A list kept in a table of constants is an object** (`FrameList`, `ActionList`, `FlashList`): a Map gives
  a struct value out as a copy, an object as a reference. A loop over such a list keeps the object in a local, so
  that the Map lookup does not run again at every turn. The lists that the game fills in a Map as it runs stay
  structs (`IntList`, `ButtonList`): a key not there yet reads as an empty list, as Python's `get(key, [])`
  gives. The BSP nodes' lines are reals, as their only use is real arithmetic.
- **The game instance is cast once per call.** The module tables live on `DoomGlobals`; a function that reads
  them casts the game instance into a local at its start instead of at every read.

Control flow:

- **An expensive condition is behind a Branch.** Blueprint's AND and OR evaluate every operand; an operand that
  calls string, container search or engine functions is skipped by a Branch when the ones before it decide,
  as Python's `and`/`or` skip it. `if a and b:` without an `else` is a Branch inside a Branch, and a
  conditional expression whose options make such calls is a Branch, not a Select (which evaluates both).
- **A chain of `elif`s on one value is a Switch**: Switch on Name, or Switch on Int where the cases are
  consecutive numbers.
- **A cast that is checked is a Cast node**: `x = cast(T, y)` followed by `if x is None: return`,
  `if x is not None [and ...]: ... [else: ...]` or `if x is None: ... else: ...` takes the Cast node's Cast Failed
  pin to what runs when y is not a T. The Cast node fails where Python's `is None` would hold; an actor
  destroyed and not yet collected still casts, as it is still not `None` in Python (`valid(x)` checks that).
- **A loop over a dict or a set is For Each Loop (Map) or (Set)** where the function has no outputs, the loop
  has no `break` or `return` and does not change the container (the node reads it by position at every turn),
  and its variables are only read and are numbers, Names, booleans or objects. The node gives the key and the
  value through a call at every read: when the body calls a function, which could change the map, they go into
  locals at the start of each turn, as Python binds them. Elsewhere, a dict loop takes the map's Keys and Values
  once and reads them by index.

Functions and classes:

- **Construction and defaults are the engine's.** A class's `post_init` is its Construction Script (the
  engine runs the parent's first), and the values its variables start with are its Class Defaults. A local
  starts empty on every call, so a local's first assignment makes no node when it sets zero, `""`, `None` or
  an empty container outside a loop, and a container the translator fills (a comprehension, a slice) is not
  emptied first outside a loop.
- **Engine events hold their code** (BeginPlay, EndPlay, the overlaps) where it needs no local variables;
  otherwise the event calls the method's function. Every `tick` is a function the Tick event calls: the
  benchmark calls each actor's tick as the engine would, and an event cannot be called from another Blueprint.
- **Fewer nodes for the same steps.** Arithmetic on literals is one literal, `not (a == b)` is a `!=`, and
  an operand that a statement reads twice is computed once: in Python's `%` on reals, the middle of
  `a < b < c`, the subject of `x in (a, b)` and `x in range(a, b)`.

What the editor shows:

- **The source's comments are comment boxes**: a comment box starts at the statement below the comment and
  runs to the next comment of its block or the block's end. A function's docstring is its tooltip, a variable's
  comment its tooltip.
- **Functions and variables are sorted by module** (their Category), a `_name` function that only its own
  Blueprint calls is Private, and a method that changes nothing of its object (37 of them) is Const.

The translator writes the graphs in Epic's Graph DSL (the `BlueprintToolsets` plugin) and applies them through
the editor's MCP server (`ModelContextProtocol` plugin); the generated DSL of every function is kept in
`Saved/pybp/dsl` for reading. `.uasset` files are committed so the project opens without a build. The Graph DSL
comes with UE 5.9, so the translator runs on `experiment/wasm`, and `main`'s assets are converted from there.

Where Blueprints cannot follow Python, the port does the nearest thing:

- **No multiple inheritance**: in Python, `LevelRuntime` is a mixin of the engine's game mode (`DoomHangarMode`,
  the simulation) and of the engine's game state (`DoomGameState`, a client's level). Here `LevelRuntime` is an
  actor class and both derive from it: the engine's game mode, `DoomGame`, is a shell that spawns
  `DoomHangarMode` (an actor that never replicates) and then `DoomGameState` (a replicated, always relevant
  actor; the engine keeps its own plain game state). A client has no `DoomHangarMode`, so `mode_now()` returns
  the `DoomHangarMode` where there is one and the `DoomGameState` otherwise, typed `LevelRuntime`, as the Python
  game's is a game mode or a game state. What both need is on `LevelRuntime` as in Python (`match`, `marines`,
  `everyone_dead`, `aim_direction`, `sound`, `effect`...); code that only runs in the simulation casts the
  runtime to `DoomHangarMode` where Python calls the game mode's methods through it (the menus' single-player
  screens, damage, a server's remote calls). The level's totals and flags that Python's game state declares
  again as replicated properties are declared replicated once, on `LevelRuntime` (a Blueprint child cannot
  re-declare its parent's variable); the game mode's copies never replicate since it is not a replicated
  actor, and `publish` copies them into the game state's.
- **The host's options**: Python reads `DOOM_MATCH`, `DOOM_FRAGLIMIT`, `DOOM_TIMELIMIT`, `DOOM_MONSTERS` and
  `DOOM_MAP` from the environment (and `key=value` arguments of `host`). A Blueprint cannot read the environment:
  the options are the `key=value` options of the host's map URL (`?listen?match=deathmatch?fraglimit=10`),
  which `DoomGame` hands to `net.apply_args`. Likewise `DOOM_LIGHTING` is the command line's `-DOOM_LIGHTING=`,
  and the lit mode's tuning variables (`DOOM_LIGHT_UNIT`...) are their defaults.
- **Remote calls and RepNotify**: a remote call is a custom event that calls the method's body
  (`<name>_body`); a RepNotify variable's `OnRep_<name>` calls the Python callback only on a client, where the
  engine calls it for a native property (see `tools/pybp/README.md`). Sets cannot replicate in either game:
  the weapons and keys go as `weapon_bits` and `key_kinds_rep`, as in Python. A monster's `facing` is one
  replicated variable, where Python keeps the server's value and a replicated copy (`facing_rep`).
- **Structs are values**: what Python changes in place through a dict (doors, floors, ceilings) is an object
  class (`records.py`); read-only map data is structs.
- **No containers inside containers**: a list kept in a map is wrapped in an object (`FrameList`) or a struct
  (`IntList`); see [Blueprint idioms](#blueprint-idioms).
- **No file or JSON reading**: maps are baked into `MapData` assets by `tools/bake.py`.
- **Python built-ins** written in C (`heapq`) are Blueprint functions here (`pylib`): those rows of the
  benchmark compare Blueprint against C.
- **Saves are the engine's on both sides**: a save is a `SaveGame` object (`DoomSave`) that `SaveGameToSlot` keeps
  in `Saved/SaveGames/<data set>-slot-<n>.sav`, as in the Python game (`savegame.py`). The slots (0 the autosave
  at level start, 1-5 the menu's, 5 the quick save), the content (the same fields, `snapshot` in `campaign.py`)
  and the refusal of a save made for other game data (`source_sha256`), another map or skill are the same. The
  Python game keeps its dicts as lists of structs (UnrealPy properties have no maps) and the `random` module's
  625-word state; this one keeps maps and its generator's single number, so the files are not interchangeable.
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

## Network game

Co-op, deathmatch and altdeath as the Python game plays them (its README's "Co-op" and "Deathmatch": the server
simulates, the clients build the level from their own copy of the map and show what replicates).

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
this machine (RTX 4060, DirectX 12 SM6, ray tracing tier 1.1) and, but for the screenshots, in an editor without a
renderer given the same settings. [`docs/screens`](docs/screens) has its shots: `lit-1-game` (the lit look: the
ceiling lamps light the room, corners fall dark), `lit-2-sliders` (world brightness x3, lights x0.25, +0.5 EV),
`lit-3-classic` (after the switch: the flat look, as `03-game-firing`) and `lit-4-again`.

The engine's own defaults target DirectX 12 SM5 only, where ray tracing is off ("Ray tracing is disabled. Reason:
not supported by current RHI"): the lit look needs SM6 as well (`-sm6`, and SM6 among the targeted shader
formats, which the `-ini:` argument adds).

- **Python's `Rig` and its dict entries** are objects (`LightRig`, `LightEntry` in `records.py`); its lights are
  keyed by the thing itself where Python keys them by `id(thing)`, and a thing's flicker is seeded by a count of
  the things lit so far where Python uses `id(thing)` (an arbitrary number in both).
- **The sky light** is `DoomSkyLight`, an actor whose sky light component has Python's sky distance threshold
  (15000) on its template: a Blueprint can read that property, not write it.
- **A billboard's materials** are swapped through its material slots (Python rebuilds each sprite element with
  the new material), and the exposure volume's members are set with their override flags, which a Blueprint
  sets with the member.

The glowing panels' light colour (`panel_colour`) is measured from each texture's PNG in Python; a Blueprint
cannot read a PNG, so `tools/bake.py` measures it the same way and keeps it in the data set's manifest
(`python tools/bake.py freedoom1 --manifest --no-copy` adds it to an existing bake).

## Requirements

- Unreal Engine 5.8 (Windows), launcher install.
- A checkout of unrealpy-freedoom with the Freedoom data set imported by UE 5.8 (see its README, “Import”).
  The bake reads the extraction from `Content/Python/unrealpy/doom_local_freedoom1` and the imported assets
  from `Content/FreedoomLocal`. The tools look for a sibling checkout by default and accept `--source`
  for a checkout elsewhere.
- Python 3.11+ for the tools (standard library only).
- To change the Blueprints: UE 5.9 as well, and Visual Studio (see below).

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
the editor log for Blueprint script errors. The docstring lists what is adapted or left out, and why.

```powershell
python tests/net.py                  # a listen server and a client in one Play-In-Editor session (minutes)
```

The network test checks, on both machines, what the Python README promises: the client builds the level from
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
(`--source`, the one next to this one by default) whose plugins are UnrealPy's UE 5.8 builds and whose data set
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
  6c7d66b), and `typing_extensions` comes from canestudios' fork (`4.16.0+cython.1`), whose 4.16.0 raised at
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

### Earlier results

Before the Shipping builds, the Python side was the editor's executable running the game's source
(`bench/run_python.py`) and the packaged Blueprints a Development build (`bench/run_cooked.py`), stepping by
1/60 s. They are kept as they were measured.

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
(0.7x: the port copied fields into structs of a SaveGame object, Python built a dict and made it fit JSON).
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

Two fixes came out of the port and went into both games afterwards: a monster's tick read two positions it never
used, and loading a save lost the powerups' remaining time. [Measured again with them](bench/results/2026-11-20-game-cooked-after-fixes.md), all
53 checksums still agree and the frame takes 0.752 ms in Python, 7.300 ms in the editor and 1.412 ms cooked
(the monsters' ticks 0.511, 4.392 and 0.884 ms).

**With the network game and the lit mode** (2026-11-21, [full report](bench/results/2026-11-21-game-cooked.md)):
five functions of the new parts join the list, 58 in all, and all 58 checksums agree on all three sides. Time per
call over Python's:

| Function | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python |
| --- | ---: | ---: | ---: | ---: | ---: |
| `geometry.mover_values` (203 moving sectors of E1M1) | 11.5 | 954 | 206 | 83x | 18x |
| `campaign.intermission_stats` (one marine) | 10.2 | 695 | 150 | 68x | 15x |
| `lighting.surface_normals` (64 polygons) | 726 | 19,672 | 2,644 | 27x | 3.6x |
| `lighting.sector_factor` | 0.152 | 4.94 | 1.08 | 32x | 7.1x |
| `lighting.hash_noise` | 0.072 | 2.30 | 0.47 | 32x | 6.4x |

The whole frame now has the port's network state on both sides (`publish` mirrors the level into the game state
every frame, `sync` encodes each player state), which the Python figures above already had. It takes 0.815 ms in
Python, 9.183 ms in the editor and 1.784 ms cooked (11.3x and 2.2x); the game mode's tick alone 0.132, 2.845 and
0.517 ms, most of the port's increase being `publish`'s `mover_values`, which reads every door, floor and ceiling
each frame (Python's `publish` costs 0.03 ms). The scene still ends in the same state on all three sides.

The Python side is not a packaged game either: it runs in the editor's executable in `-game` mode. A few of the
functions run once by the same runner in an uncooked `UnrealEditor-Cmd.exe -game` came out between the editor
and the cooked figures (`empty` 0.42 us, `targets` 208 us, `think` 21 us a call), so not all of the editor's
overhead is Play-In-Editor; that run is not part of the report.

`tests/smoke.py` wants an editor started the usual way: in one started with `-UseFixedTimeStep`, its
starting-floor check finds the marine 32 units too high (not investigated).

## Trademarks

DOOM is a trademark of id Software / ZeniMax Media. This project is not affiliated with or endorsed by them, and
contains none of their data.
