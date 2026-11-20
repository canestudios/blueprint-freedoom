"""End-to-end smoke test of the Blueprint game, in a Play-In-Editor session of the running editor.

    python tests/smoke.py [step ...]     (`maps` loads every map of the data set: only when named)

Starts E1M1 through the project's game mode and checks what the Python game's own end-to-end test (`demo()`
in unrealpy-freedoom, Python/doom/game.py) checks, as far as the port goes: the level is built and the marine
stands on its floor, the monsters run, pickups, doors, kills, monster attacks, barrels and their blast, the
exit switch, walk-over lines and lifts, weapon aim, infighting, waking up, crushers (their maps must be baked)
and `restart()`; and it fires every weapon once. Each step is a script of editor Python that calls the Blueprint
functions with `call_method`; the log is searched for script errors after each one. Exits 1 and prints what
failed when anything does.

Adapted: `demo()` expects Doom's E1M1 (88 sectors, 486 lines, a 20-health zombie first, Doom's weapon sprite
centres); with Freedoom the counts and centres are Freedoom's and the first monster is hurt by its health.
`decides_to_fire` takes no forced `roll` here, so the roll-dependent cases are replaced by ones whose outcome
does not depend on the roll. The monsters are woken by hand to hunt for a while: few of E1M1's hear the start.

Left out, because the Blueprint game does not have it yet: the status bar texture, the lit mode and its
sliders (`lighting.supported()` is always false here: only that refusal is checked), and the cheat console
(`console.execute`).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
from ue_mcp import Client, McpError  # noqa: E402

LOG = REPO / "Saved" / "Logs" / "McpEditor.log"
# What a Blueprint prints when it goes wrong at run time.
SCRIPT_ERRORS = re.compile(r"LogScript: (Warning|Error)|LogBlueprint: Error|Accessed None|Runaway loop|Infinite loop")

PRELUDE = '''
import json, math
les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
ues = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
checks = []
data = {}


def check(name, ok, detail=""):
    checks.append([name, bool(ok), str(detail)])
    return bool(ok)


def load(name):
    return unreal.load_object(None, "/Game/DoomBP/" + name + "." + name + "_C")


def lib(name):
    return unreal.get_default_object(load(name))


def get(obj, key):
    return obj.get_editor_property(key)


def put(obj, key, value):
    obj.set_editor_property(key, value)


def call(obj, name, *args):
    return obj.call_method(name, args=tuple(args)) if args else obj.call_method(name)


def libcall(module, name, *args):
    return lib(module).call_method(name, args=(*args, world))


def table(name):
    """A module table of the game (the game instance keeps them, as `<module>_<NAME>`)."""
    return get(gi, name)


def now():
    return unreal.GameplayStatics.get_time_seconds(world)


async def frames(n):
    """Wait n frames of the Python test's fixed 60 Hz step: n / 60 seconds of game time."""
    target = now() + n / 60
    for _ in range(200000):
        if now() >= target:
            return
        await asyncio.sleep(0.005)


def vec(x, y, z=0.0):
    return unreal.Vector(x * 2.0, -y * 2.0, z * 2.0)


def xy(actor):
    p = actor.get_actor_location()
    return p.x / 2.0, -p.y / 2.0


def spawn(name, x, y, z):
    actor = call(gi, "spawn_actor", load(name), vec(x, y, z), unreal.Rotator(0.0, 0.0, 0.0))
    assert actor is not None, "could not spawn " + name
    return actor


def add_objects(*actors):
    objects = list(get(mode, "objects"))
    objects.extend(actors)
    put(mode, "objects", objects)


def alive(actor):
    return unreal.SystemLibrary.is_valid(actor)


def freeze(demon):
    demon.get_editor_property("character_movement").set_movement_mode(unreal.MovementMode.MOVE_NONE)


world = ues.get_game_world()
mode = None
gi = None
marine = None
ps = None
controller = None
if world is not None:
    mode = unreal.GameplayStatics.get_actor_of_class(world, load("DoomHangarMode"))
    gi = unreal.GameplayStatics.get_game_instance(world)
    marine = unreal.GameplayStatics.get_player_pawn(world, 0)
    controller = unreal.GameplayStatics.get_player_controller(world, 0)
    if mode is not None:
        ps = call(mode, "primary")
'''

EPILOGUE = '''
json.dumps({"checks": checks, "data": data})
'''

STEPS: dict[str, str] = {}

STEPS["start"] = '''
if les.is_in_play_in_editor():
    les.editor_request_end_play()
    for _ in range(200):
        await asyncio.sleep(0.05)
        if not les.is_in_play_in_editor():
            break
les.editor_request_begin_play()
for _ in range(600):
    await asyncio.sleep(0.05)
    if les.is_in_play_in_editor() and ues.get_game_world() is not None:
        break
world = ues.get_game_world()
check("a Play-In-Editor world", world is not None)
gm = unreal.GameplayStatics.get_game_mode(world)
check("the game mode is DoomGame", gm is not None and "DoomGame" in gm.get_class().get_name(),
      gm.get_class().get_path_name() if gm else None)
