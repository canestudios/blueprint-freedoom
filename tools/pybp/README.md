# The Blueprint sources and their translator

`Blueprints/doom/*.py` is the game. Each file is one module of the Python game (unrealpy-freedoom,
`Content/Python/gameplay/doom`) written again in a typed subset of Python. `tools/build.py` parses the files with
`ast` and turns them into Blueprint assets under `/Game/DoomBP` through the editor's MCP server.

`tools/build.py` writes the graphs with UE 5.9's `BlueprintToolsets` (the Graph DSL), so it runs on the
`experiment/wasm` branch; `main` is a UE 5.8 project whose assets are converted from there
([tools/downgrade](../downgrade/README.md)). On `main`, `python tools/build.py --check` still translates.

The rule of the port: **same names, same logic, same order of steps**. A function here should read like its
Python original with types added. Where a Blueprint cannot do what Python does, do the nearest thing and say
so in a comment at that place.

## What becomes what

| Source | Blueprint |
| --- | --- |
| top-level `def` | a function of the module's function library, `/Game/DoomBP/<module>` |
| `class X(Struct)` | a user-defined struct, `/Game/DoomBP/structs/X` |
| `class X(Parent)` | a Blueprint class `/Game/DoomBP/X`; `Parent` is an engine class or a class of the sources |
| annotated class field | a variable of the class; `name: T = value` gives it that value in the Class Defaults |
| `name = component(Class, parent="Other", prop=value)` | a component (the properties are set on its template) |
| `prop = Value` in a class body | a class default: an engine property (`default_pawn_class = DoomMarine`) or a variable of a parent class (`ticks = True`) |
| `NAME = 3` / `NAME: float = 1 / 35` at module level | a constant, written into the graphs as a literal |
| `NAME: dict[...] = {...}`, `NAME: Global[T] = value` at module level | a variable of the game instance (`DoomGlobals`), named `<module>_<NAME>`; a list, set or dict of numbers, booleans and strings is its Class Default |
| any other module-level statement | a line of the module's generated `init_tables()`, run when the game starts |

## Replication and remote calls

| Source | Blueprint |
| --- | --- |
| `name: T = replicated(value)` | a variable replicated to the clients, `value` its Class Default |
| `name: T = rep_notify(value, "callback")` | a RepNotify variable; its `OnRep_<name>` function calls `self.callback()` on a client |
| `@server`, `@client` or `@multicast` on a method, with `@reliable` or without | a remote call: a custom event with the engine's net flags (Run on Server, Run on Owning Client, Multicast; Reliable) |

