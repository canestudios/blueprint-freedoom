"""The lit (Lumen) mode, in a Play-In-Editor session of an editor started with the settings it needs:

    python tools/ue_mcp.py start -dx12 -RenderOffscreen "-ini:Engine:<the lit settings>"   (see LIT_SETTINGS)
    python tests/lit.py [--shots [folder]]

The project leaves Lumen off, so the editor is given the Python README's settings on its command line
(`python tests/lit.py --command` prints them); nothing is written to the project's config. The checks are the
Python game's own (`demo()`: the menu row, the switch both ways, the sliders' steps, kept in the classic look,
the reset) and what the lit mode makes: the sun, the sky light and the exposure volume, the sector, panel and
thing lights, the lit materials on the level and on the sprites, a muzzle flash, and all of it gone and the flat
materials back after switching to the classic look. `--shots` also takes screenshots (Saved/screens/lit by
default), in the lit look and in the classic one after the switch. In an editor without a renderer (`-nullrhi`
and the same settings) everything but the screenshots runs: the settings are console variables, read the same.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
sys.path.insert(0, str(REPO / "tools"))
from screens import SHOOT  # noqa: E402
from smoke import EPILOGUE, PRELUDE, STEPS, log_size, script_errors  # noqa: E402
from ue_mcp import Client  # noqa: E402

SECTION = "[/Script/Engine.RendererSettings]"
LIT_SETTINGS = [
    "r.DynamicGlobalIlluminationMethod=1",
    "r.ReflectionMethod=1",
    "r.RayTracing=True",
    "r.Lumen.HardwareRayTracing=True",
    "r.SkinCache.CompileShaders=True",
]
# DirectX 12 with Shader Model 6 (the engine's defaults target SM5 only, where ray tracing is off).
WINDOWS = "[/Script/WindowsTargetPlatform.WindowsTargetSettings]:+D3D12TargetedShaderFormats=PCD3D_SM6"
COMMAND = ["-dx12", "-sm6", "-ini:Engine:" + ",".join([*(SECTION + ":" + s for s in LIT_SETTINGS), WINDOWS])]

LIT = '''
import os
put(controller, "automated", True)


def lights_in_world():
    return len(unreal.GameplayStatics.get_all_actors_of_class(world, unreal.PointLight))


def parents():
    """How many of the level's material instances have a lit parent, and how many a flat one."""
    lit = flat = 0
    for key, mat in dict(get(mode, "materials")).items():
        if mat is None or "fuzz" in key or key.endswith("|True") or key.endswith("|true"):
            continue  # the fuzz and the sky are the same in both looks
        name = mat.get_editor_property("parent").get_name()
        if name.endswith("Lit"):
            lit += 1
        else:
            flat += 1
    return lit, flat


cvar = unreal.SystemLibrary.get_console_variable_int_value
check("the engine has the lit settings (Lumen GI and reflections, ray tracing)",
      cvar("r.DynamicGlobalIlluminationMethod") == 1 and cvar("r.RayTracing") == 1, [cvar("r.RayTracing")])
missing = list(libcall("lighting", "missing_settings"))
check("lighting.supported()", libcall("lighting", "supported"), missing)
check("lighting.active()", libcall("lighting", "active"))
put(mode, "menu", "main")
rows = list(libcall("campaign", "menu_rows", mode))
check("the menu's LIGHTING: LIT row and the sliders",
      "LIGHTING: LIT" in rows and rows[rows.index("LIGHTING: LIT") + 1:-1] == list(libcall("lighting", "slider_rows")), rows)
check("four slider rows in the lit look", len(libcall("lighting", "slider_rows")) == 4)
libcall("campaign", "leave_menu", mode)
put(mode, "started", True)
put(mode, "testing", True)
await frames(60)
rig = get(gi, "lighting__rig")
data["rig"] = {"sector_lights": len(get(rig, "sector_lights")), "thing_lights": len(get(rig, "lights")),
               "point_lights": lights_in_world(), "lit_materials": parents()[0], "flat_materials": parents()[1]}
check("the sun", get(rig, "sun") is not None and alive(get(rig, "sun")))
check("the sky light", get(rig, "sky") is not None and alive(get(rig, "sky")))
volume = get(rig, "exposure")
check("the exposure volume", volume is not None and alive(volume) and get(volume, "unbound"))
settings = get(volume, "settings")
check("its exposure: fixed brightness and the bias, overridden",
      get(settings, "override_auto_exposure_bias") and get(settings, "override_auto_exposure_min_brightness")
      and get(settings, "auto_exposure_min_brightness") == 1.0 and get(settings, "auto_exposure_bias") == 0.0,
      (get(settings, "override_auto_exposure_bias"), get(settings, "auto_exposure_bias")))
