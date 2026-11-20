# Blueprint against Python: 2026-11-20

## Conditions

- Engine 5.9.0-60351404+++UE5+Release-5.9 (Python side), 5.9.0-60351404+++UE5+Release-5.9 (Blueprint side), the launcher build, both run by `UnrealEditor-Cmd.exe` on one machine (Intel64 Family 6 Model 183 Stepping 1, GenuineIntel, Windows-11-10.0.26300-SP0).
- Python: 3.11.8, interpreted, the unmodified Python game (unrealpy-freedoom) in `-game -nullrhi`, the engine stepping by a fixed 1/60 s. Its random numbers come from the Blueprint game's generator (installed by the benchmark), seeded the same. Lit mode supported: False (when it is, the Python game also computes normals for every mesh section; the port never does).
- Blueprint: the Blueprints are **uncooked and run by the Blueprint virtual machine of the editor**, in a Play-In-Editor session of a headless editor (`-nullrhi`); not a packaged game, no nativization.
- Map: Freedoom E1M1; the second half of the functions run on that map loaded again at skill 3 with generator seed 1. Each time is the best of three runs of `count` calls, per call, net of the loop named as its base.
- Command lines: Python `-nullrhi -unattended -nosplash -nopause -UseFixedTimeStep -FPS=60 -UnrealPyRun=C:\workspace\canestudios\blueprint-freedoom\bench\python_bench.py:main -UnrealPyResult=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\python-run.json -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\bench\python.log -game`; Blueprint editor `-ModelContextProtocolStartServer -unattended -nosplash -nopause -nullrhi -UseFixedTimeStep -FPS=60 -abslog=C:\workspace\canestudios\blueprint-freedoom\Saved\Logs\McpEditor.log`.

## Function by function

### Loops

| Function | Calls | Base | Python (us) | Blueprint (us) | Blueprint / Python | Same result |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| `empty` | 200,000 |  | 0.030 | 2.373 | 79.0x | yes |
| `base_xy` | 200,000 |  | 0.053 | 2.950 | 56.1x | yes |
| `base_player` [1] | 20,000 |  | 0.249 | 3.901 | 15.7x | yes |

### Level queries and geometry

| Function | Calls | Base | Python (us) | Blueprint (us) | Blueprint / Python | Same result |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| `locate_sector` | 20,000 | `base_xy` | 1.662 | 29.196 | 17.6x | yes |
| `sector_at` | 50,000 | `base_xy` | 0.169 | 3.305 | 19.6x | yes |
| `floor` | 50,000 | `base_xy` | 0.333 | 5.626 | 16.9x | yes |
| `sector_floor` | 100,000 | `empty` | 0.101 | 2.293 | 22.6x | yes |
| `ceiling` | 100,000 | `empty` | 0.143 | 3.700 | 25.8x | yes |
| `neighbours` | 200 | `empty` | 86.478 | 3,514.9 | 40.6x | yes |
| `segments_cross` | 50,000 | `empty` | 0.540 | 13.680 | 25.3x | yes |

### Animation and sprites

| Function | Calls | Base | Python (us) | Blueprint (us) | Blueprint / Python | Same result |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| `state_frame` | 50,000 | `empty` | 0.527 | 34.874 | 66.2x | yes |
| `weapon_frame` | 50,000 | `empty` | 0.205 | 23.354 | 114.0x | yes |
| `view_rotation` | 100,000 | `empty` | 0.220 | 3.674 | 16.7x | yes |
| `sprite_view` | 50,000 | `empty` | 0.175 | 6.759 | 38.7x | yes |
| `find_sprite_view` | 200 | `empty` | 46.092 | 3,887.3 | 84.3x | yes |
| `weapon_time` | 50,000 | `empty` | 0.288 | 19.394 | 67.3x | yes |
| `sprite_material` [2] | 20,000 | `empty` | 0.126 | 5.093 | 40.5x | yes |

### Scans over the map's lines and things

| Function | Calls | Base | Python (us) | Blueprint (us) | Blueprint / Python | Same result |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| `targets` | 5,000 | `empty` | 4.599 | 692.4 | 150.6x | yes |
| `cross_lines` [3] | 300 | `empty` | 46.569 | 2,945.1 | 63.2x | yes |
| `use` [4] | 300 | `empty` | 102.0 | 3,972.5 | 38.9x | yes |
| `squeeze` [5] | 300 | `empty` | 60.148 | 2,293.7 | 38.1x | yes |
| `refresh_all` [6] | 30 |  | 1,021.1 | 30,912 | 30.3x | yes |
| `specials_tick` [7] | 2,000 | `empty` | 7.965 | 711.5 | 89.3x | yes |

### Monster AI and pathfinding

| Function | Calls | Base | Python (us) | Blueprint (us) | Blueprint / Python | Same result |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| `portal_open` | 50,000 | `empty` | 0.566 | 9.566 | 16.9x | yes |
| `search_portals` | 200 | `empty` | 46.671 | 1,397.0 | 29.9x | yes |
| `route` | 20,000 | `empty` | 0.712 | 10.596 | 14.9x | yes |
| `noise_alert` | 100 | `empty` | 214.4 | 3,882.9 | 18.1x | yes |
| `sees` [8] | 5,000 | `empty` | 4.594 | 8.482 | 1.8x | yes |
| `closest_player` [9] | 20,000 | `empty` | 2.074 | 19.803 | 9.5x | yes |
| `in_reach` [10] | 20,000 | `empty` | 1.090 | 11.935 | 10.9x | yes |
| `look` [11] | 5,000 | `empty` | 6.015 | 18.767 | 3.1x | yes |
| `think` [12] | 1,000 | `empty` | 9.994 | 56.269 | 5.6x | yes |
| `tick_asleep` [13] | 2,000 | `empty` | 9.387 | 82.979 | 8.8x | yes |
| `tick_awake` [14] | 2,000 | `empty` | 16.941 | 150.3 | 8.9x | yes |

