# Blueprint against Python: 2026-11-20

## Conditions

- Engine 5.9.0-60351404+++UE5+Release-5.9 (Python side), 5.9.0-60351404+++UE5+Release-5.9 (Blueprint editor side), 5.9.0-60351404+++UE5+Release-5.9 (Blueprint cooked side), the launcher build, on one machine (Intel64 Family 6 Model 183 Stepping 1, GenuineIntel, Windows-11-10.0.26300-SP0).
- Python: 3.11.8, interpreted, the Python game (unrealpy-freedoom) at its branch `t3/blueprint-benchmark`, commit 3f15b2e run by `UnrealEditor-Cmd.exe` in `-game -nullrhi`, the engine stepping by a fixed 1/60 s. Its random numbers come from the Blueprint game's generator (installed by the benchmark), seeded the same. Lit mode supported: False (when it is, the Python game also computes normals for every mesh section; the port never does).
- Blueprint editor: the Blueprints are **uncooked and run by the Blueprint virtual machine of the editor**, in a Play-In-Editor session of a headless editor (`UnrealEditor-Cmd.exe -nullrhi`), driven by editor Python (`bench/blueprint_bench.py`). The editor compiles Blueprints with debugging data (tracepoints in the bytecode).
- Blueprint cooked: the same Blueprints, **cooked and packaged** (`RunUAT BuildCookRun -cook -stage -pak -clientconfig=Development`, Win64), run by the packaged game (the engine's precompiled Development `UnrealGame.exe`) without a renderer, the engine stepping by a fixed 1/60 s; the cook compiles Blueprints without debugging data. A Blueprint game mode (`BenchGame`, `Blueprints/doom/benchrun.py`) drives the same benchmark functions as the editor side, frame by frame (`bench/run_cooked.py`). Still the Blueprint virtual machine: there is no nativization in UE 5.
- Map: Freedoom E1M1; the second half of the functions run on that map loaded again at skill 3 with generator seed 1. Each time is the best of three runs of `count` calls, per call, net of the loop named as its base.
- Command lines: Python `-nullrhi -unattended -nosplash -nopause -UseFixedTimeStep -FPS=60 -UnrealPyRun=C:\workspace\canestudios\blueprint-freedoom\bench\python_bench.py:main -UnrealPyResult=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\python-run.json -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\python.log -game`; Blueprint editor `-ModelContextProtocolStartServer -unattended -nosplash -nopause -nullrhi -UseFixedTimeStep -FPS=60 -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\Logs\McpEditor.log`; Blueprint cooked `/Engine/Maps/Entry?game=/Game/DoomBP/BenchGame.BenchGame_C -nullrhi -unattended -nosplash -nopause -UseFixedTimeStep -FPS=60 -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\cooked.log -BenchMap=E1M1 -BenchSeed=1 -BenchJobs=empty:200000;base_xy:200000;locate_sector:20000;sector_at:50000;floor:50000;sector_floor:100000;ceiling:100000;neighbours:200;state_frame:50000;weapon_frame:50000;view_rotation:100000;sprite_view:50000;find_sprite_view:200;segments_cross:50000;portal_open:50000;search_portals:200;route:20000;noise_alert:100;targets:5000;plan_movers:3;build_portals:10;weapon_time:50000:scene;sprite_material:20000;show_sprite:5000;ray:5000;sees:5000;closest_player:20000;in_reach:20000;look:5000;think:1000;tick_asleep:2000;tick_awake:2000;cross_lines:300;use:300;squeeze:300;refresh_all:30;refresh_door:100;tick_materials:2000;specials_tick:2000;aim_direction:300;blast:300;base_player:20000;pickup:5000;hurt:5000;build:2;restart:3;menu_rows:5000;console_execute:2000;console_apply:2000;current_ammo:50000;secret_total:2000;where_am_i:5000;snapshot:20 -BenchFrame=1:0.016666666666666666:60:600:5`.

## Function by function

### Loops

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `empty` | 200,000 |  | 0.029 | 2.265 | 0.215 | 78.6x | 7.5x | 10.5x | yes |
| `base_xy` | 200,000 |  | 0.052 | 3.045 | 0.592 | 58.7x | 11.4x | 5.1x | yes |
| `base_player` [1] | 20,000 |  | 0.256 | 3.947 | 0.427 | 15.4x | 1.7x | 9.2x | yes |

### Level queries and geometry

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `locate_sector` | 20,000 | `base_xy` | 1.599 | 28.722 | 8.112 | 18.0x | 5.1x | 3.5x | yes |
| `sector_at` | 50,000 | `base_xy` | 0.177 | 2.787 | 0.742 | 15.8x | 4.2x | 3.8x | yes |
| `floor` | 50,000 | `base_xy` | 0.341 | 5.300 | 1.510 | 15.6x | 4.4x | 3.5x | yes |
| `sector_floor` | 100,000 | `empty` | 0.105 | 2.538 | 0.694 | 24.2x | 6.6x | 3.7x | yes |
| `ceiling` | 100,000 | `empty` | 0.139 | 3.680 | 0.780 | 26.4x | 5.6x | 4.7x | yes |
| `neighbours` | 200 | `empty` | 83.831 | 3,500.3 | 1,085.5 | 41.8x | 12.9x | 3.2x | yes |
| `segments_cross` | 50,000 | `empty` | 0.536 | 12.628 | 2.863 | 23.5x | 5.3x | 4.4x | yes |

### Animation and sprites

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `state_frame` | 50,000 | `empty` | 0.499 | 34.360 | 5.657 | 68.9x | 11.3x | 6.1x | yes |
| `weapon_frame` | 50,000 | `empty` | 0.192 | 20.332 | 3.749 | 106.1x | 19.6x | 5.4x | yes |
| `view_rotation` | 100,000 | `empty` | 0.218 | 3.139 | 0.602 | 14.4x | 2.8x | 5.2x | yes |
| `sprite_view` | 50,000 | `empty` | 0.170 | 5.984 | 1.701 | 35.3x | 10.0x | 3.5x | yes |
| `find_sprite_view` | 200 | `empty` | 45.065 | 3,692.0 | 1,230.9 | 81.9x | 27.3x | 3.0x | yes |
| `weapon_time` | 50,000 | `empty` | 0.276 | 16.885 | 3.024 | 61.3x | 11.0x | 5.6x | yes |
| `sprite_material` [2] | 20,000 | `empty` | 0.133 | 5.104 | 1.742 | 38.2x | 13.1x | 2.9x | yes |

### Scans over the map's lines and things

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `targets` | 5,000 | `empty` | 4.334 | 660.4 | 140.9 | 152.4x | 32.5x | 4.7x | yes |
| `cross_lines` [3] | 300 | `empty` | 44.256 | 2,930.3 | 711.5 | 66.2x | 16.1x | 4.1x | yes |
| `use` [4] | 300 | `empty` | 104.7 | 3,997.1 | 1,223.0 | 38.2x | 11.7x | 3.3x | yes |
| `squeeze` [5] | 300 | `empty` | 61.211 | 2,240.0 | 274.3 | 36.6x | 4.5x | 8.2x | yes |
| `refresh_all` [6] | 30 |  | 983.4 | 31,013 | 5,853.1 | 31.5x | 6.0x | 5.3x | yes |
| `specials_tick` [7] | 2,000 | `empty` | 7.841 | 705.6 | 107.1 | 90.0x | 13.7x | 6.6x | yes |

### Monster AI and pathfinding

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `portal_open` | 50,000 | `empty` | 0.596 | 9.231 | 2.485 | 15.5x | 4.2x | 3.7x | yes |
| `search_portals` | 200 | `empty` | 47.725 | 1,407.9 | 297.9 | 29.5x | 6.2x | 4.7x | yes |
| `route` | 20,000 | `empty` | 0.734 | 10.663 | 3.340 | 14.5x | 4.6x | 3.2x | yes |
| `noise_alert` | 100 | `empty` | 220.3 | 3,885.6 | 1,186.9 | 17.6x | 5.4x | 3.3x | yes |
| `sees` [8] | 5,000 | `empty` | 4.419 | 8.652 | 3.738 | 2.0x | 0.8x | 2.3x | yes |
| `closest_player` [9] | 20,000 | `empty` | 2.075 | 20.193 | 3.442 | 9.7x | 1.7x | 5.9x | yes |
| `in_reach` [10] | 20,000 | `empty` | 1.148 | 11.697 | 2.662 | 10.2x | 2.3x | 4.4x | yes |
| `look` [11] | 5,000 | `empty` | 5.923 | 18.087 | 5.739 | 3.1x | 1.0x | 3.2x | yes |
| `think` [12] | 1,000 | `empty` | 9.634 | 55.394 | 12.570 | 5.7x | 1.3x | 4.4x | yes |
| `tick_asleep` [13] | 2,000 | `empty` | 7.889 | 79.121 | 16.056 | 10.0x | 2.0x | 4.9x | yes |
| `tick_awake` [14] | 2,000 | `empty` | 15.660 | 144.3 | 30.336 | 9.2x | 1.9x | 4.8x | yes |

### Calls into the engine

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `show_sprite` [15] | 5,000 | `empty` | 2.193 | 11.720 | 3.757 | 5.3x | 1.7x | 3.1x | yes |
| `ray` [16] | 5,000 | `empty` | 3.826 | 9.207 | 3.978 | 2.4x | 1.0x | 2.3x | yes |
| `refresh_door` [17] | 100 |  | 3,801.8 | 4,083.6 | 2,949.7 | 1.1x | 0.8x | 1.4x | yes |
| `tick_materials` [18] | 2,000 | `empty` | 8.489 | 60.364 | 17.571 | 7.1x | 2.1x | 3.4x | yes |
| `aim_direction` [19] | 300 | `empty` | 90.275 | 511.6 | 107.3 | 5.7x | 1.2x | 4.8x | yes |
| `blast` [20] | 300 | `empty` | 113.7 | 1,462.6 | 315.4 | 12.9x | 2.8x | 4.6x | yes |

### Player state

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `pickup` [21] | 5,000 | `base_player` | 13.565 | 28.427 | 8.615 | 2.1x | 0.6x | 3.3x | yes |
| `hurt` [22] | 5,000 | `base_player` | 9.730 | 17.541 | 4.357 | 1.8x | 0.4x | 4.0x | yes |

### Level setup

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `plan_movers` | 3 |  | 16,483 | 732,598 | 223,164 | 44.4x | 13.5x | 3.3x | yes |
| `build_portals` | 10 |  | 374.4 | 7,912.6 | 3,228.5 | 21.1x | 8.6x | 2.5x | yes |
| `build` [23] | 2 |  | 1,993,351 | 3,178,770 | 1,843,214 | 1.6x | 0.9x | 1.7x | yes |
| `restart` [24] | 3 |  | 21,048 | 128,601 | 30,123 | 6.1x | 1.4x | 4.3x | yes |

### Menus, console and saves

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `menu_rows` [25] | 5,000 | `empty` | 0.563 | 13.655 | 5.635 | 24.3x | 10.0x | 2.4x | yes |
| `console_execute` [26] | 2,000 | `empty` | 0.952 | 23.029 | 5.365 | 24.2x | 5.6x | 4.3x | yes |
| `console_apply` [27] | 2,000 | `empty` | 1.075 | 42.313 | 10.181 | 39.4x | 9.5x | 4.2x | yes |
| `current_ammo` [28] | 50,000 | `empty` | 0.453 | 6.231 | 1.474 | 13.8x | 3.3x | 4.2x | yes |
| `secret_total` [29] | 2,000 | `empty` | 6.788 | 683.4 | 140.5 | 100.7x | 20.7x | 4.9x | yes |
| `where_am_i` [30] | 5,000 | `empty` | 1.489 | 9.680 | 3.028 | 6.5x | 2.0x | 3.2x | yes |
| `snapshot` [31] | 20 |  | 1,859.6 | 5,506.6 | 1,203.6 | 3.0x | 0.6x | 4.6x | yes |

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
21. `pickup`: eight kinds of pickup in turn, each one taken; it plays a sound and shows a message. Python's message is a client RPC (a UFunction call), the port's a plain function.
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

## Whole frames

Freedoom E1M1, skill 3, generator seed 1; every monster awake and hunting, the marine standing at its start in god mode. 600 frames of 16.667 ms of game time each (the engine steps by the same fixed time), after 60 frames in which the engine runs while the game's title menu holds it (the things settle on their floors). Runs: 5 Python, 5 editor, 5 cooked; each from a fresh load of the level.

What is timed, the same way on every side: the engine is paused, so that no actor of the game ticks by itself, and the benchmark calls in each frame the game mode's `tick`, then the `tick` of every monster, then that of every other object of the level whose tick is enabled (items, barrels, effects, missiles; one with a tick interval only when it is due), then the marine's. Only the character movement of the monsters and the marine keeps ticking on its own (`SetTickableWhenPaused`), as engine work outside the timing. Not included: the engine's frame (movement, physics, rendering), the player controller (it ticks while paused, and returns at once: input is off), the HUD and the player state. The other actors' time is the sum of their tick calls; the monsters', the game mode's and the marine's are timed around their loops.

Milliseconds per frame, the median of the runs' means (lowest to highest run in brackets):

| Part | Python (ms) | Blueprint editor (ms) | Blueprint cooked (ms) | Editor / Python | Cooked / Python | Editor / cooked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| game mode tick | 0.122 (0.121 to 0.124) | 1.136 (1.111 to 1.147) | 0.193 (0.192 to 0.197) | 9.3x | 1.6x | 5.9x |
| monster ticks | 0.511 (0.509 to 0.522) | 4.392 (4.309 to 4.446) | 0.884 (0.876 to 0.898) | 8.6x | 1.7x | 5.0x |
| other actors' ticks | 0.116 (0.115 to 0.118) | 1.738 (1.729 to 1.780) | 0.332 (0.329 to 0.337) | 15.0x | 2.9x | 5.2x |
| marine tick | 0.004 (0.003 to 0.004) | 0.023 (0.022 to 0.023) | 0.004 (0.004 to 0.004) | 6.4x | 1.1x | 5.9x |
| **total** | 0.752 (0.749 to 0.768) | 7.300 (7.180 to 7.395) | 1.412 (1.404 to 1.435) | 9.7x | 1.9x | 5.2x |

The Python game mode's tick does work the port does not have yet: it mirrors the level into the replicated game state (`publish`) and encodes the player state for replication (`sync`). Those took 0.029 (0.028 to 0.030) ms per frame of the Python figure above; the Python game mode's tick without them is 0.094 (0.093 to 0.095) ms per frame.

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