check("sector and panel lights", len(get(rig, "sector_lights")) > 0, len(get(rig, "sector_lights")))
check("lights on things (lamps, torches, barrels)", len(get(rig, "lights")) > 0, len(get(rig, "lights")))
check("the level's materials are the lit ones", parents()[0] > 0 and parents()[1] == 0, parents())
check("Lumen is on (the startup values)", cvar("r.DynamicGlobalIlluminationMethod") == 1 and cvar("r.ReflectionMethod") == 1)
ps = call(mode, "primary")
put(ps, "god_mode", True)
put(ps, "weapon", "shotgun")
put(ps, "shells", 50)
put(ps, "cooldown", 0.0)
put(ps, "weapon_action", "")
call(mode, "fire", ps)
for _ in range(60):  # the shot comes on the weapon's firing tic
    if get(ps, "shells") < 50:
        break
    await frames(1)
# A flash is a light of the pool; it lasts a tenth of a second, then waits in the pool for the next one.
pool = list(get(rig, "pool"))
check("a muzzle flash", get(ps, "shells") < 50 and len(pool) > 0, (get(ps, "shells"), len(pool)))
if SHOTS:
    await frames(30)
    await shoot("lit-1-game")
# The sliders, as `demo()` checks them.
libcall("lighting", "adjust", mode, "world", 99)
libcall("lighting", "adjust", mode, "lights", -99)
libcall("lighting", "adjust", mode, "exposure", 1)
check("sliders clamp and step", [libcall("lighting", "slider_value", k) for k in ("world", "lights", "exposure")]
      == [3.0, 0.25, 0.5])
check("the exposure slider sets the volume's bias", get(get(volume, "settings"), "auto_exposure_bias") == 0.5)
if SHOTS:
    await frames(10)
    await shoot("lit-2-sliders")
# Back to the classic look, as the menu's LIGHTING row does (`toggle`).
check("the row switches to the classic look", libcall("lighting", "toggle", mode) and not libcall("lighting", "active"))
await frames(5)
check("the lights are gone", lights_in_world() == 0 and not alive(get(rig, "sun")), lights_in_world())
check("the flat materials are back", parents()[0] == 0 and parents()[1] > 0, parents())
check("Lumen is off in the classic look", cvar("r.DynamicGlobalIlluminationMethod") == 0 and cvar("r.ReflectionMethod") == 0)
check("no slider rows in the classic look, their values kept",
      not libcall("lighting", "slider_rows") and libcall("lighting", "slider_value", "world") == 3.0)
put(mode, "menu", "main")
rows = list(libcall("campaign", "menu_rows", mode))
check("the row says CLASSIC", "LIGHTING: CLASSIC" in rows, rows)
libcall("campaign", "leave_menu", mode)
if SHOTS:
    await frames(30)
    await shoot("lit-3-classic")
check("and back to the lit look", libcall("lighting", "set_enabled", mode, True) and libcall("lighting", "active"))
libcall("lighting", "reset", mode, "")
check("RESET LIGHTING: neutral", [libcall("lighting", "slider_value", k) for k in ("world", "lights", "exposure")]
      == [1.0, 1.0, 0.0])
await frames(30)
rig = get(gi, "lighting__rig")
check("the lit rig is back", alive(get(rig, "sun")) and lights_in_world() > 0 and parents()[1] == 0, lights_in_world())
if SHOTS:
    await shoot("lit-4-again")
put(ps, "god_mode", False)
'''


def main(argv: list[str]) -> int:
    if "--command" in argv:
        print(" ".join(f'"{a}"' if "[" in a else a for a in COMMAND))
        return 0
    shots = "--shots" in argv
    rest = [a for a in argv if not a.startswith("--")]
    folder = Path(rest[0]) if rest else REPO / "Saved" / "screens" / "lit"
    folder.mkdir(parents=True, exist_ok=True)
    client = Client(timeout=1800)
    header = (f"FOLDER = {str(folder.resolve()).replace(chr(92), '/')!r}\nWIDTH, HEIGHT = 1280, 720\n"
              f"SHOTS = {shots!r}\n")
    failures = 0
    for name, body in (("start", STEPS["start"]), ("lit", SHOOT + LIT), ("stop", STEPS["stop"])):
        start = log_size()
        text = client.python(header + PRELUDE + body + EPILOGUE)
        result = json.loads(text) if isinstance(text, str) else text
        for check, ok, detail in result["checks"]:
            print(f"{name:6} {'ok  ' if ok else 'FAIL'} {check}" + ("" if ok or not detail else f"  ({detail})"))
            failures += not ok
        if result.get("data"):
            print(f"{name:6} data {json.dumps(result['data'])}")
        for line in script_errors(start)[:20]:
            print(f"{name:6} LOG  {line[:300]}")
            failures += 1
    if shots:
        print(f"screenshots in {folder}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
