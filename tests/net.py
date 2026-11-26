"""Network test of the Blueprint game: a listen server and a client in one Play-In-Editor session.

    python tests/net.py [coop] [deathmatch]     (both when none is named)

The editor's play settings run a listen server with one client in the editor's process (Play-In-Editor's
"Play As Listen Server", one client, run under one process). An in-process server takes no URL options, so for
deathmatch the host then travels to the map with them (`servertravel /Engine/Maps/Entry?match=deathmatch?
fraglimit=2`), and the client follows. Each step is editor Python that
looks at both worlds and calls the Blueprint functions with `call_method`, as tests/smoke.py does.

It checks what the Python game's README promises for co-op: the client builds the level from its own copy of
the map; the marines stand at different player starts; a monster killed on the server dies on the client; a door
opened on the server opens on the client (the mover state); a pickup taken disappears on both; the client's fire
request (its remote calls) hurts a monster on the server; the intermission and the level change reach the client.
For deathmatch: the mode reaches the client, a frag is counted and replicated, a dead marine comes back at a
deathmatch start, and the frag limit ends the level on both machines.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tests"))
from smoke import script_errors, log_size  # noqa: E402
from ue_mcp import Client, McpError  # noqa: E402

PRELUDE = '''
import json, math
les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
checks = []
data = {}


def check(name, ok, detail=""):
    checks.append([name, bool(ok), str(detail)])
    return bool(ok)


def load(name):
    return unreal.load_object(None, "/Game/DoomBP/" + name + "." + name + "_C")


def get(obj, key):
    return obj.get_editor_property(key)


def put(obj, key, value):
    obj.set_editor_property(key, value)


def call(obj, name, *args):
    return obj.call_method(name, args=tuple(args)) if args else obj.call_method(name)


def remote(world, obj, name, *args):
    """call(obj, name, *args), run by the engine on its next tick. UE 5.8 runs every function editor Python calls,
    and all it calls in turn, on this machine: a remote call made from here (a client's to_server_*, a server's
    owner_* or ClientTravel) would never cross the network. A console command the engine defers is outside that
    rule; `KE` calls a function by name with its arguments as text."""
    words = []
    for arg in args:
        if isinstance(arg, bool):
            words.append("true" if arg else "false")
        elif isinstance(arg, unreal.Object):
            words.append(arg.get_path_name())
        elif isinstance(arg, str):
            words.append('"' + arg + '"')
        else:
            words.append(repr(arg))
    path = obj if isinstance(obj, str) else obj.get_path_name()
    unreal.SystemLibrary.execute_console_command(world, " ".join(["DEFER KE", path, name, *words]))


def console_command(world, command):
    """A console command in `world`, run by the engine on its next tick (see remote)."""
    # Editor Python gives a function library's default object as its class: it is named by its path.
    remote(world, "/Script/Engine.Default__KismetSystemLibrary", "ExecuteConsoleCommand", world, command, None)


def lib(name):
    return unreal.get_default_object(load(name))


def libcall(module, name, world, *args):
    return lib(module).call_method(name, args=(*args, world))


def worlds():
    """The server's world and the client's: the worlds of the Doom game states (every machine has one)."""
    server = client = None
    for actor in unreal.ObjectIterator(unreal.Actor):
        if actor.get_class().get_name() != "DoomGameState_C" or not unreal.SystemLibrary.is_valid(actor):
            continue
        world = actor.get_world()
        if world is None:
            continue
        if unreal.SystemLibrary.is_server(world):
            server = world
        else:
            client = world
    return server, client


def one(world, name):
    return unreal.GameplayStatics.get_actor_of_class(world, load(name))


def every(world, name):
    return list(unreal.GameplayStatics.get_all_actors_of_class(world, load(name)))


def now(world):
    return unreal.GameplayStatics.get_time_seconds(world)


async def frames(world, n):
    """Wait n frames of 1/60 s of `world`'s game time."""
    target = now(world) + n / 60
    for _ in range(200000):
        if now(world) >= target:
            return
        await asyncio.sleep(0.005)


async def until(world, test, seconds):
    """Wait until test() holds, for at most `seconds` of `world`'s game time; returns test()."""
    end = now(world) + seconds
    while now(world) < end:
        if test():
            return True
        await asyncio.sleep(0.01)
    return bool(test())