for _ in range(1200):
    mode = unreal.GameplayStatics.get_actor_of_class(world, load("DoomHangarMode"))
    if mode is not None and get(mode, "loaded_map") and get(mode, "positioned"):
        break
    await asyncio.sleep(0.05)
gi = unreal.GameplayStatics.get_game_instance(world)
check("DoomHangarMode exists", mode is not None)
check("loaded_map", mode is not None and get(mode, "loaded_map"))
check("ready (the level is built)", mode is not None and get(mode, "ready"))
check("positioned", mode is not None and get(mode, "positioned"))
'''

STEPS["level"] = '''
await frames(40)
for _ in range(80):  # the marine is placed 29 units up and drops onto the floor
    if marine.get_velocity().z == 0.0:
        break
    await frames(1)
level = get(mode, "data")
sectors, lines = len(get(level, "sectors")), len(get(level, "lines"))
content = table("dataset_CONTENT")
expected = (88, 486) if content == "/Game/DoomLocal" else (182, 1175)  # Doom's E1M1, else Freedoom's
check(f"E1M1 of {content} has {expected[0]} sectors and {expected[1]} lines", (sectors, lines) == expected,
      (sectors, lines))
geometry = get(mode, "geometry")
check("level geometry built", len(geometry) > 3 and all(g is not None for g in geometry), len(geometry))
sections = sum(get(g, "mesh").get_num_sections() for g in geometry if g is not None)
check("geometry has mesh sections", sections > 100, sections)
check("the marine is a DoomMarine", marine is not None and marine.get_class().get_name() == "DoomMarine_C",
      marine)
x, y = xy(marine)
standing = marine.get_actor_location().z / 2.0 - call(mode, "floor", x, y)
check("starting floor collision (z / 2 - floor is about 28)", abs(standing - 28) < 3, standing)
things = get(level, "things")
start = next(t for t in things if get(t, "kind") == 1)
check("the marine stands at player start 1", math.hypot(x - get(start, "x"), y - get(start, "y")) < 1,
      (x, y, get(start, "x"), get(start, "y")))
total = get(mode, "total")
enemies = get(mode, "enemies")
check("the monsters of E1M1 are spawned", total > 0 and len(enemies) == total, (total, len(enemies)))
check("every monster is valid", all(e is not None for e in enemies))
objects = get(mode, "objects")
barrels = [o for o in objects if o is not None and o.get_class().get_name() == "DoomBarrel_C"]
items = [o for o in objects if o is not None and o.get_class().get_name() == "DoomSprite_C"]
check("barrels and items are spawned", barrels and items, (len(barrels), len(items)))
music = get(mode, "music")
check("the music track was found", get(music, "error") == 0 and get(music, "current"), get(music, "current"))
check("the music plays", call(music, "ready"), get(music, "current"))
check("sounds load", unreal.load_object(None, content + "/sounds/DSITEMUP.DSITEMUP") is not None)
check("the title screen is shown", get(mode, "menu") == "main" and not get(mode, "started"))
check("the lit mode is refused (not ported)", not libcall("lighting", "supported")
      and not libcall("lighting", "active"))
data["total"] = total
'''

STEPS["play"] = '''
put(controller, "automated", True)
libcall("campaign", "leave_menu", mode)
put(mode, "started", True)
check("the menu is left", get(mode, "menu") == "" and not call(mode, "paused"))
enemies = get(mode, "enemies")
clocks = [get(e, "clock") for e in enemies]
before_elapsed = get(mode, "elapsed")
before = marine.get_actor_location()
for _ in range(20):
    marine.add_movement_input(unreal.Vector(0.0, -1.0, 0.0), 1.0, False)
    await frames(1)
after = marine.get_actor_location()
check("native movement", after.y < before.y - 10, (before.y, after.y))
# The marine is in god mode while the monsters hunt it: the steps after this one need it alive.
put(ps, "god_mode", True)
bullets = get(ps, "bullets")
call(mode, "fire", ps)
await frames(30)
check("the pistol fires", get(ps, "bullets") == bullets - 1, (bullets, get(ps, "bullets")))
heard = get(mode, "sound_targets")
x, y = xy(marine)
check("the shot is heard around the marine", call(mode, "sector_at", x, y) in heard and len(heard) > 1, len(heard))
await frames(60)
woken = sum(1 for e in enemies if get(e, "awake"))
# Every monster hunts from here on (most of E1M1's are out of earshot or deaf), so that thinking, routing and
# attacking all run for a while.
for e in enemies:
    put(e, "awake", True)
