# UnrealPy against Blueprints: 2026-11-24

## Conditions

- Engine 5.9.0-60351404+++UE5+Release-5.9, the launcher build, on one machine (Intel64 Family 6 Model 183 Stepping 1, GenuineIntel, Windows-11-10.0.26300-SP0), without a renderer (`-nullrhi`), the engine stepping by a fixed 1/30 s (`-UseFixedTimeStep`, and `-FPS=30` outside Shipping: a Shipping game takes no -FPS, so its fixed step stays the engine's 1/30 s). Every side runs alone on an otherwise idle machine.
- UnrealPy: the Python game (unrealpy-freedoom, unmodified) packaged in **Shipping** with UnrealPy's defaults: its modules ship as bytecode, UnrealPy's own `ue` package is compiled with Cython. A copy of the project carries the benchmarks as its StartupModule (`bench/run_packaged_python.py`). Python 3.11.8; the game's modules loaded from `level.pyc` (compiled: False).
- UnrealPy Native: the same Shipping package with the game's modules (and the benchmarks) compiled with Cython, UnrealPy's **Native Modules** (`bench/run_packaged_python.py --native`). Python 3.11.8; the game's modules loaded from `level.cp311-win_amd64.pyd` (compiled: True).
- UnrealPy Native, typed: the same Shipping package with everything UnrealPy can compile compiled with Cython's annotation typing (**Native Annotation Typing**): the game's modules, the benchmarks, UnrealPy's `ue` package and `typing_extensions` (`bench/run_packaged_python.py --typed`). Python 3.11.8; the game's modules loaded from `level.cp311-win_amd64.pyd` (compiled: True).
- Blueprints: the Blueprints **cooked and packaged in Shipping** (`RunUAT BuildCookRun -clientconfig=Shipping`, the engine's precompiled `UnrealGame`); a Blueprint actor the game mode spawns (`BenchRunner`, `Blueprints/doom/benchrun.py`) drives the same functions, frame by frame (`bench/run_cooked.py --shipping`). It is the Blueprint virtual machine: UE 5 has no nativization.
- The Python game draws its random numbers from the Blueprint game's generator (installed by the benchmark), seeded the same, so every side computes the same thing.
- Map: Freedoom E1M1; the second half of the functions run on that map loaded again at skill 3 with generator seed 1. Each time is the best of three runs of `count` calls, per call, net of the loop named as its base.

## Function by function

Microseconds per call; the ratios are each side's time over UnrealPy's (below 1, faster).

### Loops

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | UnrealPy Native, typed (us) | Blueprints (us) | UnrealPy Native / UnrealPy | UnrealPy Native, typed / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `empty` | 200,000 |  | 0.028 | 0.013 | 0.017 | 0.153 | 0.47x | 0.61x | 5.42x | yes |
| `base_xy` | 200,000 |  | 0.051 | 0.035 | 0.035 | 0.386 | 0.70x | 0.69x | 7.63x | yes |
| `base_player` [1] | 20,000 |  | 0.168 | 0.133 | 0.132 | 0.545 | 0.80x | 0.79x | 3.25x | yes |

### Level queries and geometry

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | UnrealPy Native, typed (us) | Blueprints (us) | UnrealPy Native / UnrealPy | UnrealPy Native, typed / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `locate_sector` | 20,000 | `base_xy` | 1.575 | 1.051 | 1.071 | 4.941 | 0.67x | 0.68x | 3.14x | yes |
| `sector_at` | 50,000 | `base_xy` | 0.170 | 0.125 | 0.225 | 0.438 | 0.74x | 1.33x | 2.58x | yes |
| `floor` | 50,000 | `base_xy` | 0.386 | 0.235 | 0.359 | 0.893 | 0.61x | 0.93x | 2.31x | yes |
| `sector_floor` | 100,000 | `empty` | 0.109 | 0.068 | 0.068 | 0.403 | 0.63x | 0.62x | 3.71x | yes |
| `ceiling` | 100,000 | `empty` | 0.141 | 0.123 | 0.122 | 0.428 | 0.87x | 0.86x | 3.04x | yes |
| `neighbours` | 200 | `empty` | 81.100 | 52.688 | 47.995 | 580.1 | 0.65x | 0.59x | 7.15x | yes |
| `segments_cross` | 50,000 | `empty` | 0.510 | 0.290 | 0.288 | 1.995 | 0.57x | 0.56x | 3.91x | yes |

### Animation and sprites

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | UnrealPy Native, typed (us) | Blueprints (us) | UnrealPy Native / UnrealPy | UnrealPy Native, typed / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `state_frame` | 50,000 | `empty` | 0.506 | 0.205 | 0.208 | 3.484 | 0.41x | 0.41x | 6.89x | yes |
| `weapon_frame` | 50,000 | `empty` | 0.183 | 0.086 | 0.094 | 2.359 | 0.47x | 0.51x | 12.86x | yes |
| `view_rotation` | 100,000 | `empty` | 0.212 | 0.135 | 0.145 | 0.453 | 0.63x | 0.68x | 2.13x | yes |
| `sprite_view` | 50,000 | `empty` | 0.175 | 0.111 | 0.132 | 1.022 | 0.63x | 0.75x | 5.83x | yes |
| `find_sprite_view` | 200 | `empty` | 44.373 | 22.081 | 22.277 | 744.7 | 0.50x | 0.50x | 16.78x | yes |
| `weapon_time` | 50,000 | `empty` | 0.275 | 0.120 | 0.116 | 1.839 | 0.44x | 0.42x | 6.68x | yes |
| `sprite_material` [2] | 20,000 | `empty` | 0.125 | 0.083 | 0.088 | 1.077 | 0.66x | 0.70x | 8.62x | yes |

### Scans over the map's lines and things

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | UnrealPy Native, typed (us) | Blueprints (us) | UnrealPy Native / UnrealPy | UnrealPy Native, typed / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `targets` | 5,000 | `empty` | 4.369 | 2.743 | 2.256 | 83.376 | 0.63x | 0.52x | 19.08x | yes |
| `cross_lines` [3] | 300 | `empty` | 44.821 | 35.587 | 35.157 | 396.6 | 0.79x | 0.78x | 8.85x | yes |
| `use` [4] | 300 | `empty` | 93.032 | 72.503 | 73.693 | 730.5 | 0.78x | 0.79x | 7.85x | yes |
| `squeeze` [5] | 300 | `empty` | 66.020 | 51.443 | 52.355 | 177.1 | 0.78x | 0.79x | 2.68x | yes |
| `refresh_all` [6] | 30 |  | 999.5 | 697.2 | 742.1 | 3,335.4 | 0.70x | 0.74x | 3.34x | yes |
| `specials_tick` [7] | 2,000 | `empty` | 7.181 | 6.305 | 6.352 | 58.925 | 0.88x | 0.88x | 8.21x | yes |

### Monster AI and pathfinding

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | UnrealPy Native, typed (us) | Blueprints (us) | UnrealPy Native / UnrealPy | UnrealPy Native, typed / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `portal_open` | 50,000 | `empty` | 0.569 | 0.354 | 0.336 | 1.456 | 0.62x | 0.59x | 2.56x | yes |
| `search_portals` | 200 | `empty` | 46.471 | 30.899 | 30.083 | 178.8 | 0.66x | 0.65x | 3.85x | yes |
| `route` | 20,000 | `empty` | 0.711 | 0.543 | 0.735 | 2.032 | 0.76x | 1.03x | 2.86x | yes |
| `noise_alert` | 100 | `empty` | 216.6 | 136.0 | 131.9 | 687.0 | 0.63x | 0.61x | 3.17x | yes |
| `sees` [8] | 5,000 | `empty` | 3.424 | 3.208 | 3.281 | 2.835 | 0.94x | 0.96x | 0.83x | yes |
| `closest_player` [9] | 20,000 | `empty` | 2.320 | 1.417 | 1.394 | 2.170 | 0.61x | 0.60x | 0.94x | yes |
| `in_reach` [10] | 20,000 | `empty` | 1.340 | 1.062 | 1.043 | 1.701 | 0.79x | 0.78x | 1.27x | yes |
| `look` [11] | 5,000 | `empty` | 4.778 | 4.253 | 4.366 | 4.237 | 0.89x | 0.91x | 0.89x | yes |
| `think` [12] | 1,000 | `empty` | 9.171 | 7.641 | 7.558 | 8.802 | 0.83x | 0.82x | 0.96x | yes |
| `tick_asleep` [13] | 2,000 | `empty` | 8.429 | 5.955 | 5.825 | 10.372 | 0.71x | 0.69x | 1.23x | yes |
| `tick_awake` [14] | 2,000 | `empty` | 16.232 | 10.964 | 11.854 | 21.634 | 0.68x | 0.73x | 1.33x | yes |

### Calls into the engine

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | UnrealPy Native, typed (us) | Blueprints (us) | UnrealPy Native / UnrealPy | UnrealPy Native, typed / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `show_sprite` [15] | 5,000 | `empty` | 1.883 | 1.468 | 1.563 | 2.374 | 0.78x | 0.83x | 1.26x | yes |
| `ray` [16] | 5,000 | `empty` | 2.725 | 2.617 | 2.609 | 3.147 | 0.96x | 0.96x | 1.15x | yes |
| `refresh_door` [17] | 100 |  | 2,232.5 | 2,199.0 | 2,270.2 | 2,312.3 | 0.98x | 1.02x | 1.04x | yes |
| `tick_materials` [18] | 2,000 | `empty` | 3.729 | 3.280 | 3.210 | 9.602 | 0.88x | 0.86x | 2.58x | yes |
| `aim_direction` [19] | 300 | `empty` | 88.658 | 72.537 | 77.540 | 67.889 | 0.82x | 0.87x | 0.77x | yes |
| `blast` [20] | 300 | `empty` | 104.8 | 76.084 | 81.758 | 187.5 | 0.73x | 0.78x | 1.79x | yes |

### Player state

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | UnrealPy Native, typed (us) | Blueprints (us) | UnrealPy Native / UnrealPy | UnrealPy Native, typed / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `pickup` [21] | 5,000 | `base_player` | 9.205 | 7.699 | 7.771 | 6.026 | 0.84x | 0.84x | 0.65x | yes |
| `hurt` [22] | 5,000 | `base_player` | 7.245 | 5.996 | 6.078 | 3.387 | 0.83x | 0.84x | 0.47x | yes |

### Level setup

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | UnrealPy Native, typed (us) | Blueprints (us) | UnrealPy Native / UnrealPy | UnrealPy Native, typed / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `plan_movers` | 3 |  | 17,301 | 10,394 | 10,042 | 123,438 | 0.60x | 0.58x | 7.13x | yes |
| `build_portals` | 10 |  | 385.7 | 229.3 | 229.0 | 1,884.2 | 0.59x | 0.59x | 4.89x | yes |
| `build` [23] | 2 |  | 1,171,413 | 1,156,017 | 1,145,050 | 1,308,472 | 0.99x | 0.98x | 1.12x | yes |
| `restart` [24] | 3 |  | 10,073 | 9,795.4 | 9,572.4 | 17,391 | 0.97x | 0.95x | 1.73x | yes |

### Menus, console and saves

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | UnrealPy Native, typed (us) | Blueprints (us) | UnrealPy Native / UnrealPy | UnrealPy Native, typed / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `menu_rows` [25] | 5,000 | `empty` | 0.553 | 0.378 | 0.370 | 3.592 | 0.68x | 0.67x | 6.49x | yes |
| `console_execute` [26] | 2,000 | `empty` | 1.299 | 0.767 | 0.722 | 3.315 | 0.59x | 0.56x | 2.55x | yes |
| `console_apply` [27] | 2,000 | `empty` | 1.041 | 0.812 | 0.775 | 6.345 | 0.78x | 0.74x | 6.09x | yes |
| `current_ammo` [28] | 50,000 | `empty` | 0.419 | 0.248 | 0.233 | 0.858 | 0.59x | 0.56x | 2.05x | yes |
| `secret_total` [29] | 2,000 | `empty` | 6.825 | 3.555 | 3.406 | 83.024 | 0.52x | 0.50x | 12.17x | yes |
| `where_am_i` [30] | 5,000 | `empty` | 1.598 | 1.370 | 1.262 | 2.016 | 0.86x | 0.79x | 1.26x | yes |
| `snapshot` [31] | 20 |  | 1,795.1 | 621.6 | 604.8 | 810.2 | 0.35x | 0.34x | 0.45x | yes |

### Network game and lit mode

| Function | Calls | Base | UnrealPy (us) | UnrealPy Native (us) | UnrealPy Native, typed (us) | Blueprints (us) | UnrealPy Native / UnrealPy | UnrealPy Native, typed / UnrealPy | Blueprints / UnrealPy | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `mover_values` [32] | 5,000 | `empty` | 11.043 | 6.660 | 6.749 | 115.8 | 0.60x | 0.61x | 10.49x | yes |
| `intermission_stats` [33] | 5,000 | `empty` | 9.665 | 5.338 | 4.928 | 88.144 | 0.55x | 0.51x | 9.12x | yes |
| `surface_normals` [34] | 200 | `empty` | 660.7 | 388.8 | 400.9 | 1,667.3 | 0.59x | 0.61x | 2.52x | yes |
| `sector_factor` [35] | 50,000 | `empty` | 0.144 | 0.092 | 0.093 | 0.705 | 0.64x | 0.65x | 4.88x | yes |
| `hash_noise` [36] | 100,000 | `empty` | 0.075 | 0.067 | 0.065 | 0.315 | 0.90x | 0.87x | 4.21x | yes |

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
31. `snapshot`: the state a save holds: every object, the player, the doors, movers and ceilings. Python builds a dict and makes it fit JSON (`finite`, the generator's state included); the port fills a SaveGame object.
32. `mover_values`: the server's mirror of every door, floor and ceiling for the replicated game state (`publish` sends it when it changed): the moving sectors in the order both machines derive from the map.
33. `intermission_stats`: the network intermission's rows: one per player state (one marine here), percentages and the frag table. Python builds a dict per row, the port a struct.
34. `surface_normals`: the lit mode's vertex normals of a section made of the map's first 64 floor polygons: cross products summed per vertex, then normalised (Python's lists of floats and engine vectors, the port's arrays of vectors).
35. `sector_factor`: the brightness of a flickering or blinking light sector at a time, every kind in turn (`hash_noise`, sines, modulos).
36. `hash_noise`: the lit mode's noise: a sine, a product and a modulo.

## Whole frames

Freedoom E1M1, skill 3, generator seed 1; every monster awake and hunting, the marine standing at its start in god mode. 300 frames of 33.333 ms of game time each (the engine steps by the same fixed time), after 30 frames in which the engine runs while the game's title menu holds it (the things settle on their floors). Runs: 5 UnrealPy, 5 UnrealPy Native, 5 UnrealPy Native, typed, 5 Blueprints; each from a fresh load of the level.

What is timed, the same way on every side: the engine is paused, so that no actor of the game ticks by itself, and the benchmark calls in each frame the game mode's `tick`, then the `tick` of every monster, then that of every other object of the level whose tick is enabled (items, barrels, effects, missiles; one with a tick interval only when it is due), then the marine's. Only the character movement of the monsters and the marine keeps ticking on its own (`SetTickableWhenPaused`), as engine work outside the timing. Not included: the engine's frame (movement, physics, rendering), the player controller (it ticks while paused, and returns at once: input is off), the HUD and the player state. The other actors' time is the sum of their tick calls; the monsters', the game mode's and the marine's are timed around their loops.

Milliseconds per frame, the median of the runs' means (lowest to highest run in brackets):

| Part | UnrealPy (ms) | UnrealPy Native (ms) | UnrealPy Native, typed (ms) | Blueprints (ms) | UnrealPy Native / UnrealPy | UnrealPy Native, typed / UnrealPy | Blueprints / UnrealPy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| game mode tick | 0.090 (0.088 to 0.090) | 0.082 (0.078 to 0.087) | 0.080 (0.077 to 0.087) | 0.303 (0.300 to 0.307) | 0.91x | 0.90x | 3.39x |
| monster ticks | 0.605 (0.601 to 0.680) | 0.456 (0.440 to 0.554) | 0.469 (0.460 to 0.585) | 0.728 (0.719 to 0.732) | 0.75x | 0.77x | 1.20x |
| other actors' ticks | 0.194 (0.192 to 0.221) | 0.150 (0.145 to 0.182) | 0.155 (0.152 to 0.194) | 0.339 (0.336 to 0.343) | 0.77x | 0.80x | 1.75x |
| marine tick | 0.003 (0.003 to 0.004) | 0.004 (0.003 to 0.004) | 0.003 (0.003 to 0.004) | 0.003 (0.003 to 0.003) | 1.07x | 1.05x | 0.84x |
| **total** | 0.891 (0.886 to 0.995) | 0.690 (0.666 to 0.826) | 0.709 (0.693 to 0.869) | 1.373 (1.361 to 1.383) | 0.77x | 0.80x | 1.54x |

Other actors ticked per frame on average: UnrealPy 35.000 (35.000 to 35.000), UnrealPy Native 35.000 (35.000 to 35.000), UnrealPy Native, typed 35.000 (35.000 to 35.000), Blueprints 35.000 (35.000 to 35.000).

How the scene ended (the last run of each side):

| | kills | monsters awake | dead | monster health | objects | generator state | monster positions | game clock |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| UnrealPy | 0 | 29 | 0 | 1730 | 209 | 37591 | 42337 | 10 |
| UnrealPy Native | 0 | 29 | 0 | 1730 | 209 | 37591 | 42337 | 10 |
| UnrealPy Native, typed | 0 | 29 | 0 | 1730 | 209 | 37591 | 42337 | 10 |
| Blueprints | 0 | 29 | 0 | 1730 | 209 | 37591 | 42345 | 10 |

UnrealPy and UnrealPy Native ended the game in the same state in every run: kills, monsters awake and dead, their health, the objects, the generator's state, the clock.
UnrealPy and UnrealPy Native, typed ended the game in the same state in every run: kills, monsters awake and dead, their health, the objects, the generator's state, the clock.
UnrealPy and Blueprints ended the game in the same state in every run: kills, monsters awake and dead, their health, the objects, the generator's state, the clock.

Monster positions at the end (the engine moves the monsters; allowed 16 map units):

- UnrealPy, its own runs: the same monster at most 0.000 map units apart.
- UnrealPy against UnrealPy Native: at most 0.000 map units apart.
- UnrealPy against UnrealPy Native, typed: at most 0.000 map units apart.
- UnrealPy against Blueprints: at most 5.746 map units apart.
- UnrealPy Native, its own runs: the same monster at most 0.000 map units apart.
- UnrealPy Native against UnrealPy Native, typed: at most 0.000 map units apart.
- UnrealPy Native against Blueprints: at most 5.746 map units apart.
- UnrealPy Native, typed, its own runs: the same monster at most 0.000 map units apart.
- UnrealPy Native, typed against Blueprints: at most 5.746 map units apart.
- Blueprints, its own runs: the same monster at most 0.160 map units apart.

- UnrealPy: engine frames between two timed frames [1] (1 is one frame each).
- UnrealPy Native: engine frames between two timed frames [1] (1 is one frame each).
- UnrealPy Native, typed: engine frames between two timed frames [1] (1 is one frame each).
- Blueprints: engine frames between two timed frames [1] (1 is one frame each); world delta [0.0333333350718021].