def vec(x, y, z=0.0):
    return unreal.Vector(x * 2.0, -y * 2.0, z * 2.0)


def xy(actor):
    p = actor.get_actor_location()
    return p.x / 2.0, -p.y / 2.0


def counterpart(actor, others):
    """The replica of a server actor among a client's actors: the one at its place."""
    best, best_distance = None, 1e9
    p = actor.get_actor_location()
    for other in others:
        d = (other.get_actor_location() - p).length()
        if d < best_distance:
            best, best_distance = other, d
    return best if best_distance < 4.0 else None


server, client = worlds()
mode = one(server, "DoomHangarMode") if server else None
sgs = one(server, "DoomGameState") if server else None
cgs = one(client, "DoomGameState") if client else None
'''

EPILOGUE = '''
json.dumps({"checks": checks, "data": data})
'''


def start_step(options: str) -> str:
    return '''
if les.is_in_play_in_editor():
    les.editor_request_end_play()
    for _ in range(200):
        await asyncio.sleep(0.05)
        if not les.is_in_play_in_editor():
            break
# UE 5.8's editor Python has no type for the play settings: they are set through the engine's JSON reader.
unreal.ToolsetLibrary.set_object_properties(
    unreal.find_object(None, "/Script/UnrealEd.Default__LevelEditorPlaySettings"),
    '{"PlayNetMode": "PIE_ListenServer", "PlayNumberOfClients": 2, "RunUnderOneProcess": true}')
les.editor_request_begin_play()
for _ in range(1200):
    await asyncio.sleep(0.05)
    server, client = worlds()
    if server is not None and client is not None:
        mode = one(server, "DoomHangarMode")
        cgs = one(client, "DoomGameState")
        if mode is not None and get(mode, "positioned") and cgs is not None and get(cgs, "ready"):
            break
if OPTIONS and server is not None:
    # An in-process Play-In-Editor server takes no URL options (the play settings' server game options are for a
    # server in its own process): the host travels to the map with them, as `servertravel` does in a game.
    # While the client reconnects, its marine still stands on its old world's geometry, and the engine's
    # ensureAlways (FNetGUIDCache::SupportsObject: another PIE instance's object) fires on every move it sends,
    # each time capturing a callstack: both worlds then tick about once a second and the travel, which waits 4 s
    # of game time, takes minutes. The reference is dropped either way; reported once, the travel takes a moment.
    unreal.SystemLibrary.execute_console_command(server, "core.EnsureAlwaysEnabled 0")
    console_command(server, "servertravel /Engine/Maps/Entry" + OPTIONS)
    for _ in range(1200):
        await asyncio.sleep(0.05)
        server, client = worlds()
        if server is not None and client is not None:
            mode = one(server, "DoomHangarMode")
            cgs = one(client, "DoomGameState")
            if mode is not None and get(mode, "positioned") and get(mode, "match_name") != "coop" \\
                    and cgs is not None and get(cgs, "ready") and get(cgs, "match_name") != "coop":
                break
    unreal.SystemLibrary.execute_console_command(None, "core.EnsureAlwaysEnabled 1")
check("a listen server and a client", server is not None and client is not None, (server, client))
check("the server is a listen server", server is not None and not unreal.SystemLibrary.is_standalone(server)
      and unreal.SystemLibrary.is_server(server))
check("the client is a client", client is not None and not unreal.SystemLibrary.is_server(client))
mode = one(server, "DoomHangarMode")
check("the simulation runs on the server", mode is not None and get(mode, "networked"))
check("no simulation on the client", one(client, "DoomHangarMode") is None)
cgs = one(client, "DoomGameState")
check("the client's game state built the level", cgs is not None and get(cgs, "ready"))
'''.replace("OPTIONS", repr(options))


STEPS: dict[str, list[tuple[str, str]]] = {"coop": [], "deathmatch": []}

STEPS["coop"].append(("start", start_step("")))

STEPS["coop"].append(("level", '''
await frames(server, 30)
sdata, cdata = get(mode, "data"), get(cgs, "data")
check("the client loaded its own copy of the map", cdata is not None and get(cgs, "marker") == get(mode, "marker")
      and len(get(cdata, "sectors")) == len(get(sdata, "sectors")) and len(get(cdata, "lines")) == len(get(sdata, "lines")),
      (get(cgs, "marker"), len(get(cdata, "sectors")) if cdata else None))
