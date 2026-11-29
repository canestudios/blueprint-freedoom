# How the port is written

The [README](../README.md#how-the-blueprints-are-written) says how the Blueprints are generated from
`Blueprints/doom/*.py`. This page is the detail: the idioms the generated graphs use, and what the port does where
a Blueprint cannot do what the Python game does.

## Blueprint idioms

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

## Where Blueprints cannot follow Python

There the port does the nearest thing:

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
  engine calls it for a native property (see [tools/pybp](../tools/pybp/README.md)). Sets cannot replicate in either game:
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

## Lit mode

What the lit (Lumen) mode does differently from Python's `lighting.py`:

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