await frames(600)
elapsed = get(mode, "elapsed") - before_elapsed
check("several seconds of game time pass", elapsed > 10, elapsed)
ticked = [get(e, "clock") > c for e, c in zip(enemies, clocks)]
check("every monster ticks", all(ticked), sum(ticked))
moved = [e for e in enemies if math.hypot(xy(e)[0] - get(e, "spawn_x"), xy(e)[1] - get(e, "spawn_y")) > 16]
check("the monsters hunt", moved, len(moved))
# Few of them can reach the start: show the marine to one, which must then attack it.
watcher = None
for e in enemies:
    if get(e, "dead") or watcher is not None:
        continue
    ex, ey = xy(e)
    for degrees in range(0, 360, 45):
        sx, sy = ex + 150 * math.cos(math.radians(degrees)), ey + 150 * math.sin(math.radians(degrees))
        if call(mode, "sector_at", sx, sy) != call(mode, "sector_at", ex, ey):
            continue
        marine.set_actor_location(vec(sx, sy, call(mode, "floor", sx, sy) + 29), False, True)
        if call(e, "sees", marine):
            watcher = e
            break
if check("a monster in sight of the marine", watcher is not None):
    attacks = 0
    for _ in range(240):
        await frames(1)
        if get(watcher, "fired") or get(watcher, "charge_time") > 0:
            attacks += 1
            break
    check("a monster that sees the marine attacks it", attacks, get(watcher, "prefix"))
    data["attacker"] = get(watcher, "prefix")
fired = [e for e in enemies if get(e, "fired")]
data["woken_by_the_shot"] = woken
data["moved"] = len(moved)
data["attacked"] = len(fired)
data["health"] = get(ps, "health")
put(ps, "god_mode", False)
put(mode, "testing", True)
'''

STEPS["pickups"] = '''
put(ps, "health", 50)
check("a medikit heals 25", call(mode, "pickup", 2012, False, marine) and get(ps, "health") == 75,
      get(ps, "health"))
check("a shotgun gives the shotgun and 8 shells",
      call(mode, "pickup", 2001, False, marine) and get(ps, "weapon") == "shotgun" and get(ps, "shells") == 8,
      (get(ps, "weapon"), get(ps, "shells")))
'''

STEPS["door"] = '''
doors = get(mode, "doors")
door_index = list(doors.keys())[0]
call(mode, "open_door", door_index)
await frames(100)
height = get(doors[door_index], "height")
check("a door opens", height > 40, height)
# The sector graph routes through a door only while it is open.
held = {index: get(door, "height") for index, door in doors.items()}
portals = get(mode, "portals")
routed = False
for index, door in doors.items():
    entry = portals.get(index)
    ends = []
    if entry is not None:
        for p in get(entry, "items"):
            if get(p, "other") not in doors:
                ends.append((get(p, "other"), get(p, "x"), get(p, "y")))
    for first in ends:
        for second in ends:
            if first[0] >= second[0]:
                continue
            a, b = unreal.Vector2D(first[1], first[2]), unreal.Vector2D(second[1], second[2])
            put(door, "height", get(door, "closed"))
            blocked, _ = call(mode, "search_portals", first[0], second[0], a, b)
            put(door, "height", get(door, "target"))
            opened, points = call(mode, "search_portals", first[0], second[0], a, b)
            if not blocked and opened:
                routed = True
                break
        if routed:
            break
    if routed:
        break
for index, height in held.items():
    put(doors[index], "height", height)
check("the sector route passes a door only when it is open", routed)
'''

STEPS["kill"] = '''
# Doom's first E1M1 monster is a 20-health zombie, which `demo()` hurts by 100; here it is hurt by its health.
enemy = get(mode, "enemies")[0]
call(enemy, "hurt", max(100, get(enemy, "health")), None)
await frames(45)
check("a monster hurt to death counts a kill", get(enemy, "dead") and get(mode, "kills") == 1,
      (get(enemy, "dead"), get(mode, "kills")))
# A monster's attack plays its frames and strikes on the firing frame.
shooter = next(e for e in get(mode, "enemies") if not get(e, "dead"))
prefix = get(shooter, "prefix")
attack = get(table("animation_ATTACK_FRAMES")[prefix], "frames")
call(shooter, "act", attack)
shown = set()
for _ in range(70):
    call(shooter, "play_action", 1 / 60, mode, marine)
    shown.add(get(shooter, "frame")[:5])
wanted = {prefix + get(f, "letter") for f in attack}
check("monster attack frames", wanted <= shown, (sorted(wanted), sorted(shown)))
check("the attack strikes and ends", get(shooter, "fired") and not get(shooter, "anim"))
'''

STEPS["barrel"] = '''
barrel = next(o for o in get(mode, "objects") if o is not None and o.get_class().get_name() == "DoomBarrel_C")
call(barrel, "hurt", 25, None)
check("a shot barrel explodes", get(barrel, "exploded"))
await frames(3)
check("the explosion shows BEXP", get(barrel, "key").startswith("BEXP") and not get(barrel, "hidden"),
      (get(barrel, "key"), get(barrel, "hidden")))