geometry = get(cgs, "geometry")
check("the client built the level's geometry", len(geometry) > 3
      and sum(get(g, "mesh").get_num_sections() for g in geometry if g is not None) > 100, len(geometry))
check("the match is co-op on both", get(mode, "match_name") == "coop" and get(cgs, "match_name") == "coop")
check("the client's runtime is its game state", libcall("common", "mode_now", client) == cgs)
check("the server's runtime is the game mode", libcall("common", "mode_now", server) == mode)
smarines = every(server, "DoomMarine")
check("two marines on the server", len(smarines) == 2, len(smarines))
starts = {get(t, "kind"): (get(t, "x"), get(t, "y")) for t in get(sdata, "things") if get(t, "kind") in (1, 2, 3, 4)}
places = []
for m in smarines:
    ps = call(m, "doom_state")
    index = get(ps, "start_index")
    x, y = xy(m)
    sx, sy = starts[index + 1]
    places.append((index, round(x), round(y)))
    check(f"marine {index + 1} stands at player start {index + 1}", math.hypot(x - sx, y - sy) < 2, (x, y, sx, sy))
check("the marines have different starts", len({p[0] for p in places}) == 2, places)
cmarines = every(client, "DoomMarine")
check("the client sees both marines", len(cmarines) == 2, len(cmarines))
for m in smarines:
    replica = counterpart(m, cmarines)
    check("a marine is where the server has it on the client", replica is not None)
data["places"] = places
'''))

STEPS["coop"].append(("monster", '''
senemies = [e for e in get(mode, "enemies") if e is not None and not get(e, "dead")]
cdemons = every(client, "DoomDemon")
check("the client has the monsters", len(cdemons) == len(get(mode, "enemies")), (len(cdemons), len(get(mode, "enemies"))))
victim = senemies[0]
replica = counterpart(victim, cdemons)
check("a monster's replica on the client", replica is not None and not get(replica, "dead"))
call(victim, "hurt", 1000, None)
check("the monster dies on the server", get(victim, "dead"))
ok = await until(client, lambda: replica is not None and get(replica, "dead"), 3)
check("the monster dies on the client", ok)
await until(client, lambda: get(cgs, "kills") == get(mode, "kills"), 3)
check("the kill count reaches the client", get(cgs, "kills") == get(mode, "kills") == 1, (get(cgs, "kills"), get(mode, "kills")))
'''))

STEPS["coop"].append(("door", '''
doors = get(mode, "doors")
door_index = sorted(doors.keys())[0]
call(mode, "open_door", door_index)
await frames(server, 100)
height = get(doors[door_index], "height")
check("a door opens on the server", height > 40, height)
cdoors = get(cgs, "doors")
ok = await until(client, lambda: abs(get(cdoors[door_index], "height") - get(doors[door_index], "height")) < 1, 2)
check("the door opens on the client (the mover state)", ok and get(cdoors[door_index], "height") > 40,
      get(cdoors[door_index], "height"))
movers = get(cgs, "mover_state")
check("the mover state has every door, floor and ceiling",
      len(movers) == len(doors) + len(get(mode, "movers")) + len(get(mode, "ceilings")), len(movers))
'''))

STEPS["coop"].append(("pickup", '''
# A bonus (health 2014 or armor 2015) or a clip: something the host's marine takes and that does not stay.
host = unreal.GameplayStatics.get_player_pawn(server, 0)
host_ps = call(host, "doom_state")
item = None
for obj in get(mode, "objects"):
    if obj is not None and obj.get_class().get_name() == "DoomSprite_C" and get(obj, "kind") in (2014, 2015, 2007, 2008) \\
            and not get(obj, "taken") and not get(obj, "dropped"):
        item = obj
        break
if check("a pickup to take", item is not None):
    citem = counterpart(item, every(client, "DoomSprite"))
    check("its replica on the client is shown", citem is not None and not get(citem, "hidden") and not get(citem, "taken"))
    x, y = xy(item)
    call(mode, "warp", host, x, y, 0.0)
    ok = await until(server, lambda: get(item, "taken"), 2)
    check("the pickup is taken on the server", ok)
    check("it is hidden on the server", get(item, "hidden"))
    ok = await until(client, lambda: citem is not None and get(citem, "taken"), 2)
    check("the pickup disappears on the client (taken, hidden)", ok and get(citem, "hidden"))
