# UnrealPy against Blueprints: 2026-11-25

## Conditions

- Machine: 13th Gen Intel Core i7-13650HX (14 cores, 20 threads), 64 GB DDR5-4800 RAM.
- Engine 5.9.0-60351404+++UE5+Release-5.9, the launcher build, on that one machine, without a renderer (`-nullrhi`), the engine stepping by a fixed 1/30 s (`-UseFixedTimeStep`, and `-FPS=30` outside Shipping: a Shipping game takes no -FPS, so its fixed step stays the engine's 1/30 s). Every side runs alone on an otherwise idle machine.
- UnrealPy: the Python game (unrealpy-freedoom, unmodified) packaged in **Shipping** with UnrealPy's defaults: its modules ship as bytecode, UnrealPy's own `ue` package is compiled with Cython. A copy of the project carries the benchmarks as its StartupModule (`bench/run_packaged_python.py`). Python 3.11.8; the game's modules loaded from `level.pyc` (compiled: False).
- UnrealPy Native: the same Shipping package with the game's modules (and the benchmarks) compiled with Cython, UnrealPy's **Native Modules** (`bench/run_packaged_python.py --native`). Python 3.11.8; the game's modules loaded from `level.cp311-win_amd64.pyd` (compiled: True).
- Blueprints: the Blueprints **cooked and packaged in Shipping** (`RunUAT BuildCookRun -clientconfig=Shipping`, the engine's precompiled `UnrealGame`); a Blueprint actor the game mode spawns (`BenchRunner`, `Blueprints/doom/benchrun.py`) drives the same functions, frame by frame (`bench/run_cooked.py --shipping`). It is the Blueprint virtual machine: UE 5 has no nativization.
- The Python game draws its random numbers from the Blueprint game's generator (installed by the benchmark), seeded the same, so every side computes the same thing.
- Map: Freedoom E1M1; the second half of the functions run on that map loaded again at skill 3 with generator seed 1. Each time is the best of three runs of `count` calls, per call, net of the loop named as its base.

## Function by function

Microseconds per call; the ratios are each side's time over UnrealPy's (below 1, faster).

### Loops

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | Blueprints (us) | UnrealPy Native / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `empty` | 200,000 |  | 0.029 | 0.014 | 0.154 | 0.47x | 5.31x | yes |
| `base_xy` | 200,000 |  | 0.051 | 0.033 | 0.399 | 0.64x | 7.86x | yes |
| `base_player` [1] | 20,000 |  | 0.164 | 0.135 | 0.543 | 0.82x | 3.31x | yes |

### Level queries and geometry

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | Blueprints (us) | UnrealPy Native / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `locate_sector` | 20,000 | `base_xy` | 1.610 | 1.073 | 5.057 | 0.67x | 3.14x | yes |
| `sector_at` | 50,000 | `base_xy` | 0.167 | 0.128 | 0.442 | 0.77x | 2.65x | yes |
| `floor` | 50,000 | `base_xy` | 0.335 | 0.243 | 0.916 | 0.72x | 2.73x | yes |
| `sector_floor` | 100,000 | `empty` | 0.108 | 0.075 | 0.405 | 0.70x | 3.76x | yes |
| `ceiling` | 100,000 | `empty` | 0.138 | 0.124 | 0.435 | 0.90x | 3.15x | yes |
| `neighbours` | 200 | `empty` | 84.442 | 46.679 | 593.7 | 0.55x | 7.03x | yes |
| `segments_cross` | 50,000 | `empty` | 0.509 | 0.287 | 2.010 | 0.56x | 3.95x | yes |

### Animation and sprites

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | Blueprints (us) | UnrealPy Native / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `state_frame` | 50,000 | `empty` | 0.499 | 0.197 | 3.544 | 0.40x | 7.11x | yes |
| `weapon_frame` | 50,000 | `empty` | 0.188 | 0.085 | 2.401 | 0.45x | 12.80x | yes |
| `view_rotation` | 100,000 | `empty` | 0.219 | 0.130 | 0.444 | 0.60x | 2.03x | yes |
| `sprite_view` | 50,000 | `empty` | 0.171 | 0.110 | 1.068 | 0.65x | 6.26x | yes |
| `find_sprite_view` | 200 | `empty` | 45.568 | 21.832 | 755.4 | 0.48x | 16.58x | yes |
| `weapon_time` | 50,000 | `empty` | 0.274 | 0.118 | 1.878 | 0.43x | 6.86x | yes |
| `sprite_material` [2] | 20,000 | `empty` | 0.123 | 0.091 | 1.115 | 0.74x | 9.03x | yes |

### Scans over the map's lines and things

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | Blueprints (us) | UnrealPy Native / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `targets` | 5,000 | `empty` | 4.488 | 2.094 | 84.573 | 0.47x | 18.85x | yes |
| `cross_lines` [3] | 300 | `empty` | 45.766 | 34.256 | 413.5 | 0.75x | 9.03x | yes |
| `use` [4] | 300 | `empty` | 93.710 | 68.818 | 744.7 | 0.73x | 7.95x | yes |
| `squeeze` [5] | 300 | `empty` | 61.313 | 47.611 | 184.5 | 0.78x | 3.01x | yes |
| `refresh_all` [6] | 30 |  | 1,018.8 | 696.7 | 3,456.5 | 0.68x | 3.39x | yes |
| `specials_tick` [7] | 2,000 | `empty` | 6.525 | 5.930 | 61.565 | 0.91x | 9.44x | yes |

### Monster AI and pathfinding

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | Blueprints (us) | UnrealPy Native / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `portal_open` | 50,000 | `empty` | 0.579 | 0.344 | 1.456 | 0.59x | 2.51x | yes |
| `search_portals` | 200 | `empty` | 46.444 | 30.332 | 183.6 | 0.65x | 3.95x | yes |
| `route` | 20,000 | `empty` | 0.694 | 0.515 | 2.054 | 0.74x | 2.96x | yes |
| `noise_alert` | 100 | `empty` | 216.1 | 135.5 | 697.4 | 0.63x | 3.23x | yes |
| `sees` [8] | 5,000 | `empty` | 3.275 | 3.193 | 2.856 | 0.97x | 0.87x | yes |
| `closest_player` [9] | 20,000 | `empty` | 2.180 | 1.272 | 2.212 | 0.58x | 1.01x | yes |
| `in_reach` [10] | 20,000 | `empty` | 1.194 | 0.922 | 1.685 | 0.77x | 1.41x | yes |
| `look` [11] | 5,000 | `empty` | 4.667 | 4.182 | 4.255 | 0.90x | 0.91x | yes |
| `think` [12] | 1,000 | `empty` | 8.510 | 6.847 | 8.820 | 0.80x | 1.04x | yes |
| `tick_asleep` [13] | 2,000 | `empty` | 7.998 | 5.487 | 10.513 | 0.69x | 1.31x | yes |
| `tick_awake` [14] | 2,000 | `empty` | 15.350 | 10.549 | 21.937 | 0.69x | 1.43x | yes |

### Calls into the engine

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | Blueprints (us) | UnrealPy Native / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `show_sprite` [15] | 5,000 | `empty` | 1.865 | 1.444 | 2.375 | 0.77x | 1.27x | yes |
| `ray` [16] | 5,000 | `empty` | 2.728 | 2.666 | 3.203 | 0.98x | 1.17x | yes |
| `refresh_door` [17] | 100 |  | 2,265.1 | 2,181.2 | 2,332.8 | 0.96x | 1.03x | yes |
| `tick_materials` [18] | 2,000 | `empty` | 3.900 | 3.323 | 9.696 | 0.85x | 2.49x | yes |
| `aim_direction` [19] | 300 | `empty` | 84.331 | 71.438 | 69.436 | 0.85x | 0.82x | yes |
| `blast` [20] | 300 | `empty` | 98.951 | 76.422 | 190.6 | 0.77x | 1.93x | yes |

### Player state

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | Blueprints (us) | UnrealPy Native / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `pickup` [21] | 5,000 | `base_player` | 9.359 | 7.564 | 6.167 | 0.81x | 0.66x | yes |
| `hurt` [22] | 5,000 | `base_player` | 6.687 | 5.805 | 3.289 | 0.87x | 0.49x | yes |

### Level setup

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | Blueprints (us) | UnrealPy Native / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `plan_movers` | 3 |  | 16,347 | 9,874.2 | 129,175 | 0.60x | 7.90x | yes |
| `build_portals` | 10 |  | 371.4 | 241.4 | 1,875.3 | 0.65x | 5.05x | yes |
| `build` [23] | 2 |  | 1,181,561 | 1,170,280 | 1,388,799 | 0.99x | 1.18x | yes |
| `restart` [24] | 3 |  | 9,792.9 | 9,246.1 | 18,905 | 0.94x | 1.93x | yes |

### Menus, console and saves

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | Blueprints (us) | UnrealPy Native / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `menu_rows` [25] | 5,000 | `empty` | 0.558 | 0.381 | 3.500 | 0.68x | 6.27x | yes |
| `console_execute` [26] | 2,000 | `empty` | 1.047 | 0.770 | 3.198 | 0.74x | 3.05x | yes |
| `console_apply` [27] | 2,000 | `empty` | 0.971 | 0.811 | 6.294 | 0.84x | 6.48x | yes |
| `current_ammo` [28] | 50,000 | `empty` | 0.422 | 0.238 | 0.879 | 0.56x | 2.08x | yes |
| `secret_total` [29] | 2,000 | `empty` | 6.864 | 3.589 | 84.074 | 0.52x | 12.25x | yes |
| `where_am_i` [30] | 5,000 | `empty` | 1.534 | 1.208 | 2.030 | 0.79x | 1.32x | yes |
| `snapshot` [31] | 20 |  | 1,579.6 | 1,281.5 | 834.8 | 0.81x | 0.53x | yes |

### Network game and lit mode

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | Blueprints (us) | UnrealPy Native / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `mover_values` [32] | 5,000 | `empty` | 11.154 | 6.418 | 117.9 | 0.58x | 10.57x | yes |
| `intermission_stats` [33] | 5,000 | `empty` | 9.634 | 5.022 | 90.519 | 0.52x | 9.40x | yes |
| `surface_normals` [34] | 200 | `empty` | 716.3 | 385.2 | 1,715.8 | 0.54x | 2.40x | yes |
| `sector_factor` [35] | 50,000 | `empty` | 0.143 | 0.092 | 0.722 | 0.64x | 5.05x | yes |
| `hash_noise` [36] | 100,000 | `empty` | 0.072 | 0.067 | 0.313 | 0.92x | 4.32x | yes |

Notes:

1. `base_player`: the loop of `pickup` and `hurt` without the call: five fields of the player state set and two read. In Python they are replicated properties of an engine object, so each one goes through UnrealPy.
2. `sprite_material`: the material cache: Python keys it by a tuple, the port by a string it formats on every call (a Blueprint map cannot key on a tuple).
3. `cross_lines`: short moves at the start, over every line of the map; none crosses a walk-over line.
4. `use`: every line of the map against the marine's reach; nothing usable at the start, so both play the 'no way' sound (Python `spawn_sound2d`, the port `PlaySound2D`).
5. `squeeze`: every object against a lowered ceiling over the marine's sector; nothing is hurt.
6. `refresh_all`: `geometry.refresh` of every face with nothing moved: only the comparisons run.
7. `specials_tick`: `specials.tick` over every mover (182) with one lift running up and down; the lift moves its geometry actor and the items on it while it travels, and waits three seconds at each end.
8. `sees`: a line trace from a monster to the marine.
9. `closest_player`: Python's marine list asks the engine for the frame number on every call (its cache expires with the frame); the port's is cleared by the game mode each frame.
10. `in_reach`: between two monsters; the Python original takes `visible` as optional and the port as required (passed on both sides).
11. `look`: a sleeping monster looking for the marine, nothing heard: a sector query, a line trace, an angle.
12. `think`: every monster in turn, aiming at the marine; attacks spawn missiles and play sounds. Checksum: attacks, every monster's state and the generator.
13. `tick_asleep`: every monster's tick in turn, all asleep (a frame of animation, and a look every 10 tics).
14. `tick_awake`: every monster's tick in turn, all hunting; the engine does not run between calls, so nobody moves.
15. `show_sprite`: sets a billboard's sprite element and position (two engine calls); the checksum counts the calls and reads the billboard's final height.
16. `ray`: one line trace: Python calls UnrealPy's native `line_trace`, which returns a plain tuple; the port calls `LineTraceSingle` and breaks the hit result.
17. `refresh_door`: a door opened 16 units and closed again, then `refresh_changed`: its faces' mesh sections are rebuilt (with collision).
18. `tick_materials`: animated textures (a texture parameter set when the animation frame changes) and scrolling walls.
19. `aim_direction`: camera vectors, every monster and barrel as a candidate, a line trace to each one in the line of fire.
20. `blast`: a barrel blast at each barrel in turn: the scan of every object, a line trace to each target in reach, damage (monsters and barrels made too tough to die).
21. `pickup`: eight kinds of pickup in turn, each one taken; it plays a sound and shows a message. The message is a client RPC on both sides (Python's a UFunction call, the port's a custom event with the net flags).
22. `hurt`: 1 to 16 damage against armor; it plays a sound.
23. `build`: the whole level geometry from the map (movers, portals, floors, walls, sky, collision); `clear_level` before it is not timed. Python reads the map from JSON parsed at load, the port from a baked data asset.
24. `restart`: destroys and spawns every thing of the map again, resets the movers and refreshes the geometry.
25. `menu_rows`: the setup screen's four rows over the nine maps of an episode: f-strings and the map's title from the data set (no save slot is read).
26. `console_execute`: ` IDBEHOLD A ` typed into the console: the line read without case or spaces, then the cheat (the automap power toggled).
27. `console_apply`: IDKFA on the player state: armor, every weapon, full ammo, the three keys.
28. `current_ammo`: the status bar's ammo of the weapon in hand. Python's `current_ammo(mode)` reads the weapon and its ammo through the mode, which forwards them to the player state; the port is called with `mode.primary()`, its lookup of that player state.
29. `secret_total`: the intermission's count of secret sectors: a scan over every sector of the map.
30. `where_am_i`: IDMYPOS: the marine's position and angle, three numbers formatted with no decimals (Python's format, the port's number-to-text conversion).
31. `snapshot`: the state a save holds: every object, the player, the doors, movers and ceilings, filled into an engine SaveGame object on both sides (Python's DoomSave of `savegame.py` keeps its dicts as lists of structs and the `random` module's 625-word state; the port's DoomSave keeps maps and its generator's single number).
32. `mover_values`: the server's mirror of every door, floor and ceiling for the replicated game state (`publish` sends it when it changed): the moving sectors in the order both machines derive from the map.
33. `intermission_stats`: the network intermission's rows: one per player state (one marine here), percentages and the frag table. Python builds a dict per row, the port a struct.
34. `surface_normals`: the lit mode's vertex normals of a section made of the map's first 64 floor polygons: cross products summed per vertex, then normalised (Python's lists of floats and engine vectors, the port's arrays of vectors).
35. `sector_factor`: the brightness of a flickering or blinking light sector at a time, every kind in turn (`hash_noise`, sines, modulos).
36. `hash_noise`: the lit mode's noise: a sine, a product and a modulo.

## Whole frames

Freedoom E1M1, skill 3, generator seed 1; every monster awake and hunting, the marine standing at its start in god mode. 300 frames of 33.333 ms of game time each (the engine steps by the same fixed time), after 30 frames in which the engine runs while the game's title menu holds it (the things settle on their floors). Runs: 5 UnrealPy, 5 UnrealPy Native, 5 Blueprints; each from a fresh load of the level.

What is timed, the same way on every side: the engine is paused, so that no actor of the game ticks by itself, and the benchmark calls in each frame the game mode's `tick`, then the `tick` of every monster, then that of every other object of the level whose tick is enabled (items, barrels, effects, missiles; one with a tick interval only when it is due), then the marine's. Only the character movement of the monsters and the marine keeps ticking on its own (`SetTickableWhenPaused`), as engine work outside the timing. Not included: the engine's frame (movement, physics, rendering), the player controller (it ticks while paused, and returns at once: input is off), the HUD and the player state. The other actors' time is the sum of their tick calls; the monsters', the game mode's and the marine's are timed around their loops.

Milliseconds per frame, the median of the runs' means (lowest to highest run in brackets):

| Part | UnrealPy (ms) | UnrealPy Native (ms) | Blueprints (ms) | UnrealPy Native / UnrealPy | Blueprints / UnrealPy |
| --- | ---: | ---: | ---: | ---: | ---: |
| game mode tick | 0.090 (0.088 to 0.091) | 0.080 (0.078 to 0.082) | 0.318 (0.312 to 0.322) | 0.89x | 3.53x |
| monster ticks | 0.575 (0.567 to 0.591) | 0.438 (0.419 to 0.442) | 0.762 (0.739 to 0.775) | 0.76x | 1.33x |
| other actors' ticks | 0.186 (0.181 to 0.191) | 0.142 (0.138 to 0.143) | 0.351 (0.345 to 0.358) | 0.76x | 1.88x |
| marine tick | 0.003 (0.003 to 0.003) | 0.003 (0.003 to 0.003) | 0.003 (0.003 to 0.004) | 1.01x | 1.01x |
| **total** | 0.854 (0.841 to 0.875) | 0.666 (0.638 to 0.669) | 1.442 (1.398 to 1.447) | 0.78x | 1.69x |

Other actors ticked per frame on average: UnrealPy 35.000 (35.000 to 35.000), UnrealPy Native 35.000 (35.000 to 35.000), Blueprints 35.000 (35.000 to 35.000).

How the scene ended (the last run of each side):

| | kills | monsters awake | dead | monster health | objects | generator state | monster positions | game clock |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| UnrealPy | 0 | 29 | 0 | 1730 | 209 | 37591 | 42337 | 10 |
| UnrealPy Native | 0 | 29 | 0 | 1730 | 209 | 37591 | 42337 | 10 |
| Blueprints | 0 | 29 | 0 | 1730 | 209 | 37591 | 42345 | 10 |

UnrealPy and UnrealPy Native ended the game in the same state in every run: kills, monsters awake and dead, their health, the objects, the generator's state, the clock.
UnrealPy and Blueprints ended the game in the same state in every run: kills, monsters awake and dead, their health, the objects, the generator's state, the clock.

Monster positions at the end (the engine moves the monsters; allowed 16 map units):

- UnrealPy, its own runs: the same monster at most 0.000 map units apart.
- UnrealPy against UnrealPy Native: at most 0.000 map units apart.
- UnrealPy against Blueprints: at most 5.746 map units apart.
- UnrealPy Native, its own runs: the same monster at most 0.000 map units apart.
- UnrealPy Native against Blueprints: at most 5.746 map units apart.
- Blueprints, its own runs: the same monster at most 0.160 map units apart.

- UnrealPy: engine frames between two timed frames [1] (1 is one frame each).
- UnrealPy Native: engine frames between two timed frames [1] (1 is one frame each).
- Blueprints: engine frames between two timed frames [1] (1 is one frame each); world delta [0.0333333350718021].