await frames(60)
check("the barrel explosion ends", get(barrel, "hidden"))
'''

STEPS["exit"] = '''
level = get(mode, "data")
vertices = get(level, "vertices")
exit_line = next(l for l in get(level, "lines") if get(l, "special") == 11)
a, b = vertices[get(exit_line, "a")], vertices[get(exit_line, "b")]
dx, dy = b.x - a.x, b.y - a.y
length = math.hypot(dx, dy)
x, y = (a.x + b.x) / 2 + dy / length * 30, (a.y + b.y) / 2 - dx / length * 30
marine.set_actor_location(vec(x, y, call(mode, "floor", x, y) + 29), False, True)
controller.set_control_rotation(unreal.Rotator(0.0, 0.0, -math.degrees(math.atan2(dx, -dy))))
call(mode, "use", ps)
check("the exit switch ends the level", get(mode, "won"))
put(mode, "won", False)
'''

STEPS["walk"] = '''
level = get(mode, "data")
vertices = get(level, "vertices")
sectors = get(level, "sectors")
floors = {}
for line in get(level, "lines"):
    special = get(line, "special")
    if special not in (88, 36, 38, 109):
        continue
    a, b = vertices[get(line, "a")], vertices[get(line, "b")]
    mid = ((a.x + b.x) / 2, (a.y + b.y) / 2)
    normal = (b.y - a.y, -(b.x - a.x))
    size = math.hypot(*normal)
    call(mode, "cross_lines",
         unreal.Vector2D(mid[0] - normal[0] / size * 8, mid[1] - normal[1] / size * 8),
         unreal.Vector2D(mid[0] + normal[0] / size * 8, mid[1] + normal[1] / size * 8), None)
    tag = get(line, "tag")
    for si, sector in enumerate(sectors):
        if tag and get(sector, "tag") == tag:
            floors[(special, si)] = get(sector, "floor")
movers = get(mode, "movers")
lifts = [si for (special, si) in floors if special == 88]
check("E1M1 has a walk-over lift", lifts, sorted(floors))
lift = movers[lifts[0]]
lowest = get(lift, "target")
for _ in range(240):
    await frames(1)
    if get(lift, "offset") == lowest:
        break
check("a walked-over line lowers the lift", get(lift, "offset") == lowest, (get(lift, "offset"), lowest))
for (special, si), floor in floors.items():
    if special in (36, 38):
        mover = movers[si]
        for _ in range(300):
            if get(mover, "offset") == get(mover, "target"):
                break
            await frames(1)
        level_now = call(mode, "sector_floor", si)
        check(f"floor {special} lowers (sector {si})", level_now == floor + get(mover, "target"),
              (level_now, floor, get(mover, "target")))
    if special == 109:
        check(f"a walk-over door opens (sector {si})", get(get(mode, "doors")[si], "opened"))
for _ in range(420):
    await frames(1)
    if get(lift, "offset") == 0.0:
        break
check("the lift returns", get(lift, "offset") == 0.0, get(lift, "offset"))
'''

STEPS["aim"] = '''
controller.set_control_rotation(unreal.Rotator(20.0, 30.0, 0.0))
camera = get(marine, "camera")
sprites = get(get(mode, "data"), "sprites")
centres = {}
for weapon in ("pistol", "shotgun"):
    info = sprites[get(table("rules_WEAPONS")[weapon], "idle")]
    centres[weapon] = -get(info, "left") + get(info, "width") / 2
if table("dataset_CONTENT") == "/Game/DoomLocal":  # the centres `demo()` expects of Doom's sprites
    check("Doom's weapon sprite centres", centres == {"pistol": 154.5, "shotgun": 160.5}, centres)
for weapon, expected_x in centres.items():
    put(ps, "weapon", weapon)
    await frames(2)
    direction = call(mode, "aim_direction", marine, weapon)
    forward = camera.get_forward_vector()
    right = camera.get_right_vector()
    actual = direction.dot(right) / direction.dot(forward)
    expected = (expected_x / 160 - 1) * math.tan(math.radians(camera.field_of_view / 2))
    check(weapon + " weapon aim offset", abs(actual - expected) < 0.001, (actual, expected))
'''

STEPS["weapons"] = '''
# Not in `demo()`: every weapon fires once, from the start, at whatever is in front.
call(mode, "position")
await frames(2)
marine = unreal.GameplayStatics.get_player_pawn(world, 0)
for kind in (2002, 2003, 2004, 2005, 2006):
    call(mode, "pickup", kind, False, marine)
check("weapon pickups give the weapons", call(ps, "ammo", "cells") > 0 and get(ps, "weapon") == "bfg",
      get(ps, "weapon"))