'''))

STEPS["coop"].append(("fire", '''
# The client's marine is put in front of a monster by the server; the client then asks to fire (its remote
# calls to_server_aim and to_server_fire), and the server's shot hurts the monster.
ccontroller = unreal.GameplayStatics.get_player_controller(client, 0)
put(ccontroller, "automated", True)
cps = call(ccontroller, "doom_state")
sps = None
for ps in every(server, "DoomPlayerState"):
    if get(ps, "start_index") == get(cps, "start_index"):
        sps = ps
smarine = sps.get_pawn() if sps is not None else None
target = None
for e in get(mode, "enemies"):
    if e is None or get(e, "dead"):
        continue
    ex, ey = xy(e)
    for degrees in range(0, 360, 45):
        sx, sy = ex + 120 * math.cos(math.radians(degrees)), ey + 120 * math.sin(math.radians(degrees))
        if call(mode, "sector_at", sx, sy) != call(mode, "sector_at", ex, ey):
            continue
        # From the engine's tick, so that warp's owner_warp reaches the client (see remote).
        remote(server, mode, "warp", smarine, sx, sy, degrees + 180.0)
        await frames(server, 2)
        if call(e, "sees", smarine):
            target = e
            break
    if target is not None:
        break
if check("a monster in front of the client's marine", target is not None):
    for e in get(mode, "enemies"):
        if e is not None:
            put(e, "awake", False)
    put(target, "health", 1000)
    put(sps, "god_mode", True)
    await frames(server, 30)
    health = get(target, "health")
    bullets = get(sps, "bullets")
    fire_serial = get(cps, "fire_serial")
    cmarine = ccontroller.get_controlled_pawn()
    direction = (target.get_actor_location() - cmarine.get_actor_location())
    direction = direction / direction.length()
    for _ in range(3):
        remote(client, ccontroller, "to_server_aim", direction.x, direction.y, direction.z)
        remote(client, ccontroller, "to_server_fire", True)
        await frames(client, 20)
        remote(client, ccontroller, "to_server_fire", False)
        await frames(client, 20)
    check("the server spent the client's bullets", get(sps, "bullets") < bullets, (bullets, get(sps, "bullets")))
    check("the client's shot hurts the monster on the server", get(target, "health") < health,
          (health, get(target, "health")))
    check("the shot reaches the client's screen (fire_serial, on_fire)", get(cps, "fire_serial") > fire_serial
          and get(cps, "fired_weapon") == "pistol", (fire_serial, get(cps, "fire_serial")))
    check("the client's ammo replicates", get(cps, "bullets") == get(sps, "bullets"), (get(cps, "bullets"), get(sps, "bullets")))
    # A kill by the client's shot is the client's marine's.
    put(target, "health", 1)
    for _ in range(3):
        if get(target, "dead"):
            break
        remote(client, ccontroller, "to_server_aim", direction.x, direction.y, direction.z)
        remote(client, ccontroller, "to_server_fire", True)
        await frames(client, 20)
        remote(client, ccontroller, "to_server_fire", False)
        await frames(client, 20)
    check("the client's shot kills the monster", get(target, "dead"))
    check("the kill is credited to the client's marine", get(sps, "kills") == 1, get(sps, "kills"))
    ok = await until(client, lambda: get(cps, "kills") == 1, 2)
    check("its kill count replicates to the client", ok)
    put(sps, "god_mode", False)
    put(ccontroller, "automated", False)
