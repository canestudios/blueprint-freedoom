# Earlier results

Before the Shipping builds, the Python side was the editor's executable running the game's source
(`bench/run_python.py`) and the packaged Blueprints a Development build (`bench/run_cooked.py`), stepping by
1/60 s. They are kept as they were measured; the current results are in the [README](../README.md#results-at-a-glance).

Results of 2026-11-20, [full report](../bench/results/2026-11-20-game-cooked.md), all on one machine with the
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
used, and loading a save lost the powerups' remaining time. [Measured again with them](../bench/results/2026-11-20-game-cooked-after-fixes.md), all
53 checksums still agree and the frame takes 0.752 ms in Python, 7.300 ms in the editor and 1.412 ms cooked
(the monsters' ticks 0.511, 4.392 and 0.884 ms).

**With the network game and the lit mode** (2026-11-21, [full report](../bench/results/2026-11-21-game-cooked.md)):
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