projectile_class = load("DoomProjectile")
for weapon in ("fist", "chainsaw", "pistol", "shotgun", "chaingun", "rocket", "plasma", "bfg"):
    for ammo in ("bullets", "shells", "rockets", "cells"):
        call(ps, "set_ammo", ammo, 100)
    put(ps, "weapon", weapon)
    put(ps, "cooldown", 0.0)
    put(ps, "weapon_action", "")
    controller.set_control_rotation(unreal.Rotator(0.0, 0.0, get(controller, "yaw")))
    before = set(unreal.GameplayStatics.get_all_actors_of_class(world, projectile_class))
    call(mode, "fire", ps)
    spent = None
    shot = False
    for _ in range(90):
        await frames(1)
        info = table("rules_WEAPONS")[weapon]
        if get(info, "ammo"):
            spent = call(ps, "ammo", get(info, "ammo")) < 100
        if get(info, "projectile"):
            shot = shot or any(a not in before
                               for a in unreal.GameplayStatics.get_all_actors_of_class(world, projectile_class))
    check(weapon + " fires", get(ps, "fired_weapon") == weapon and spent is not False, (get(ps, "fired_weapon"), spent))
    if get(table("rules_WEAPONS")[weapon], "projectile"):
        check(weapon + " launches a projectile", shot)
await frames(120)
'''

STEPS["blast"] = '''
# Isolate a barrel chain and verify radius damage plus map-only sight blocking.
far_away = vec(10000, 10000, 1000)
for obj in get(mode, "objects"):
    if obj is None:
        continue
    name = obj.get_class().get_name()
    if name == "DoomDemon_C":
        obj.set_actor_location(far_away, False, True)
        freeze(obj)
        get(obj, "capsule_component").set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    elif name == "DoomBarrel_C":
        obj.set_actor_location(far_away, False, True)
        get(obj, "body").set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
source = spawn("DoomBarrel", 1056, -3616, 21)
chain = spawn("DoomBarrel", 1096, -3616, 21)
near = spawn("DoomDemon", 1136, -3616, 28)
far = spawn("DoomDemon", 856, -3616, 28)
add_objects(source, chain, near, far)
put(near, "health", 500)
put(far, "health", 500)
freeze(near)
freeze(far)
marine.set_actor_location(vec(1156, -3616, 28), False, True)
put(ps, "health", 500)
put(ps, "armor", 0)
call(source, "hurt", 25, None)
check("barrel chain reaction", get(source, "exploded") and get(chain, "exploded"))
check("barrel radius damage", get(near, "health") < 500 and get(far, "health") == 500,
      (get(near, "health"), get(far, "health")))
check("a barrel damages the player", get(ps, "health") < 500, get(ps, "health"))

chain.set_actor_location(far_away, False, True)
get(chain, "body").set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
near.set_actor_location(far_away, False, True)
get(near, "capsule_component").set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
protected = spawn("DoomDemon", 976, -3616, 28)
wall = spawn("DoomGeometry", 1016, -3616, 0)
put(protected, "health", 500)
freeze(protected)
add_objects(protected, wall)
mesh = get(wall, "mesh")
mesh.set_collision_profile_name("BlockAll")
s = 2.0
material = call(mode, "material", "STARTAN3", False, call(mode, "sector_at", 1016, -3616), False, False)
libcall("common", "section", mesh, 0,
        [unreal.Vector(0, -160 * s, 0), unreal.Vector(0, 160 * s, 0), unreal.Vector(0, 160 * s, 128 * s),
         unreal.Vector(0, -160 * s, 128 * s)],
        [0, 1, 2, 0, 2, 3],
        [unreal.Vector2D(0, 0), unreal.Vector2D(1, 0), unreal.Vector2D(1, 1), unreal.Vector2D(0, 1)],
        1.0, material, True)
await frames(1)
wall_source = spawn("DoomBarrel", 1056, -3616, 21)
add_objects(wall_source)
call(wall_source, "hurt", 25, None)
check("a map wall blocks barrel radius damage", get(wall_source, "exploded") and get(protected, "health") == 500,
      get(protected, "health"))
'''

STEPS["infighting"] = '''
def isolated(prefix, kind, x, y):
    demon = spawn("DoomDemon", x, y, 1000)
    put(demon, "prefix", prefix)
    put(demon, "type_id", kind)
    put(demon, "health", 500)
    freeze(demon)
    add_objects(demon)
    return demon


imp = isolated("TROO", 3001, 10000, 10000)
zombie = isolated("POSS", 3004, 10000, 10300)
check("monsters target the player by default", call(imp, "current_target") == marine)
call(imp, "hurt", 10, zombie)
check("infighting retarget", call(imp, "current_target") == zombie and get(imp, "grudge") > 0)
call(imp, "hurt", 10, marine)
check("a grudge keeps the target", call(imp, "current_target") == zombie)
put(imp, "grudge", 0.0)
call(imp, "hurt", 10, imp)
check("never targets itself", call(imp, "current_target") == zombie and get(imp, "grudge") == 0.0)
victim = isolated("TROO", 3001, 10000, 10600)
call(imp, "hurt", 10, victim)
check("retargets the next attacker", call(imp, "current_target") == victim)
call(victim, "hurt", 1000, None)
check("a dead target returns it to the player", call(imp, "current_target") == marine and get(imp, "grudge") == 0.0)
call(imp, "hurt", 10, marine)
check("player damage keeps the player as target", call(imp, "current_target") == marine)