'''))

STEPS["coop"].append(("cheat", '''
# A client's cheat goes to the server (to_server_cheat) and the answer back (owner_console); IDCLEV is the host's.
ccontroller = unreal.GameplayStatics.get_player_controller(client, 0)
cps = call(ccontroller, "doom_state")
sps = [ps for ps in every(server, "DoomPlayerState") if get(ps, "start_index") == get(cps, "start_index")][0]
# The console runs from the engine's tick (remote), so that its remote call reaches the server.
remote(client, lib("console"), "execute", cgs, "iddqd", ccontroller, client)
ok = await until(server, lambda: get(sps, "god_mode"), 2)
check("a client's cheat is sent: the server runs it", ok)
ok = await until(client, lambda: get(cps, "god_mode"), 2)
check("IDDQD from the client works on the server and replicates", ok)
lines = list(get(cgs, "console_lines"))
check("the server answers in the client's console", lines and lines[-1] == "GOD MODE ON", lines[-3:])
remote(client, lib("console"), "execute", cgs, "idclev12", ccontroller, client)
await frames(client, 30)
lines = list(get(cgs, "console_lines"))
check("only the host changes the map", lines and lines[-1] == "ONLY THE HOST CAN CHANGE THE MAP", lines[-2:])
remote(client, lib("console"), "execute", cgs, "iddqd", ccontroller, client)
await until(client, lambda: not get(cps, "god_mode"), 2)
'''))

STEPS["coop"].append(("intermission", '''
libcall("campaign", "finish_level", server, mode, False)
ok = await until(client, lambda: get(cgs, "won"), 2)
check("the exit reaches the client (won)", ok)
stats = libcall("campaign", "intermission_stats", client, cgs)
rows = list(get(stats, "rows"))
check("the client's intermission has a row per marine", len(rows) == 2, len(rows))
cindex = get(call(unreal.GameplayStatics.get_player_controller(client, 0), "doom_state"), "start_index")
check("the client's intermission credits the client's kill", [get(r, "kills") for r in rows if get(r, "player") == cindex + 1] == [1],
      [(get(r, "player"), get(r, "kills")) for r in rows])
check("no frags in a co-op intermission", not get(stats, "frags"))
data["intermission"] = [[get(r, "player"), get(r, "kills_percent"), get(r, "items_percent")] for r in rows]
ok = await until(server, lambda: get(mode, "marker") == "E1M2", 12)
check("the server moves on after the intermission", ok, get(mode, "marker"))
ok = await until(client, lambda: get(cgs, "built_marker") == "E1M2" and get(cgs, "ready"), 5)
check("the level change reaches the client: it builds E1M2", ok, (get(cgs, "marker"), get(cgs, "built_marker")))
check("the client's level is E1M2's", len(get(get(cgs, "data"), "sectors")) == len(get(get(mode, "data"), "sectors")))
check("the intermission is over on both", not get(mode, "won") and not get(cgs, "won"))
await frames(server, 20)
for m in every(server, "DoomMarine"):
    ps = call(m, "doom_state")
    check(f"marine {get(ps, 'start_index') + 1} keeps its pistol and bullets", "pistol" in set(get(ps, "weapons")))
'''))

STEPS["deathmatch"].append(("start", start_step("?match=deathmatch?fraglimit=2")))

STEPS["deathmatch"].append(("rules", '''
await frames(server, 30)
check("the host's options: deathmatch", get(mode, "match_name") == "deathmatch" and get(mode, "fraglimit") == 2,
      (get(mode, "match_name"), get(mode, "fraglimit")))
check("the client learns the mode from the game state", get(cgs, "match_name") == "deathmatch", get(cgs, "match_name"))
check("no monsters in a deathmatch by default", len(get(mode, "enemies")) == 0 and not every(client, "DoomDemon"),
      len(get(mode, "enemies")))
sdata = get(mode, "data")
dm = [(get(t, "x"), get(t, "y")) for t in get(sdata, "things") if get(t, "kind") == 11][:10]
if not dm:
    dm = [(get(t, "x"), get(t, "y")) for t in get(sdata, "things") if get(t, "kind") in (1, 2, 3, 4)]
data["deathmatch_starts"] = len(dm)
for m in every(server, "DoomMarine"):
    x, y = xy(m)
    check("a marine starts at a deathmatch start", min(math.hypot(x - a, y - b) for a, b in dm) < 2, (x, y))
'''))

STEPS["deathmatch"].append(("frags", '''
host = unreal.GameplayStatics.get_player_pawn(server, 0)
host_ps = call(host, "doom_state")
ccontroller = unreal.GameplayStatics.get_player_controller(client, 0)
cps = call(ccontroller, "doom_state")
sps = None
for ps in every(server, "DoomPlayerState"):
    if ps != host_ps:
        sps = ps
victim = sps.get_pawn()
call(mode, "hurt", 10000, victim, host, False)
check("the host's kill kills the other marine", get(sps, "dead"))
check("the killer gets a frag", get(host_ps, "frags") == 1, get(host_ps, "frags"))
check("the frag table says who killed whom", list(get(host_ps, "frag_table"))[get(sps, "start_index")] == 1,
      list(get(host_ps, "frag_table")))
chost = None
for ps in every(client, "DoomPlayerState"):
    if get(ps, "start_index") == get(host_ps, "start_index"):
        chost = ps