### Calls into the engine

| Function | Calls | Base | Python (us) | Blueprint (us) | Blueprint / Python | Same result |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| `show_sprite` [15] | 5,000 | `empty` | 2.206 | 11.145 | 5.1x | yes |
| `ray` [16] | 5,000 | `empty` | 3.796 | 8.821 | 2.3x | yes |
| `refresh_door` [17] | 100 |  | 3,861.0 | 4,035.7 | 1.0x | yes |
| `tick_materials` [18] | 2,000 | `empty` | 8.515 | 61.928 | 7.3x | yes |
| `aim_direction` [19] | 300 | `empty` | 89.176 | 504.7 | 5.7x | yes |
| `blast` [20] | 300 | `empty` | 116.4 | 1,499.6 | 12.9x | yes |

### Player state

| Function | Calls | Base | Python (us) | Blueprint (us) | Blueprint / Python | Same result |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| `pickup` [21] | 5,000 | `base_player` | 13.456 | 29.218 | 2.2x | yes |
| `hurt` [22] | 5,000 | `base_player` | 9.684 | 18.561 | 1.9x | yes |

### Level setup

| Function | Calls | Base | Python (us) | Blueprint (us) | Blueprint / Python | Same result |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| `plan_movers` | 3 |  | 18,203 | 738,511 | 40.6x | yes |
| `build_portals` | 10 |  | 386.3 | 8,009.4 | 20.7x | yes |
| `build` [23] | 2 |  | 2,036,712 | 3,172,743 | 1.6x | yes |
| `restart` [24] | 3 |  | 21,321 | 91,457 | 4.3x | yes |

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

Freedoom E1M1, skill 3, generator seed 1; every monster awake and hunting, the marine standing at its start in god mode. 600 frames of 16.667 ms of game time each (the engine steps by the same fixed time), after 60 frames in which the engine runs while the game's title menu holds it (the things settle on their floors). 5 runs on the Python side, 5 on the Blueprint side, each from a fresh load of the level.

What is timed, the same way on both sides: the engine is paused, so that no actor of the game ticks by itself, and the benchmark calls in each frame the game mode's `tick`, then the `tick` of every monster, then that of every other object of the level whose tick is enabled (items, barrels, effects, missiles; one with a tick interval only when it is due), then the marine's. Only the character movement of the monsters and the marine keeps ticking on its own (`SetTickableWhenPaused`), as engine work outside the timing. Not included: the engine's frame (movement, physics, rendering), the player controller (it ticks while paused, and returns at once: input is off), the HUD and the player state. The other actors' time is the sum of their tick calls; the monsters', the game mode's and the marine's are timed around their loops.

Milliseconds per frame, the median of the runs' means (lowest to highest run in brackets):

| Part | Python (ms) | Blueprint (ms) | Blueprint / Python |
| --- | ---: | ---: | ---: |
| game mode tick | 0.126 (0.123 to 0.127) | 1.109 (1.103 to 1.126) | 8.8x |
| monster ticks | 0.598 (0.590 to 0.602) | 4.548 (4.511 to 4.597) | 7.6x |
| other actors' ticks | 0.123 (0.120 to 0.124) | 1.777 (1.758 to 1.794) | 14.5x |
| marine tick | 0.004 (0.004 to 0.004) | 0.024 (0.024 to 0.025) | 6.1x |
| **total** | 0.851 (0.839 to 0.858) | 7.467 (7.397 to 7.524) | 8.8x |

The Python game mode's tick does work the port does not have yet: it mirrors the level into the replicated game state (`publish`), encodes the player state for replication (`sync`) and updates the invulnerability tint (`update_view`). Those took 0.038 (0.037 to 0.041) ms per frame of the Python figure above; the Python game mode's tick without them is 0.087 (0.085 to 0.090) ms per frame.

Other actors ticked per frame on average: Python 23.333 (23.333 to 23.333), Blueprint 23.333 (23.333 to 23.333).

How the scene ended (the last run of each side):

| | kills | monsters awake | dead | monster health | objects | generator state | monster positions | game clock |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Python | 0 | 29 | 0 | 1730 | 209 | 29160 | 42316 | 10 |
| Blueprint | 0 | 29 | 0 | 1730 | 209 | 29160 | 42316 | 10 |

Both sides ended the scene in the same state, in every run.

Monster positions at the end: the same monster is at most 0.081 map units apart between any run of one side and any run of the other.
After every frame (traced): runs of the same side differ by up to 1.148 map units (the engine keeps some state from one run to the next); 3 of the 5 Python runs have a Blueprint run that matches them at every frame to within 0.002 map units, and every Python run is within 1.148 map units of some Blueprint run.

Engine frames between two timed frames: [1] (1 is one frame each); the editor's world delta: [0.01666666753590107].