A remote call is a custom event named as the method, with its parameters; an event has no local variables, so
the method's body becomes the function `<name>_body`, which the event calls. Callers call the method by its name
and the engine routes the call. Neither the Graph DSL nor editor Python can set a custom event's net flags: the
build pastes the event as node text (`EditorAssetLibrary.ImportNodesFromText`, the editor's paste) with its
`FunctionFlags`, before the events document gives it its parameters and body; it reads the flags back from the
node's exported text and pastes the event again when they differ. A remote call returns nothing.

The engine calls a native property's RepNotify on clients only; a Blueprint also calls it where the variable is
set, the server included. `OnRep_<name>` therefore calls the source's callback only where the actor has no
authority, as the Python game's callbacks run. A child class cannot declare its parent's variable again (Python's
`DoomGameState` re-declares the level's totals as replicated properties): declare it replicated where it is first
declared. Every source class that replicates turns replication on for its instances itself
(`net.replicate`, as the Python game does).

Methods named after engine events (`EVENTS` in `model.py`: `begin_play`, `tick(delta_seconds)`, `end_play`,
`receive_draw_hud(size_x, size_y)`, `actor_begin_overlap(other)`, `actor_end_overlap(other)`) are the event's own
code in the event graph when no source calls them and their body needs no local variable (an event graph has
none); otherwise the event calls the method's function. `tick` is always a function: the benchmarks call it.
`post_init` is the class's Construction Script itself: the engine runs the parent classes' first, so its
`super().post_init()` (which a child's `post_init` must call first) makes no node. Its constant assignments belong
in the Class Defaults (`name: T = value`). A method that a parent class of the sources also has is a Blueprint
function override; `super().method()` calls the parent's.

## Types

`int`, `float`, `bool`, `str`, `Name`, `list[T]`, `dict[K, V]`, `set[T]`, `Class[T]`, struct and class names
(of the sources or of the engine: `Vector`, `Actor`, `MaterialInstanceDynamic`...), engine enums (`EMovementMode`).
A function returns one value or a `tuple[...]` (several output pins); there are no tuple values otherwise.

A container cannot hold a container: wrap the inner one in an object class where a table of constants holds
it (`FrameList` in `data.py`: a map gives a struct value out as a copy, an object as a reference), or in a struct
where the game fills the map as it runs (`IntList`: a key not there yet reads as an empty list, as Python's
`get(key, [])` gives, where an object would be `None`).
Parameters of container type are passed by reference.

**Structs are values.** `x = self.things[i]` copies. What the Python game changes in place through a dict
is an object class here (`records.py`). Changing a member of a struct that sits inside a container
(`self.graph[a].items.append(x)`, `face.side.x = 1`) is translated as copy, change, store back.

## Statements and expressions

Supported: assignment (also `a, b = f()`, `a, b = b, a`, `a, b = (x, y) if c else (z, w)`, and a struct of the
sources unpacked into its fields in order: `w, h, ox, oy = sprites[key]`), `if`/`elif`/`else`, `for` over
`range`, a list, a tuple, a string (its characters), `enumerate(list[, start])`, a set, a dict, `d.items()`,
`d.values()`; `while`, `break`, `continue`, `return`, `del d[k]`, augmented assignment, f-strings (format specs:
`+`, `0<n>` digits, `d`, `.<n>f`), conditional expressions, `and`/`or`/`not`, comparisons, `is` (`is None`, or two
objects), `in` (also `in range(a, b)`), `len abs min max int float str bool round reversed set list`, `math.*`,
list/dict/set/str methods (see `compile.py`; `set.update`, `dict.update(name=value)`), slices of strings and
lists (a list slice is a new list filled by a loop), `[*a, b]`, list and dict comprehensions with one `for` (the
target needs a declared type), `any`/`all`/`sum` over a generator (a sum of truth values counts them), one value
of a call that gives several (`slider_position(key)[1]`). A tuple of values is a list.

Not supported: nested functions and lambdas, `try`, tuple values (other than as lists), `for a, b in list` (read
the struct's fields in the body), `min`/`max` of a list (write the loop), generators, slices with a step, `zip`.

A few Python built-ins are close, not equal: `split()` without a separator splits at spaces only (not tabs and
newlines), a zero-padded format counts digits without the sign, and number formats follow the current culture
(the game formats no number that a culture would group or give another decimal mark, except in a culture whose
decimal mark is not a point).

A local's type is the type of its first assignment; annotate it when that is `None` or an empty container
(`best: DoomMarine = None`, `found: list[int] = []`).

Helpers of the dialect:

| Helper | Meaning |
| --- | --- |
| `Owner.Function(target, arg, Pin=value)` | an engine function by its authored name (`Actor.K2_GetActorLocation(a)`); positional arguments follow the pin order, keywords are pin names |
| `Owner.Function(...).Pin` | one output of a node that has several (`GameplayStatics.BreakHitResult(hit).HitActor`) |
| `obj.Property` | an engine property (`movement.MaxWalkSpeed = 500.0`); its type is unknown to the translator |
| `cast(Type, x)` | a pure cast: the object, or `None` when it is not one. `x = cast(T, y)` followed by `if x is None: return ...`, `if x is not None [and ...]: ... [else: ...]` or `if x is None: ... else: ...` is the Cast node, its Cast Failed pin taking what runs when `y` is not a `T` (an actor destroyed and not yet collected still casts, as it is not `None` in Python; `valid(x)` checks that) |
| `isinstance(x, Type)` | whether the cast succeeds |
| `as_(Type, x)` | tells the translator the type of `x`; makes no node |
| `valid(x)`, `x is None` | `IsValid` |
| `spawn(Class, location, rotation)` | spawns an actor (always, even where it overlaps) |
| `X()`, `X(a, b, field=c)` for an object class of the sources | constructs the object and sets the fields given, in order or by name (`outer=` names its outer) |
| `X(a, b, field=c)` or a tuple where a struct is expected | makes the struct |
| `make(EngineStruct, Member=value)` | makes an engine struct |
| `EEnum.Value` | an enum value (`EDrawDebugTrace.None_` for `None`) |
| `d.find(key)` | `(value, found)` in one lookup |
| `"Enter"` where a `Key` is expected | the key of that name (a Blueprint cannot make a key from a name at run time: write it as a literal) |

Engine functions are looked up in the editor the first time (the DSL's `Schema`) and cached in
`tools/api_cache.json`. Use `FindNodeReferences` to find an authored name:
`python tools/ue_mcp.py call BlueprintToolsets.BlueprintDslToolset FindNodeReferences '{"assetPath":"/Game/DoomBP/common.common","query":"line trace"}'`
(in Git Bash set `MSYS_NO_PATHCONV=1` first, or `/Game/...` is rewritten as a Windows path).

## How a function is translated

- A Python local is a Blueprint local variable, except where it only names a value read in place (a map data
  element, a cast's result, the variable of a loop that only reads it: those are wires); a parameter that the
  body assigns gets a local copy.
- A local named like a member of its class (or of the engine's actor classes) gets the suffix `_l`.
- Expressions are trees of pure nodes. A call with an exec pin (every function of the sources, and impure
  engine functions) is lifted out, in evaluation order, into a statement before the one that uses its result.
- `a and b` / `a or b` become a branch when evaluating `b` may run a call or fail (a member of an object
  that may be `None`, an index, a division), or calls string, container search or engine functions:
  Blueprint's `AND` evaluates both sides. `if a and b:` without an `else` is a Branch inside a Branch. A
  conditional expression is a Select, or a branch when an option calls such functions (Select evaluates both).
- `if x == a: ... elif x == b: ...` on one Name, or on one int whose cases are consecutive numbers, is a Switch
  (at least two cases, each value once, a subject that calls nothing).
- An element of an array is read with Get (a ref): `items[i]`, and the variable of a loop that only reads it
  (the loop is then a For Each Loop whose element pin is left unwired, its index feeding a Get (a ref)); the
  loops the translator makes for generators and comprehensions too. A loop whose variable is rebound, keeps its
  value after the loop (also into a loop around it that binds the same name), or changes a member of a struct
  element copies the element into a local (For Each), as does a loop over objects or classes (Get (a ref) gets
  those with a call that copies at every read).
- A loop over a list held by an object that a lookup or a call gives (`TABLE[key].frames`) keeps the object in
  a local first: the lookup is a pure node, which would run again at every turn and every read.
- `x = data.items[i]`, where `items` belongs to the map's data (`MapData`), `x` is a struct only read by the
  statements after this one in its block, and every other binding of `x` comes before its own reads: `x` is a
  wire from the Get (a ref), not a local holding a copy. The index may read names, members, literals,
  arithmetic and other map data elements. Following the statements in the order they run (a loop body twice),
  nothing that the index or the array's path reads may change before a read of `x`: no assignment to those
  variables or members (nor to what another element read in place that the index uses depends on), no
  container method on them, and no call to a function that may assign a member of that name, by name over the
  whole program (a call to the engine counts as running any engine event).
- A loop over a dict or a set is For Each Loop (Map) or (Set) in a function without outputs, when the loop has
  no `break` or `return`, does not change the container, and its variables are only read and are not structs,
  strings or containers. The node gives the key and the value through a call at every read: when the body calls
  a function of the sources or an engine function with an exec pin, they are stored in locals at the start of
  each turn. Its body ends with `(return)`: in a graph without a result node that only ends the chain, where
  the Graph DSL would otherwise wire the body's end on to the statements after the loop. Any other dict loop
  reads the map's Keys and Values arrays, taken once, by index.
- The members of an engine struct (`Vector`, `Rotator`, `Vector2D`, `LinearColor`, `HitResult`) are read from
  one Break node per block, as the members of a source struct are; so are the outputs of a pure engine function
  with several outputs whose arguments are names or literals (`BreakHitResult(hit).Location`).
- A function that reads or writes a module table casts the game instance (`DoomGlobals`) once, into the local
  `doom_globals`, at its start.
- A `while` whose condition runs calls keeps the condition in a flag computed before the loop and at the end
  of each turn. `break` in a `while` clears a flag (the While Loop macro has no break).
- `continue` is removed by moving what it skips into the other branch.
- In a function without outputs, a `return` inside a loop sets a flag and breaks; the flag is checked after
  each loop. The Graph DSL gives such a function no result node, so its `(return)` only ends the statement
  chain, which inside a loop body goes on with the next turn.
- A local's first assignment, outside a loop, makes no node when it sets zero, `""`, `None` or an empty
  container: the virtual machine starts every local empty at each call. For the same reason a temporary
  container the translator fills (a list or map literal, a comprehension, a slice, `set(...)`), or a `sum` or
  `any` it counts, is not emptied first outside a loop.
- Arithmetic on int literals is folded into one literal; `not` of `==` or `!=` is the other one (other
  comparisons keep their `not`: a NaN compares false both ways). An operand that a statement reads twice is
  computed once when it is more than a variable or a literal: in `%` on reals (Python's sign rule), the middle
  of a chained comparison, the subject of `x in (a, b)` and of `x in range(a, b)`.
- The comment lines above a statement start a comment box, which runs to the next comment of its block or the
  block's end; a function's docstring is its tooltip, the comment of a variable's declaration (at the end of its
  line, or the lines above) the variable's. Functions and variables take their module as Category. A function
  named `_name` is Private when only its own Blueprint calls it (a Private function cannot be called from
  another Blueprint, a child class included). A method that assigns no member of `self`, changes no container
  of `self` nor hands one to a call, passes `self` to no call and calls only such methods of `self` is Const (not
  an override, nor a method a child overrides).
- Every class variable is instance editable, so that editor Python (the tests) can set it as Python sets an
  attribute.
- An iterable that is not a plain variable is copied into a local first (a pure node feeding a loop would be
  evaluated on every turn).
- `int / int` is real division, `%` follows Python's sign rule, `==` on strings is exact.

The generated Graph DSL of every function is kept in `Saved/pybp/dsl/<asset>/<function>.dsl`; a build error
quotes the DSL line it failed on.

## Building

```powershell
python tools/ue_mcp.py start     # once: a headless editor serving MCP
python tools/build.py --check    # translate only: reports source errors
python tools/build.py            # translate and apply what changed; compiles and saves
python tools/build.py --all      # rewrite everything (after a struct or signature went wrong)
```

A build stops a running Play-In-Editor session. `tools/ue_mcp.py py <file.py>` runs editor Python (Epic's
`unreal` module; the value of the last expression is printed), which is how the tests and the benchmarks
drive a Play-In-Editor session (`bench/blueprint_bench.py` shows the pattern).

Default values of parameters are written at each call that leaves them out, in the caller's graph
(`carry: Inventory = Inventory()` makes an empty struct there); a parameter that has no value (Python's `None`
for a number or a struct) takes a value of its type that stands for it, said in the docstring (`math.inf`, `""`).

When a function's signature changes, the build first empties it (its nodes but the entry, and its local
variables): the Graph DSL refuses to write a signature that the old body no longer fits (a parameter of another
type, a local that is now a parameter). Every body is written again after a signature change. A variable or
function that moved up to a parent class of the sources is removed from the child first.

## Not there yet

- A function library cannot spawn an actor: `spawn` there goes through `DoomGlobals.spawn_actor`.
