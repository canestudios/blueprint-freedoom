# Blueprint against Python: 2026-11-20

## Conditions

- Engine 5.9.0-60351404+++UE5+Release-5.9 (Python side), 5.9.0-60351404+++UE5+Release-5.9 (Blueprint editor side), 5.9.0-60351404+++UE5+Release-5.9 (Blueprint cooked side), the launcher build, on one machine (Intel64 Family 6 Model 183 Stepping 1, GenuineIntel, Windows-11-10.0.26300-SP0).
- Python: 3.11.8, interpreted, the unmodified Python game (unrealpy-freedoom) run by `UnrealEditor-Cmd.exe` in `-game -nullrhi`, the engine stepping by a fixed 1/60 s. Its random numbers come from the Blueprint game's generator (installed by the benchmark), seeded the same. Lit mode supported: False (when it is, the Python game also computes normals for every mesh section; the port never does).
- Blueprint editor: the Blueprints are **uncooked and run by the Blueprint virtual machine of the editor**, in a Play-In-Editor session of a headless editor (`UnrealEditor-Cmd.exe -nullrhi`), driven by editor Python (`bench/blueprint_bench.py`). The editor compiles Blueprints with debugging data (tracepoints in the bytecode).
- Blueprint cooked: the same Blueprints, **cooked and packaged** (`RunUAT BuildCookRun -cook -stage -pak -clientconfig=Development`, Win64), run by the packaged game (the engine's precompiled Development `UnrealGame.exe`) without a renderer, the engine stepping by a fixed 1/60 s; the cook compiles Blueprints without debugging data. A Blueprint game mode (`BenchGame`, `Blueprints/doom/benchrun.py`) drives the same benchmark functions as the editor side, frame by frame (`bench/run_cooked.py`). Still the Blueprint virtual machine: there is no nativization in UE 5.
- Map: Freedoom E1M1; the second half of the functions run on that map loaded again at skill 3 with generator seed 1. Each time is the best of three runs of `count` calls, per call, net of the loop named as its base.
- Command lines: Python `-nullrhi -unattended -nosplash -nopause -UseFixedTimeStep -FPS=60 -UnrealPyRun=C:\workspace\canestudios\blueprint-freedoom\bench\python_bench.py:main -UnrealPyResult=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\python-run.json -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\python.log -game`; Blueprint editor `-ModelContextProtocolStartServer -unattended -nosplash -nopause -nullrhi -UseFixedTimeStep -FPS=60 -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\Logs\McpEditor.log`; Blueprint cooked `/Engine/Maps/Entry?game=/Game/DoomBP/BenchGame.BenchGame_C -nullrhi -unattended -nosplash -nopause -UseFixedTimeStep -FPS=60 -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\cooked.log -BenchMap=E1M1 -BenchSeed=1 -BenchJobs=empty:200000;base_xy:200000;locate_sector:20000;sector_at:50000;floor:50000;sector_floor:100000;ceiling:100000;neighbours:200;state_frame:50000;weapon_frame:50000;view_rotation:100000;sprite_view:50000;find_sprite_view:200;segments_cross:50000;portal_open:50000;search_portals:200;route:20000;noise_alert:100;targets:5000;plan_movers:3;build_portals:10;weapon_time:50000:scene;sprite_material:20000;show_sprite:5000;ray:5000;sees:5000;closest_player:20000;in_reach:20000;look:5000;think:1000;tick_asleep:2000;tick_awake:2000;cross_lines:300;use:300;squeeze:300;refresh_all:30;refresh_door:100;tick_materials:2000;specials_tick:2000;aim_direction:300;blast:300;base_player:20000;pickup:5000;hurt:5000;build:2;restart:3 -BenchFrame=1:0.016666666666666666:60:600:5`.

## Function by function

### Loops

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `empty` | 200,000 |  | 0.029 | 2.856 | 0.215 | 99.4x | 7.5x | 13.3x | yes |
| `base_xy` | 200,000 |  | 0.050 | 3.310 | 0.599 | 65.6x | 11.9x | 5.5x | yes |
| `base_player` [1] | 20,000 |  | 0.248 | 4.521 | 0.395 | 18.2x | 1.6x | 11.4x | yes |

### Level queries and geometry

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `locate_sector` | 20,000 | `base_xy` | 1.584 | 28.268 | 7.954 | 17.9x | 5.0x | 3.6x | yes |
| `sector_at` | 50,000 | `base_xy` | 0.174 | 2.315 | 0.680 | 13.3x | 3.9x | 3.4x | yes |
| `floor` | 50,000 | `base_xy` | 0.333 | 5.261 | 1.471 | 15.8x | 4.4x | 3.6x | yes |
| `sector_floor` | 100,000 | `empty` | 0.102 | 2.346 | 0.719 | 23.1x | 7.1x | 3.3x | yes |
| `ceiling` | 100,000 | `empty` | 0.136 | 3.343 | 0.779 | 24.6x | 5.7x | 4.3x | yes |
| `neighbours` | 200 | `empty` | 79.321 | 3,542.5 | 1,088.9 | 44.7x | 13.7x | 3.3x | yes |
| `segments_cross` | 50,000 | `empty` | 0.524 | 12.432 | 2.873 | 23.7x | 5.5x | 4.3x | yes |

### Animation and sprites

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `state_frame` | 50,000 | `empty` | 0.496 | 33.778 | 5.568 | 68.1x | 11.2x | 6.1x | yes |
| `weapon_frame` | 50,000 | `empty` | 0.188 | 21.282 | 3.752 | 113.3x | 20.0x | 5.7x | yes |
| `view_rotation` | 100,000 | `empty` | 0.218 | 2.799 | 0.606 | 12.8x | 2.8x | 4.6x | yes |
| `sprite_view` | 50,000 | `empty` | 0.169 | 5.595 | 1.751 | 33.0x | 10.3x | 3.2x | yes |
| `find_sprite_view` | 200 | `empty` | 45.420 | 3,773.6 | 1,220.9 | 83.1x | 26.9x | 3.1x | yes |
| `weapon_time` | 50,000 | `empty` | 0.264 | 17.495 | 3.024 | 66.3x | 11.5x | 5.8x | yes |
| `sprite_material` [2] | 20,000 | `empty` | 0.134 | 4.591 | 1.714 | 34.1x | 12.7x | 2.7x | yes |

### Scans over the map's lines and things

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `targets` | 5,000 | `empty` | 4.326 | 692.3 | 140.7 | 160.0x | 32.5x | 4.9x | yes |
| `cross_lines` [3] | 300 | `empty` | 45.031 | 2,940.4 | 718.5 | 65.3x | 16.0x | 4.1x | yes |
| `use` [4] | 300 | `empty` | 102.5 | 3,953.4 | 1,226.1 | 38.6x | 12.0x | 3.2x | yes |
| `squeeze` [5] | 300 | `empty` | 59.377 | 2,304.9 | 273.7 | 38.8x | 4.6x | 8.4x | yes |
| `refresh_all` [6] | 30 |  | 973.6 | 31,632 | 5,709.7 | 32.5x | 5.9x | 5.5x | yes |
| `specials_tick` [7] | 2,000 | `empty` | 7.636 | 711.9 | 106.0 | 93.2x | 13.9x | 6.7x | yes |

### Monster AI and pathfinding

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `portal_open` | 50,000 | `empty` | 0.560 | 9.539 | 2.450 | 17.0x | 4.4x | 3.9x | yes |
| `search_portals` | 200 | `empty` | 44.773 | 1,428.4 | 296.9 | 31.9x | 6.6x | 4.8x | yes |
| `route` | 20,000 | `empty` | 0.704 | 10.558 | 3.433 | 15.0x | 4.9x | 3.1x | yes |
| `noise_alert` | 100 | `empty` | 208.0 | 3,944.5 | 1,200.3 | 19.0x | 5.8x | 3.3x | yes |
| `sees` [8] | 5,000 | `empty` | 4.499 | 7.809 | 3.703 | 1.7x | 0.8x | 2.1x | yes |
| `closest_player` [9] | 20,000 | `empty` | 2.092 | 19.120 | 3.432 | 9.1x | 1.6x | 5.6x | yes |
| `in_reach` [10] | 20,000 | `empty` | 1.045 | 10.728 | 2.683 | 10.3x | 2.6x | 4.0x | yes |
| `look` [11] | 5,000 | `empty` | 5.760 | 17.750 | 6.033 | 3.1x | 1.0x | 2.9x | yes |
| `think` [12] | 1,000 | `empty` | 9.951 | 54.040 | 13.057 | 5.4x | 1.3x | 4.1x | yes |
| `tick_asleep` [13] | 2,000 | `empty` | 8.698 | 82.194 | 16.103 | 9.4x | 1.9x | 5.1x | yes |
| `tick_awake` [14] | 2,000 | `empty` | 16.615 | 145.5 | 30.876 | 8.8x | 1.9x | 4.7x | yes |

### Calls into the engine

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `show_sprite` [15] | 5,000 | `empty` | 2.311 | 10.503 | 3.675 | 4.5x | 1.6x | 2.9x | yes |
| `ray` [16] | 5,000 | `empty` | 3.812 | 8.932 | 3.927 | 2.3x | 1.0x | 2.3x | yes |
| `refresh_door` [17] | 100 |  | 3,696.1 | 4,054.3 | 2,928.4 | 1.1x | 0.8x | 1.4x | yes |
| `tick_materials` [18] | 2,000 | `empty` | 9.161 | 65.418 | 17.457 | 7.1x | 1.9x | 3.7x | yes |
| `aim_direction` [19] | 300 | `empty` | 89.701 | 516.0 | 106.8 | 5.8x | 1.2x | 4.8x | yes |
| `blast` [20] | 300 | `empty` | 111.3 | 1,477.2 | 301.5 | 13.3x | 2.7x | 4.9x | yes |

### Player state

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `pickup` [21] | 5,000 | `base_player` | 13.467 | 28.320 | 8.303 | 2.1x | 0.6x | 3.4x | yes |
| `hurt` [22] | 5,000 | `base_player` | 9.812 | 17.121 | 4.205 | 1.7x | 0.4x | 4.1x | yes |

### Level setup

| Function | Calls | Base | Python (us) | Blueprint editor (us) | Blueprint cooked (us) | Editor / Python | Cooked / Python | Editor / cooked | Same result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `plan_movers` | 3 |  | 16,737 | 737,659 | 221,542 | 44.1x | 13.2x | 3.3x | yes |
| `build_portals` | 10 |  | 407.8 | 7,925.1 | 3,203.9 | 19.4x | 7.9x | 2.5x | yes |
| `build` [23] | 2 |  | 1,986,424 | 3,194,569 | 1,854,461 | 1.6x | 0.9x | 1.7x | yes |
| `restart` [24] | 3 |  | 22,546 | 128,344 | 28,680 | 5.7x | 1.3x | 4.5x | yes |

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

## Whole frames

Freedoom E1M1, skill 3, generator seed 1; every monster awake and hunting, the marine standing at its start in god mode. 600 frames of 16.667 ms of game time each (the engine steps by the same fixed time), after 60 frames in which the engine runs while the game's title menu holds it (the things settle on their floors). Runs: 5 Python, 5 editor, 5 cooked; each from a fresh load of the level.

What is timed, the same way on every side: the engine is paused, so that no actor of the game ticks by itself, and the benchmark calls in each frame the game mode's `tick`, then the `tick` of every monster, then that of every other object of the level whose tick is enabled (items, barrels, effects, missiles; one with a tick interval only when it is due), then the marine's. Only the character movement of the monsters and the marine keeps ticking on its own (`SetTickableWhenPaused`), as engine work outside the timing. Not included: the engine's frame (movement, physics, rendering), the player controller (it ticks while paused, and returns at once: input is off), the HUD and the player state. The other actors' time is the sum of their tick calls; the monsters', the game mode's and the marine's are timed around their loops.

Milliseconds per frame, the median of the runs' means (lowest to highest run in brackets):

| Part | Python (ms) | Blueprint editor (ms) | Blueprint cooked (ms) | Editor / Python | Cooked / Python | Editor / cooked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| game mode tick | 0.122 (0.119 to 0.124) | 1.130 (1.118 to 1.135) | 0.189 (0.186 to 0.190) | 9.3x | 1.5x | 6.0x |
| monster ticks | 0.540 (0.537 to 0.541) | 4.499 (4.449 to 4.534) | 0.904 (0.890 to 0.909) | 8.3x | 1.7x | 5.0x |
| other actors' ticks | 0.118 (0.116 to 0.120) | 1.753 (1.719 to 1.759) | 0.330 (0.328 to 0.334) | 14.9x | 2.8x | 5.3x |
| marine tick | 0.004 (0.003 to 0.004) | 0.024 (0.023 to 0.024) | 0.004 (0.004 to 0.004) | 6.6x | 1.1x | 6.2x |
| **total** | 0.784 (0.778 to 0.786) | 7.385 (7.309 to 7.448) | 1.430 (1.407 to 1.434) | 9.4x | 1.8x | 5.2x |

The Python game mode's tick does work the port does not have yet: it mirrors the level into the replicated game state (`publish`), encodes the player state for replication (`sync`) and updates the invulnerability tint (`update_view`). Those took 0.038 (0.037 to 0.040) ms per frame of the Python figure above; the Python game mode's tick without them is 0.084 (0.081 to 0.086) ms per frame.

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