imp_a = isolated("TROO", 3001, 10400, 10000)
imp_b = isolated("TROO", 3001, 10500, 10000)
bolt = spawn("DoomProjectile", 10400, 10000, 1000)
call(bolt, "configure", unreal.Vector(1.0, 0.0, 0.0), imp_a, "BAL1A0", 350.0, 3, 0.0, "monster")
add_objects(bolt)
for _ in range(60):
    await frames(1)
    if get(bolt, "stage") == "explosion":
        break
check("a same-species missile deals no damage", get(bolt, "stage") == "explosion" and get(imp_b, "health") == 500,
      (get(bolt, "stage"), get(imp_b, "health")))

cyber = isolated("CYBR", 16, 10700, 10300)
grunt = isolated("TROO", 3001, 10700, 10360)
gunner = isolated("POSS", 3004, 10900, 10300)
barrel = spawn("DoomBarrel", 10750, 10330, 1000)
add_objects(barrel)
call(barrel, "hurt", 25, gunner)
check("the Cyberdemon takes no splash damage", get(barrel, "exploded") and get(cyber, "health") == 500,
      get(cyber, "health"))
check("barrel splash credits its source", get(grunt, "health") < 500 and call(grunt, "current_target") == gunner,
      get(grunt, "health"))

# Waking up and the choice to fire. The Blueprint `decides_to_fire` draws its own roll: a target within the
# monster's eager range is always shot at, whatever the roll.
probe = isolated("POSS", 3004, 10000, 11000)
close_by = isolated("POSS", 3004, 10100, 11000)
put(probe, "reactiontime", 8)
check("no missile before reactiontime ends", not call(probe, "decides_to_fire", close_by, True))
put(probe, "reactiontime", 0)
check("a target within the eager range is shot at", call(probe, "decides_to_fire", close_by, True))
check("no missile without sight", not call(probe, "decides_to_fire", close_by, False))
put(probe, "reactiontime", 5)
put(probe, "provoked", True)
check("provoked fires back once", call(probe, "decides_to_fire", close_by, True) and not get(probe, "provoked"))
'''

STEPS["wake"] = '''
call(mode, "position")
await frames(2)
marine = unreal.GameplayStatics.get_player_pawn(world, 0)
level = get(mode, "data")
start = xy(marine)
spot = next(t for t in get(level, "things") if get(t, "kind") in (2007, 2008, 2011, 2012)
            and math.hypot(start[0] - get(t, "x"), start[1] - get(t, "y")) > 800)
sx, sy = get(spot, "x"), get(spot, "y")
marine.set_actor_location(vec(sx, sy, call(mode, "floor", sx, sy) + 29), False, True)
await frames(2)
px, py = xy(marine)
put(mode, "sound_targets", {})


def spawn_at(x, y, facing, ambush=False):
    demon = spawn("DoomDemon", x, y, call(mode, "floor", x, y) + 29)
    put(demon, "facing", float(facing))
    put(demon, "ambush", ambush)
    add_objects(demon)
    return demon


behind = None
for degrees in range(0, 360, 30):
    dx, dy = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    behind = spawn_at(px + dx * 100, py + dy * 100, degrees)
    await frames(2)
    if call(behind, "sees", marine):
        break
    behind.destroy_actor()
    behind = None
if check("an open spot next to the player", behind is not None):
    check("a monster behind the player stays asleep", not call(behind, "look", mode, marine))
    put(behind, "facing", float(degrees + 180))
    check("a monster facing the player sees it", call(behind, "look", mode, marine))
    behind.destroy_actor()
    close = spawn_at(px + dx * 56, py + dy * 56, degrees)
    await frames(2)
    check("a close monster sees the player", call(close, "sees", marine))
    check("a monster within melee range notices the player from any side", call(close, "look", mode, marine))
    close.destroy_actor()

doors = get(mode, "doors")


def alert(open_doors):
    for door in doors.values():
        put(door, "height", get(door, "target") if open_doors else get(door, "closed"))
    put(mode, "sound_targets", {})
    call(mode, "noise_alert", marine)
    return set(get(mode, "sound_targets").keys())


def hidden_spawn(sectors, ambush=False):
    lines = get(level, "lines")
    vertices = get(level, "vertices")
    for sector in sectors:
        for line in lines:
            a, b = vertices[get(line, "a")], vertices[get(line, "b")]
            span = max(1.0, math.hypot(b.x - a.x, b.y - a.y))
            for side in (8, -8):
                x = (a.x + b.x) / 2 + (b.y - a.y) / span * side
                y = (a.y + b.y) / 2 - (b.x - a.x) / span * side
                if call(mode, "sector_at", x, y) != sector:
                    continue
                demon = spawn_at(x, y, 0.0, ambush)
                if not call(demon, "sees", marine):
                    return demon
                demon.destroy_actor()
    return None


start_sector = call(mode, "sector_at", px, py)
closed = alert(False)
check("noise floods the player's sector and its neighbours", start_sector in closed and len(closed) > 1,
      sorted(closed))
