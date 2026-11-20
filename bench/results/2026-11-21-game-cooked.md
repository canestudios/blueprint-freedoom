# Blueprint against Python: 2026-11-21

## Conditions

- Engine 5.9.0-60351404+++UE5+Release-5.9 (Python side), 5.9.0-60351404+++UE5+Release-5.9 (Blueprint editor side), 5.9.0-60351404+++UE5+Release-5.9 (Blueprint cooked side), the launcher build, on one machine (Intel64 Family 6 Model 183 Stepping 1, GenuineIntel, Windows-11-10.0.26300-SP0).
- Python: 3.11.8, interpreted, the unmodified Python game (unrealpy-freedoom) run by `UnrealEditor-Cmd.exe` in `-game -nullrhi`, the engine stepping by a fixed 1/60 s. Its random numbers come from the Blueprint game's generator (installed by the benchmark), seeded the same. Lit mode supported: False (when it is, the Python game also computes normals for every mesh section; the port never does).
- Blueprint editor: the Blueprints are **uncooked and run by the Blueprint virtual machine of the editor**, in a Play-In-Editor session of a headless editor (`UnrealEditor-Cmd.exe -nullrhi`), driven by editor Python (`bench/blueprint_bench.py`). The editor compiles Blueprints with debugging data (tracepoints in the bytecode).
- Blueprint cooked: the same Blueprints, **cooked and packaged** (`RunUAT BuildCookRun -cook -stage -pak -clientconfig=Development`, Win64), run by the packaged game (the engine's precompiled Development `UnrealGame.exe`) without a renderer, the engine stepping by a fixed 1/60 s; the cook compiles Blueprints without debugging data. A Blueprint game mode (`BenchGame`, `Blueprints/doom/benchrun.py`) drives the same benchmark functions as the editor side, frame by frame (`bench/run_cooked.py`). Still the Blueprint virtual machine: there is no nativization in UE 5.
- Map: Freedoom E1M1; the second half of the functions run on that map loaded again at skill 3 with generator seed 1. Each time is the best of three runs of `count` calls, per call, net of the loop named as its base.
- Command lines: Python `-nullrhi -unattended -nosplash -nopause -UseFixedTimeStep -FPS=60 -UnrealPyRun=C:\workspace\canestudios\blueprint-freedoom\bench\python_bench.py:main -UnrealPyResult=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\python-run.json -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\python.log -game`; Blueprint editor `-ModelContextProtocolStartServer -unattended -nosplash -nopause -nullrhi -UseFixedTimeStep -FPS=60 -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\Logs\McpEditor.log`; Blueprint cooked `/Engine/Maps/Entry?game=/Game/DoomBP/BenchGame.BenchGame_C -nullrhi -unattended -nosplash -nopause -UseFixedTimeStep -FPS=60 -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\cooked.log -BenchMap=E1M1 -BenchSeed=1 -BenchJobs=empty:200000;base_xy:200000;locate_sector:20000;sector_at:50000;floor:50000;sector_floor:100000;ceiling:100000;neighbours:200;state_frame:50000;weapon_frame:50000;view_rotation:100000;sprite_view:50000;find_sprite_view:200;segments_cross:50000;portal_open:50000;search_portals:200;route:20000;noise_alert:100;targets:5000;plan_movers:3;build_portals:10;weapon_time:50000:scene;sprite_material:20000;show_sprite:5000;ray:5000;sees:5000;closest_player:20000;in_reach:20000;look:5000;think:1000;tick_asleep:2000;tick_awake:2000;cross_lines:300;use:300;squeeze:300;refresh_all:30;refresh_door:100;tick_materials:2000;specials_tick:2000;aim_direction:300;blast:300;base_player:20000;pickup:5000;hurt:5000;build:2;restart:3;menu_rows:5000;console_execute:2000;console_apply:2000;current_ammo:50000;secret_total:2000;where_am_i:5000;snapshot:20;mover_values:5000;intermission_stats:5000;surface_normals:200;sector_factor:50000;hash_noise:100000 -BenchFrame=1:0.016666666666666666:60:600:5`.

## Function by function

### Loops

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `empty` | 200,000 |  | 0.029 | 2.221 | 0.214 | 76.1x | 7.3x | 10.4x | yes |
| `base_xy` | 200,000 |  | 0.053 | 3.302 | 0.599 | 62.4x | 11.3x | 5.5x | yes |
| `base_player` [1] | 20,000 |  | 0.252 | 9.957 | 0.962 | 39.5x | 3.8x | 10.3x | yes |

### Level queries and geometry

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `locate_sector` | 20,000 | `base_xy` | 1.689 | 28.691 | 8.207 | 17.0x | 4.9x | 3.5x | yes |
| `sector_at` | 50,000 | `base_xy` | 0.171 | 2.687 | 0.697 | 15.7x | 4.1x | 3.9x | yes |
| `floor` | 50,000 | `base_xy` | 0.331 | 5.292 | 1.507 | 16.0x | 4.6x | 3.5x | yes |
| `sector_floor` | 100,000 | `empty` | 0.107 | 2.809 | 0.717 | 26.3x | 6.7x | 3.9x | yes |
| `ceiling` | 100,000 | `empty` | 0.139 | 3.719 | 0.797 | 26.8x | 5.7x | 4.7x | yes |
| `neighbours` | 200 | `empty` | 80.621 | 3,553.9 | 1,082.6 | 44.1x | 13.4x | 3.3x | yes |
| `segments_cross` | 50,000 | `empty` | 0.548 | 12.307 | 2.887 | 22.5x | 5.3x | 4.3x | yes |

### Animation and sprites

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `state_frame` | 50,000 | `empty` | 0.502 | 34.194 | 5.778 | 68.2x | 11.5x | 5.9x | yes |
| `weapon_frame` | 50,000 | `empty` | 0.183 | 19.493 | 3.855 | 106.7x | 21.1x | 5.1x | yes |
| `view_rotation` | 100,000 | `empty` | 0.220 | 2.846 | 0.626 | 12.9x | 2.8x | 4.5x | yes |
| `sprite_view` | 50,000 | `empty` | 0.179 | 6.049 | 1.721 | 33.8x | 9.6x | 3.5x | yes |
| `find_sprite_view` | 200 | `empty` | 47.480 | 3,637.6 | 1,275.6 | 76.6x | 26.9x | 2.9x | yes |
| `weapon_time` | 50,000 | `empty` | 0.285 | 18.059 | 3.050 | 63.3x | 10.7x | 5.9x | yes |
| `sprite_material` [2] | 20,000 | `empty` | 0.124 | 4.786 | 1.761 | 38.6x | 14.2x | 2.7x | yes |

### Scans over the map's lines and things

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `targets` | 5,000 | `empty` | 4.330 | 705.6 | 142.0 | 163.0x | 32.8x | 5.0x | yes |
| `cross_lines` [3] | 300 | `empty` | 45.623 | 2,971.7 | 730.6 | 65.1x | 16.0x | 4.1x | yes |
| `use` [4] | 300 | `empty` | 105.5 | 4,039.5 | 1,254.6 | 38.3x | 11.9x | 3.2x | yes |
| `squeeze` [5] | 300 | `empty` | 61.067 | 2,306.0 | 283.2 | 37.8x | 4.6x | 8.1x | yes |
| `refresh_all` [6] | 30 |  | 997.1 | 33,379 | 5,962.0 | 33.5x | 6.0x | 5.6x | yes |
| `specials_tick` [7] | 2,000 | `empty` | 8.131 | 755.3 | 107.5 | 92.9x | 13.2x | 7.0x | yes |

### Monster AI and pathfinding

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `portal_open` | 50,000 | `empty` | 0.576 | 9.084 | 2.487 | 15.8x | 4.3x | 3.7x | yes |
| `search_portals` | 200 | `empty` | 46.429 | 1,434.6 | 301.4 | 30.9x | 6.5x | 4.8x | yes |
| `route` | 20,000 | `empty` | 0.732 | 10.648 | 3.398 | 14.5x | 4.6x | 3.1x | yes |
| `noise_alert` | 100 | `empty` | 213.1 | 3,972.1 | 1,208.5 | 18.6x | 5.7x | 3.3x | yes |
| `sees` [8] | 5,000 | `empty` | 4.528 | 8.774 | 3.967 | 1.9x | 0.9x | 2.2x | yes |
| `closest_player` [9] | 20,000 | `empty` | 2.030 | 20.452 | 3.459 | 10.1x | 1.7x | 5.9x | yes |
| `in_reach` [10] | 20,000 | `empty` | 1.076 | 11.569 | 2.722 | 10.8x | 2.5x | 4.3x | yes |
| `look` [11] | 5,000 | `empty` | 5.929 | 20.061 | 5.758 | 3.4x | 1.0x | 3.5x | yes |
| `think` [12] | 1,000 | `empty` | 9.986 | 58.757 | 13.357 | 5.9x | 1.3x | 4.4x | yes |
| `tick_asleep` [13] | 2,000 | `empty` | 8.862 | 81.436 | 17.223 | 9.2x | 1.9x | 4.7x | yes |
| `tick_awake` [14] | 2,000 | `empty` | 17.098 | 149.1 | 31.691 | 8.7x | 1.9x | 4.7x | yes |

### Calls into the engine

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `show_sprite` [15] | 5,000 | `empty` | 2.354 | 10.909 | 3.675 | 4.6x | 1.6x | 3.0x | yes |
| `ray` [16] | 5,000 | `empty` | 3.777 | 9.667 | 4.065 | 2.6x | 1.1x | 2.4x | yes |
| `refresh_door` [17] | 100 |  | 3,827.2 | 4,254.9 | 3,170.3 | 1.1x | 0.8x | 1.3x | yes |
| `tick_materials` [18] | 2,000 | `empty` | 8.624 | 61.768 | 17.552 | 7.2x | 2.0x | 3.5x | yes |
| `aim_direction` [19] | 300 | `empty` | 90.821 | 511.4 | 107.7 | 5.6x | 1.2x | 4.7x | yes |
| `blast` [20] | 300 | `empty` | 117.5 | 1,522.4 | 313.6 | 13.0x | 2.7x | 4.9x | yes |

### Player state

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `pickup` [21] | 5,000 | `base_player` | 14.773 | 36.366 | 9.358 | 2.5x | 0.6x | 3.9x | yes |
| `hurt` [22] | 5,000 | `base_player` | 10.191 | 24.838 | 5.373 | 2.4x | 0.5x | 4.6x | yes |

### Level setup

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `plan_movers` | 3 |  | 18,136 | 744,676 | 228,347 | 41.1x | 12.6x | 3.3x | yes |
| `build_portals` | 10 |  | 384.1 | 8,121.5 | 3,321.1 | 21.1x | 8.6x | 2.4x | yes |
| `build` [23] | 2 |  | 2,105,791 | 3,327,453 | 1,924,049 | 1.6x | 0.9x | 1.7x | yes |
| `restart` [24] | 3 |  | 24,635 | 138,481 | 29,206 | 5.6x | 1.2x | 4.7x | yes |

### Menus, console and saves

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `menu_rows` [25] | 5,000 | `empty` | 0.555 | 15.021 | 5.499 | 27.1x | 9.9x | 2.7x | yes |
| `console_execute` [26] | 2,000 | `empty` | 0.961 | 23.662 | 5.420 | 24.6x | 5.6x | 4.4x | yes |
| `console_apply` [27] | 2,000 | `empty` | 1.111 | 47.807 | 10.539 | 43.0x | 9.5x | 4.5x | yes |
| `current_ammo` [28] | 50,000 | `empty` | 0.464 | 6.589 | 1.467 | 14.2x | 3.2x | 4.5x | yes |
| `secret_total` [29] | 2,000 | `empty` | 6.809 | 670.6 | 141.9 | 98.5x | 20.8x | 4.7x | yes |
| `where_am_i` [30] | 5,000 | `empty` | 1.501 | 9.071 | 3.063 | 6.0x | 2.0x | 3.0x | yes |
| `snapshot` [31] | 20 |  | 1,851.9 | 5,426.1 | 1,207.5 | 2.9x | 0.7x | 4.5x | yes |

### Network game and lit mode

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `mover_values` [32] | 5,000 | `empty` | 11.518 | 954.4 | 206.4 | 82.9x | 17.9x | 4.6x | yes |
| `intermission_stats` [33] | 5,000 | `empty` | 10.207 | 694.6 | 149.8 | 68.1x | 14.7x | 4.6x | yes |
| `surface_normals` [34] | 200 | `empty` | 725.8 | 19,672 | 2,644.4 | 27.1x | 3.6x | 7.4x | yes |
| `sector_factor` [35] | 50,000 | `empty` | 0.152 | 4.938 | 1.084 | 32.4x | 7.1x | 4.6x | yes |
| `hash_noise` [36] | 100,000 | `empty` | 0.072 | 2.302 | 0.466 | 31.8x | 6.4x | 4.9x | yes |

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

Freedoom E1M1, skill 3, generator seed 1; every monster awake and hunting, the marine standing at its start in god mode. 600 frames of 16.667 ms of game time each (the engine steps by the same fixed time), after 60 frames in which the engine runs while the game's title menu holds it (the things settle on their floors). Runs: 5 Python, 5 editor, 5 cooked; each from a fresh load of the level.

What is timed, the same way on every side: the engine is paused, so that no actor of the game ticks by itself, and the benchmark calls in each frame the game mode's `tick`, then the `tick` of every monster, then that of every other object of the level whose tick is enabled (items, barrels, effects, missiles; one with a tick interval only when it is due), then the marine's. Only the character movement of the monsters and the marine keeps ticking on its own (`SetTickableWhenPaused`), as engine work outside the timing. Not included: the engine's frame (movement, physics, rendering), the player controller (it ticks while paused, and returns at once: input is off), the HUD and the player state. The other actors' time is the sum of their tick calls; the monsters', the game mode's and the marine's are timed around their loops.

Milliseconds per frame, the median of the runs' means (lowest to highest run in brackets):

| Part | Python (ms) | Blueprint editor (ms) | Blueprint cooked (ms) | Editor / Python | Cooked / Python | Editor / cooked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| game mode tick | 0.132 (0.127 to 0.142) | 2.845 (2.796 to 2.855) | 0.517 (0.516 to 0.520) | 21.5x | 3.9x | 5.5x |
| monster ticks | 0.552 (0.547 to 0.557) | 4.540 (4.508 to 4.577) | 0.918 (0.914 to 0.920) | 8.2x | 1.7x | 4.9x |
| other actors' ticks | 0.121 (0.120 to 0.123) | 1.779 (1.769 to 1.788) | 0.344 (0.340 to 0.345) | 14.6x | 2.8x | 5.2x |
| marine tick | 0.004 (0.004 to 0.004) | 0.025 (0.025 to 0.026) | 0.004 (0.004 to 0.004) | 6.7x | 1.1x | 6.0x |
| **total** | 0.815 (0.799 to 0.821) | 9.183 (9.108 to 9.230) | 1.784 (1.780 to 1.785) | 11.3x | 2.2x | 5.1x |

Other actors ticked per frame on average: Python 23.333 (23.333 to 23.333), Blueprint editor 23.333 (23.333 to 23.333), Blueprint cooked 23.333 (23.333 to 23.333).

How the scene ended (the last run of each side):

| | kills | monsters awake | dead | monster health | objects | generator state | monster positions | game clock |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Python | 0 | 29 | 0 | 1730 | 209 | 29160 | 42316 | 10 |
| Blueprint editor | 0 | 29 | 0 | 1730 | 209 | 29160 | 42316 | 10 |
| Blueprint cooked | 0 | 29 | 0 | 1730 | 209 | 29160 | 42316 | 10 |

Python and Blueprint editor ended the scene in the same state, in every run.
Python and Blueprint cooked ended the scene in the same state, in every run.

Monster positions at the end, Python against Blueprint editor: the same monster is at most 0.081 map units apart between any run of one side and any run of the other.
Monster positions at the end, Python against Blueprint cooked: the same monster is at most 0.081 map units apart between any run of one side and any run of the other.
Blueprint editor against Blueprint cooked: at most 0.081 map units.

- Python: engine frames between two timed frames [1] (1 is one frame each).
- Blueprint editor: engine frames between two timed frames [1] (1 is one frame each); world delta [0.01666666753590107].
- Blueprint cooked: engine frames between two timed frames [1] (1 is one frame each); world delta [0.0166666675359011].

