# Blueprint against Python: 2026-11-20

## Conditions

- Engine 5.9.0-60351404+++UE5+Release-5.9 (Python side), 5.9.0-60351404+++UE5+Release-5.9 (Blueprint editor side), 5.9.0-60351404+++UE5+Release-5.9 (Blueprint cooked side), the launcher build, on one machine (Intel64 Family 6 Model 183 Stepping 1, GenuineIntel, Windows-11-10.0.26300-SP0).
- Python: 3.11.8, interpreted, the unmodified Python game (unrealpy-freedoom) run by `UnrealEditor-Cmd.exe` in `-game -nullrhi`, the engine stepping by a fixed 1/60 s. Its random numbers come from the Blueprint game's generator (installed by the benchmark), seeded the same. Lit mode supported: False (when it is, the Python game also computes normals for every mesh section; the port never does).
- Blueprint editor: the Blueprints are **uncooked and run by the Blueprint virtual machine of the editor**, in a Play-In-Editor session of a headless editor (`UnrealEditor-Cmd.exe -nullrhi`), driven by editor Python (`bench/blueprint_bench.py`). The editor compiles Blueprints with debugging data (tracepoints in the bytecode).
- Blueprint cooked: the same Blueprints, **cooked and packaged** (`RunUAT BuildCookRun -cook -stage -pak -clientconfig=Development`, Win64), run by the packaged game (the engine's precompiled Development `UnrealGame.exe`) without a renderer, the engine stepping by a fixed 1/60 s; the cook compiles Blueprints without debugging data. A Blueprint game mode (`BenchGame`, `Blueprints/doom/benchrun.py`) drives the same benchmark functions as the editor side, frame by frame (`bench/run_cooked.py`). Still the Blueprint virtual machine: there is no nativization in UE 5.
- Map: Freedoom E1M1; the second half of the functions run on that map loaded again at skill 3 with generator seed 1. Each time is the best of three runs of `count` calls, per call, net of the loop named as its base.
- Command lines: Python `-nullrhi -unattended -nosplash -nopause -UseFixedTimeStep -FPS=60 -UnrealPyRun=C:\workspace\canestudios\blueprint-freedoom\bench\python_bench.py:main -UnrealPyResult=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\python-run.json -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\python.log -game`; Blueprint editor `-ModelContextProtocolStartServer -unattended -nosplash -nopause -nullrhi -UseFixedTimeStep -FPS=60 -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\Logs\McpEditor.log`; Blueprint cooked `/Engine/Maps/Entry?game=/Game/DoomBP/BenchGame.BenchGame_C -nullrhi -unattended -nosplash -nopause -UseFixedTimeStep -FPS=60 -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\cooked.log -BenchMap=E1M1 -BenchSeed=1 -BenchJobs=empty:200000;base_xy:200000;locate_sector:20000;sector_at:50000;floor:50000;sector_floor:100000;ceiling:100000;neighbours:200;state_frame:50000;weapon_frame:50000;view_rotation:100000;sprite_view:50000;find_sprite_view:200;segments_cross:50000;portal_open:50000;search_portals:200;route:20000;noise_alert:100;targets:5000;plan_movers:3;build_portals:10;weapon_time:50000:scene;sprite_material:20000;show_sprite:5000;ray:5000;sees:5000;closest_player:20000;in_reach:20000;look:5000;think:1000;tick_asleep:2000;tick_awake:2000;cross_lines:300;use:300;squeeze:300;refresh_all:30;refresh_door:100;tick_materials:2000;specials_tick:2000;aim_direction:300;blast:300;base_player:20000;pickup:5000;hurt:5000;build:2;restart:3;menu_rows:5000;console_execute:2000;console_apply:2000;current_ammo:50000;secret_total:2000;where_am_i:5000;snapshot:20 -BenchFrame=1:0.016666666666666666:60:600:5`.

## Function by function

### Loops

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `empty` | 200,000 |  | 0.029 | 4.159 | 0.213 | 144.8x | 7.4x | 19.5x | yes |
| `base_xy` | 200,000 |  | 0.051 | 4.764 | 0.599 | 93.4x | 11.7x | 8.0x | yes |
| `base_player` [1] | 20,000 |  | 0.240 | 4.986 | 0.411 | 20.7x | 1.7x | 12.1x | yes |

### Level queries and geometry

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `locate_sector` | 20,000 | `base_xy` | 1.632 | 28.726 | 7.977 | 17.6x | 4.9x | 3.6x | yes |
| `sector_at` | 50,000 | `base_xy` | 0.165 | 2.708 | 0.712 | 16.4x | 4.3x | 3.8x | yes |
| `floor` | 50,000 | `base_xy` | 0.324 | 4.475 | 1.519 | 13.8x | 4.7x | 2.9x | yes |
| `sector_floor` | 100,000 | `empty` | 0.098 | 1.495 | 0.712 | 15.2x | 7.2x | 2.1x | yes |
| `ceiling` | 100,000 | `empty` | 0.133 | 1.976 | 0.778 | 14.9x | 5.8x | 2.5x | yes |
| `neighbours` | 200 | `empty` | 81.486 | 3,501.5 | 1,078.2 | 43.0x | 13.2x | 3.2x | yes |
| `segments_cross` | 50,000 | `empty` | 0.502 | 12.217 | 2.865 | 24.4x | 5.7x | 4.3x | yes |

### Animation and sprites

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `state_frame` | 50,000 | `empty` | 0.490 | 32.608 | 5.701 | 66.6x | 11.6x | 5.7x | yes |
| `weapon_frame` | 50,000 | `empty` | 0.191 | 19.236 | 3.800 | 100.6x | 19.9x | 5.1x | yes |
| `view_rotation` | 100,000 | `empty` | 0.216 | 1.329 | 0.623 | 6.1x | 2.9x | 2.1x | yes |
| `sprite_view` | 50,000 | `empty` | 0.164 | 4.184 | 1.754 | 25.6x | 10.7x | 2.4x | yes |
| `find_sprite_view` | 200 | `empty` | 44.465 | 3,871.0 | 1,231.5 | 87.1x | 27.7x | 3.1x | yes |
| `weapon_time` | 50,000 | `empty` | 0.264 | 16.040 | 3.093 | 60.7x | 11.7x | 5.2x | yes |
| `sprite_material` [2] | 20,000 | `empty` | 0.127 | 4.684 | 1.850 | 36.9x | 14.6x | 2.5x | yes |

### Scans over the map's lines and things

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `targets` | 5,000 | `empty` | 4.243 | 665.6 | 140.5 | 156.9x | 33.1x | 4.7x | yes |
| `cross_lines` [3] | 300 | `empty` | 45.822 | 2,939.5 | 724.8 | 64.2x | 15.8x | 4.1x | yes |
| `use` [4] | 300 | `empty` | 104.7 | 4,008.5 | 1,261.6 | 38.3x | 12.0x | 3.2x | yes |
| `squeeze` [5] | 300 | `empty` | 61.218 | 2,243.7 | 282.4 | 36.7x | 4.6x | 7.9x | yes |
| `refresh_all` [6] | 30 |  | 969.7 | 30,458 | 5,896.5 | 31.4x | 6.1x | 5.2x | yes |
| `specials_tick` [7] | 2,000 | `empty` | 7.542 | 694.5 | 105.8 | 92.1x | 14.0x | 6.6x | yes |

### Monster AI and pathfinding

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `portal_open` | 50,000 | `empty` | 0.566 | 8.727 | 2.452 | 15.4x | 4.3x | 3.6x | yes |
| `search_portals` | 200 | `empty` | 46.342 | 1,420.6 | 296.3 | 30.7x | 6.4x | 4.8x | yes |
| `route` | 20,000 | `empty` | 0.690 | 10.666 | 3.411 | 15.5x | 4.9x | 3.1x | yes |
| `noise_alert` | 100 | `empty` | 212.9 | 3,839.0 | 1,216.6 | 18.0x | 5.7x | 3.2x | yes |
| `sees` [8] | 5,000 | `empty` | 4.517 | 7.807 | 3.771 | 1.7x | 0.8x | 2.1x | yes |
| `closest_player` [9] | 20,000 | `empty` | 2.023 | 18.937 | 3.451 | 9.4x | 1.7x | 5.5x | yes |
| `in_reach` [10] | 20,000 | `empty` | 1.109 | 10.368 | 2.708 | 9.3x | 2.4x | 3.8x | yes |
| `look` [11] | 5,000 | `empty` | 5.858 | 16.354 | 5.773 | 2.8x | 1.0x | 2.8x | yes |
| `think` [12] | 1,000 | `empty` | 9.830 | 55.609 | 12.633 | 5.7x | 1.3x | 4.4x | yes |
| `tick_asleep` [13] | 2,000 | `empty` | 8.455 | 82.344 | 16.748 | 9.7x | 2.0x | 4.9x | yes |
| `tick_awake` [14] | 2,000 | `empty` | 16.247 | 145.2 | 31.554 | 8.9x | 1.9x | 4.6x | yes |

### Calls into the engine

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `show_sprite` [15] | 5,000 | `empty` | 2.269 | 10.001 | 3.743 | 4.4x | 1.6x | 2.7x | yes |
| `ray` [16] | 5,000 | `empty` | 3.596 | 8.897 | 4.049 | 2.5x | 1.1x | 2.2x | yes |
| `refresh_door` [17] | 100 |  | 3,601.1 | 4,112.6 | 3,055.5 | 1.1x | 0.8x | 1.3x | yes |
| `tick_materials` [18] | 2,000 | `empty` | 8.138 | 63.381 | 17.291 | 7.8x | 2.1x | 3.7x | yes |
| `aim_direction` [19] | 300 | `empty` | 88.688 | 500.7 | 108.6 | 5.6x | 1.2x | 4.6x | yes |
| `blast` [20] | 300 | `empty` | 110.3 | 1,460.6 | 305.4 | 13.2x | 2.8x | 4.8x | yes |

### Player state

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `pickup` [21] | 5,000 | `base_player` | 13.445 | 28.992 | 8.364 | 2.2x | 0.6x | 3.5x | yes |
| `hurt` [22] | 5,000 | `base_player` | 9.593 | 17.778 | 4.268 | 1.9x | 0.4x | 4.2x | yes |

### Level setup

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `plan_movers` | 3 |  | 17,370 | 730,277 | 225,691 | 42.0x | 13.0x | 3.2x | yes |
| `build_portals` | 10 |  | 381.2 | 8,048.1 | 3,174.8 | 21.1x | 8.3x | 2.5x | yes |
| `build` [23] | 2 |  | 1,937,025 | 3,145,566 | 1,849,206 | 1.6x | 1.0x | 1.7x | yes |
| `restart` [24] | 3 |  | 21,062 | 127,754 | 28,563 | 6.1x | 1.4x | 4.5x | yes |

### Menus, console and saves

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `menu_rows` [25] | 5,000 | `empty` | 0.537 | 12.383 | 5.249 | 23.0x | 9.8x | 2.4x | yes |
| `console_execute` [26] | 2,000 | `empty` | 0.943 | 19.698 | 5.234 | 20.9x | 5.6x | 3.8x | yes |
| `console_apply` [27] | 2,000 | `empty` | 1.063 | 38.134 | 10.195 | 35.9x | 9.6x | 3.7x | yes |
| `current_ammo` [28] | 50,000 | `empty` | 0.444 | 4.694 | 1.538 | 10.6x | 3.5x | 3.1x | yes |
| `secret_total` [29] | 2,000 | `empty` | 6.505 | 686.2 | 142.0 | 105.5x | 21.8x | 4.8x | yes |
| `where_am_i` [30] | 5,000 | `empty` | 1.427 | 6.893 | 3.028 | 4.8x | 2.1x | 2.3x | yes |
| `snapshot` [31] | 20 |  | 1,705.2 | 5,262.4 | 1,237.1 | 3.1x | 0.7x | 4.3x | yes |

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
| game mode tick | 0.119 (0.116 to 0.123) | 1.117 (1.113 to 1.121) | 0.189 (0.189 to 0.190) | 9.4x | 1.6x | 5.9x |
| monster ticks | 0.529 (0.521 to 0.545) | 4.411 (4.405 to 4.466) | 0.892 (0.885 to 0.901) | 8.3x | 1.7x | 4.9x |
| other actors' ticks | 0.114 (0.113 to 0.117) | 1.767 (1.745 to 1.776) | 0.327 (0.326 to 0.330) | 15.5x | 2.9x | 5.4x |
| marine tick | 0.004 (0.004 to 0.004) | 0.024 (0.023 to 0.024) | 0.004 (0.004 to 0.004) | 6.3x | 1.0x | 6.4x |
| **total** | 0.768 (0.756 to 0.787) | 7.315 (7.293 to 7.378) | 1.415 (1.404 to 1.423) | 9.5x | 1.8x | 5.2x |

The Python game mode's tick does work the port does not have yet: it mirrors the level into the replicated game state (`publish`) and encodes the player state for replication (`sync`). Those took 0.029 (0.028 to 0.029) ms per frame of the Python figure above; the Python game mode's tick without them is 0.091 (0.088 to 0.094) ms per frame.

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