opened = alert(True)
check("open doors let the noise through", closed < opened, (len(closed), len(opened)))
sleeper = hidden_spawn([s for s in closed if s != start_sector])
ambusher = hidden_spawn([s for s in closed if s != start_sector], True)
behind_door = hidden_spawn(sorted(opened - closed))
await frames(2)
if check("test monsters placed out of sight", sleeper and ambusher and behind_door):
    alert(False)
    check("noise wakes a monster in a connected sector", call(sleeper, "look", mode, marine))
    check("an ambush monster out of sight ignores the noise", not call(ambusher, "look", mode, marine))
    check("a closed door blocks the noise", not call(behind_door, "look", mode, marine))
    alert(True)
    check("the noise passes once the door is open", call(behind_door, "look", mode, marine))
    put(mode, "sound_targets", {})
    check("monsters sleep without noise", not call(sleeper, "look", mode, marine))
'''

STEPS["crushers"] = '''
# `check_crushers` of the Python test: a crusher that slows to 1/8 speed when it meets something and a fast one
# that does not. The marine takes 10 per hurting tic, corpses become gibs, dropped items vanish. Doom's E2M2 has
# both (73 and 77); Freedoom has neither there, so its silent crusher of E2M5 (141) and fast one of E2M3 (77).
def sector_spots(sector, count):
    """Points well inside a sector, at least 40 map units apart."""
    level = get(mode, "data")
    lines, sides, vertices = get(level, "lines"), get(level, "sides"), get(level, "vertices")
    xs, ys = [], []
    for line in lines:
        for side in (get(line, "right"), get(line, "left")):
            if side != 65535 and get(sides[side], "sector") == sector:
                for vertex in (get(line, "a"), get(line, "b")):
                    xs.append(vertices[vertex].x)
                    ys.append(vertices[vertex].y)
    found = []
    for x in range(int(min(xs)) + 20, int(max(xs)) - 19, 8):
        for y in range(int(min(ys)) + 20, int(max(ys)) - 19, 8):
            around = ((x, y), (x + 20, y), (x - 20, y), (x, y + 20), (x, y - 20))
            if all(call(mode, "sector_at", float(px), float(py)) == sector for px, py in around) and all(
                math.hypot(x - sx, y - sy) >= 40 for sx, sy in found
            ):
                found.append((float(x), float(y)))
                if len(found) == count:
                    return found
    return found


def thing(spot, prefix, kind, health):
    demon = spawn("DoomDemon", spot[0], spot[1], call(mode, "floor", *spot) + 29)
    put(demon, "prefix", prefix)
    put(demon, "type_id", kind)
    put(demon, "health", health)
    freeze(demon)
    add_objects(demon)
    return demon


cases = [("E2M2", 73, True), ("E2M2", 77, False)]
if table("dataset_CONTENT") != "/Game/DoomLocal":
    cases = [("E2M5", 141, True), ("E2M3", 77, False)]
for marker, special, slows in cases:
    ps = call(mode, "primary")
    libcall("campaign", "load_level", mode, marker, 3, libcall("campaign", "inventory", ps))
    put(mode, "testing", True)
    await frames(20)
    if not check(f"{marker} loads", get(mode, "marker") == marker and get(mode, "ready"), get(mode, "marker")):
        break
    marine = unreal.GameplayStatics.get_player_pawn(world, 0)
    ps = call(mode, "primary")
    level = get(mode, "data")
    lines = get(level, "lines")
    ceilings = get(mode, "ceilings")
    # Four spots under the first line of this crusher: `demo()` finds them in one sector, which Doom's E2M2 has
    # room for; Freedoom's crusher corridors are narrower, so the spots may lie in several sectors of the line.
    index, sector, spots = -1, -1, []
    for i, line in enumerate(lines):
        if get(line, "special") != special:
            continue
        index, spots = i, []
        for s in libcall("specials", "targets", mode, line):
            if s in ceilings and len(spots) < 4:
                sector = s if not spots else sector
                spots += sector_spots(s, 4 - len(spots))
        break
    if not check(f"{marker}: room for the test in a sector of crusher {special}", len(spots) == 4, spots):
        break
    put(ps, "armor", 0)
    put(ps, "health", 100)
    put(ps, "god_mode", False)
    call(ps, "set_power", 0, 0.0)
    call(mode, "warp", marine, spots[0][0], spots[0][1], 0.0)
    get(marine, "character_movement").set_movement_mode(unreal.MovementMode.MOVE_NONE)
    corpse = thing(spots[1], "POSS", 3004, 20)
    victim = thing(spots[2], "TROO", 3001, 60)
    call(corpse, "hurt", 1000, None)
    drop = spawn("DoomSprite", spots[3][0], spots[3][1], call(mode, "floor", *spots[3]))
    put(drop, "kind", 2007)
    put(drop, "dropped", True)
    call(drop, "image", table("common_ITEMS")[2007], False)
    add_objects(drop)
    await frames(45)
    check(f"{marker}: a corpse and a drop under crusher {special}",
          get(corpse, "dead") and not get(corpse, "gibbed") and alive(drop))
    ceiling = ceilings[sector]
    check(f"{marker}: crusher {special} starts", libcall("specials", "activate", mode, index, "walk", None))
    base_speed = get(ceiling, "speed")
    health = 100
    damage_ok = speed_ok = True
    for _ in range(2400):
        await frames(1)
        if get(ps, "dead") and get(victim, "dead") and get(corpse, "gibbed") and not alive(drop):
            break
        now_health = get(ps, "health")
        damage_ok = damage_ok and (100 - now_health) % 10 == 0 and now_health <= health
        health = now_health
        if health < 100:
            speed_ok = speed_ok and get(ceiling, "speed") == (base_speed / 8 if slows else base_speed)
    check(f"{marker}: crush damage is 10 a hit", damage_ok, health)
    check(f"{marker}: crusher {special} speed", speed_ok, get(ceiling, "speed"))
    check(f"{marker}: crusher {special} kills the marine", get(ps, "dead"))
    check(f"{marker}: crusher {special} kills a monster", get(victim, "dead"))
    check(f"{marker}: a corpse is crushed into gibs", get(corpse, "gibbed") and get(corpse, "pose") == "POL5A",
          get(corpse, "pose"))
    check(f"{marker}: a dropped item is crushed", not alive(drop))
    get(marine, "character_movement").set_movement_mode(unreal.MovementMode.MOVE_WALKING)