ok = await until(client, lambda: chost is not None and get(chost, "frags") == 1, 2)
check("the frag replicates to the client", ok)
ok = await until(client, lambda: get(cps, "dead"), 2)
check("the client's marine is dead on the client", ok)
sdata = get(mode, "data")
dm = [(get(t, "x"), get(t, "y")) for t in get(sdata, "things") if get(t, "kind") == 11][:10]
if not dm:
    dm = [(get(t, "x"), get(t, "y")) for t in get(sdata, "things") if get(t, "kind") in (1, 2, 3, 4)]
ok = await until(server, lambda: not get(sps, "dead"), 5)
check("the dead marine comes back after three seconds", ok)
x, y = xy(victim)
check("it comes back at a deathmatch start", min(math.hypot(x - a, y - b) for a, b in dm) < 2, (x, y))
check("it comes back with the pistol and 50 bullets", get(sps, "weapon") == "pistol" and get(sps, "bullets") == 50
      and get(sps, "health") == 100)
await until(client, lambda: not get(cps, "dead"), 2)
check("the client sees itself alive again", not get(cps, "dead"))
# A suicide costs a frag.
call(mode, "hurt", 10000, victim, None, True)
check("a suicide (the level) costs a frag", get(sps, "frags") == -1, get(sps, "frags"))
ok = await until(server, lambda: not get(sps, "dead"), 5)
# The frag limit (2) ends the level on both machines.
call(mode, "hurt", 10000, victim, host, False)
check("the second frag reaches the limit", get(host_ps, "frags") == 2, get(host_ps, "frags"))
ok = await until(server, lambda: get(mode, "won"), 2)
check("the frag limit ends the level on the server", ok)
ok = await until(client, lambda: get(cgs, "won"), 2)
check("and on the client", ok)
# The player states replicate on their own: the client's frags may come a frame after the end of the level.
await until(client, lambda: sorted(get(r, "frags") for r in get(libcall("campaign", "intermission_stats", client, cgs),
                                                                 "rows")) == [-1, 2], 2)
stats = libcall("campaign", "intermission_stats", client, cgs)
rows = list(get(stats, "rows"))
check("the client's intermission is the frag matrix", get(stats, "frags") and len(rows) == 2)
check("the frag matrix rows", sorted(get(r, "frags") for r in rows) == [-1, 2], [get(r, "frags") for r in rows])
data["frag_rows"] = [[get(r, "player"), get(r, "frags"), list(get(r, "victims"))] for r in rows]
'''))

STOP = '''
if les.is_in_play_in_editor():
    les.editor_request_end_play()
    for _ in range(200):
        await asyncio.sleep(0.05)
        if not les.is_in_play_in_editor():
            break
unreal.ToolsetLibrary.set_object_properties(
    unreal.find_object(None, "/Script/UnrealEd.Default__LevelEditorPlaySettings"),
    '{"PlayNetMode": "PIE_Standalone", "PlayNumberOfClients": 1}')
check("the session ends", not les.is_in_play_in_editor())
'''


def main(argv: list[str]) -> int:
    client = Client(timeout=1800)
    groups = [g for g in STEPS if g in argv] or list(STEPS)
    failures: list[str] = []
    for group in groups:
        for name, body in [*STEPS[group], ("stop", STOP)]:
            label = f"{group}.{name}"
            start = log_size()
            try:
                text = client.python(PRELUDE + body + EPILOGUE)
                result = json.loads(text) if isinstance(text, str) else text
            except (McpError, json.JSONDecodeError, OSError) as exc:
                failures.append(f"{label}: the step raised: {exc}")
                print(f"{label:22} ERROR {exc}")
                if name == "start":
                    break
                continue
            for check, ok, detail in result["checks"]:
                print(f"{label:22} {'ok  ' if ok else 'FAIL'} {check}" + ("" if ok or not detail else f"  ({detail})"))
                if not ok:
                    failures.append(f"{label}: {check} ({detail})")
            if result.get("data"):
                print(f"{label:22} data {json.dumps(result['data'])}")
            errors = script_errors(start)
            for line in errors[:20]:
                print(f"{label:22} LOG  {line[:300]}")
            if errors:
                failures.append(f"{label}: {len(errors)} script errors in the log")
    if failures:
        print(f"\n{len(failures)} failed:")
        for failure in failures:
            print("  " + failure)
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