ps = call(mode, "primary")
put(ps, "dead", False)
put(ps, "health", 100)
libcall("campaign", "load_level", mode, "E1M1", 3, libcall("campaign", "inventory", ps))
check("E1M1 loads again", get(mode, "marker") == "E1M1" and get(mode, "ready"))
'''

STEPS["restart"] = '''
call(mode, "restart")
put(mode, "testing", True)
await frames(20)
ps = call(mode, "primary")
check("restart resets", get(ps, "health") == 100 and not get(mode, "won") and get(mode, "kills") == 0,
      (get(ps, "health"), get(mode, "won"), get(mode, "kills")))
check("restart spawns the monsters again", len(get(mode, "enemies")) == get(mode, "total") > 0,
      (len(get(mode, "enemies")), get(mode, "total")))
check("restart places the marine", get(mode, "positioned"))
'''

# Only when asked for (`python tests/smoke.py maps`): it takes minutes.
STEPS["maps"] = '''
for marker in get(mode, "maps"):
    ps = call(mode, "primary")
    libcall("campaign", "load_level", mode, marker, 3, libcall("campaign", "inventory", ps))
    await frames(10)
    check(marker + " loads, builds and places the marine",
          get(mode, "marker") == marker and get(mode, "ready") and get(mode, "positioned")
          and len(get(mode, "geometry")) > 3, (get(mode, "marker"), get(mode, "total")))
'''
OPTIONAL = {"maps"}

STEPS["stop"] = '''
if les.is_in_play_in_editor():
    les.editor_request_end_play()
    for _ in range(200):
        await asyncio.sleep(0.05)
        if not les.is_in_play_in_editor():
            break
check("the session ends", not les.is_in_play_in_editor())
'''


def log_size() -> int:
    return LOG.stat().st_size if LOG.exists() else 0


def script_errors(start: int) -> list[str]:
    if not LOG.exists():
        return []
    with LOG.open("rb") as handle:
        handle.seek(start)
        text = handle.read().decode("utf-8", errors="replace")
    return [line.strip() for line in text.splitlines() if SCRIPT_ERRORS.search(line)]


def main(argv: list[str]) -> int:
    client = Client(timeout=1800)
    # Every step needs a session that has left the title screen.
    names = [n for n in STEPS if n in argv or (not argv and n not in OPTIONAL) or n in ("start", "play", "stop")]
    failures: list[str] = []
    for name in names:
        start = log_size()
        try:
            text = client.python(PRELUDE + STEPS[name] + EPILOGUE)
            result = json.loads(text) if isinstance(text, str) else text
        except (McpError, json.JSONDecodeError, OSError) as exc:
            failures.append(f"{name}: the step raised: {exc}")
            print(f"{name:12} ERROR {exc}")
            if name == "start":
                break
            continue
        for check, ok, detail in result["checks"]:
            print(f"{name:12} {'ok  ' if ok else 'FAIL'} {check}" + ("" if ok or not detail else f"  ({detail})"))
            if not ok:
                failures.append(f"{name}: {check} ({detail})")
        if result.get("data"):
            print(f"{name:12} data {json.dumps(result['data'])}")
        errors = script_errors(start)
        for line in errors[:20]:
            print(f"{name:12} LOG  {line[:300]}")
        if errors:
            failures.append(f"{name}: {len(errors)} script errors in the log")
    if failures:
        print(f"\n{len(failures)} failed:")
        for failure in failures:
            print("  " + failure)
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
