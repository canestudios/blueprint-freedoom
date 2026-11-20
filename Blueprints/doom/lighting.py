"""Lumen lighting for Doom, used when the project settings allow it (else Doom's flat unlit look).

Nothing is forced: the game reads the running engine's console variables (what the project settings set) and
switches to the lit mode only when Lumen GI and reflections, hardware ray tracing and the skin cache are all
on (see `missing_settings`); otherwise it keeps the unlit look. `-DOOM_LIGHTING=unlit` on the command line forces
the classic look, `-DOOM_LIGHTING=lit` asks for the lit mode and logs one warning naming the missing settings
when it cannot run (Python reads `DOOM_LIGHTING` from the environment, which a Blueprint cannot read).
Needs the lit materials, which the Python game's importer creates next to the unlit ones.

What lights the level:
- every lit material emits a little of its texture, scaled by the sector light level, and Lumen bounces
  that emission around, so bright sectors light their dark neighbours and the mood of the map survives;
- switches, computer screens and lamp textures also emit their bright, saturated pixels (`GLOW_CLASSES`),
  so they light the walls and floor around them;
- point lights on torches, lamps, candles, burning barrels and the glowing items;
- flickering/blinking light sectors drive a point light under their ceiling;
- a sun and a sky light, for the sectors whose ceiling is sky;
- short-lived point lights for muzzle flashes, fireballs, plasma, rockets and explosions.

The pause menu has three test sliders while the lit mode is on (see `SLIDERS`): world brightness (the emissive
parameters already on every material instance, scaled), light intensity (point lights, sun, flashes) and an
exposure bias (an unbound post process volume). All are live, kept for the session and neutral by default.

Python tunes some constants from the environment (`DOOM_EMISSIVE_MIN`, `DOOM_LIGHT_UNIT`...); here they are the
defaults Python falls back to.
"""

from doom import dataset, pylib
from doom.common import SCALE, player_now, sprite_material, vec
from doom.data import (
    GlowClass,
    LiquidClass,
    MuzzleLight,
    PanelSpot,
    ProjectileLight,
    RequiredSetting,
    Slider,
    SurfaceSpec,
    ThingLight,
)
from doom.level import LevelRuntime
from doom.monsters import DoomDemon
from doom.projectiles import DoomProjectile
from doom.records import LightEntry, LightRig
from doom.world import DoomBarrel, DoomSkyLight, DoomSprite

# The classic look's screen settings, applied on every machine that shows the level (server and clients).
DISPLAY_CVARS: list[str] = [
    "r.EyeAdaptationQuality 0",  # Doom's fixed exposure: the engine's auto exposure would blow the level out
    "r.AntiAliasingMethod 0",
    "r.MotionBlurQuality 0",
    "r.ScreenPercentage 100",
    "r.DynamicRes.OperationMode 0",
]
# Runtime console variables applied when a level starts in the lit mode (Lumen tuning, not project settings).
RUNTIME_CVARS: list[str] = [
    "r.Lumen.HardwareRayTracing.LightingMode 2",
    "r.Lumen.TraceMeshSDFs 0",
    "r.LumenScene.DirectLighting.HardwareRayTracing 1",
]
LIT_ASSETS: list[str] = ["M_WorldLit", "M_MaskedWorldLit", "M_SpriteLit", "M_SpriteBillboardLit"]
# console variable, value that is required, project setting that sets it
REQUIRED_SETTINGS: list[RequiredSetting] = [
    RequiredSetting("r.DynamicGlobalIlluminationMethod", 1, "Dynamic Global Illumination Method = Lumen"),
    RequiredSetting("r.ReflectionMethod", 1, "Reflection Method = Lumen"),
    RequiredSetting("r.RayTracing", 1, "Support Hardware Ray Tracing (needs DirectX 12 with SM6)"),
    RequiredSetting("r.Lumen.HardwareRayTracing", 1, "Use Hardware Ray Tracing when available"),
    RequiredSetting("r.SkinCache.CompileShaders", 1, "Support Compute Skin Cache"),
]

# The session's choice: decided at the first level start, then the menu's (Python's `_lit[0]`, None until
# decided: `_lit_decided`).
_lit: Global[bool] = False
_lit_decided: Global[bool] = False
_problems: list[str] = []  # missing settings (cached: project settings cannot change)
_problems_ready: Global[bool] = False
_startup: dict[str, int] = {}  # Lumen method cvars as the project settings had them, restored when lit
RUNTIME_METHOD_CVARS: list[str] = ["r.DynamicGlobalIlluminationMethod", "r.ReflectionMethod"]


def missing_settings() -> list[str]:
    """Project settings the running engine lacks for the lit mode (empty when it can run)."""
    if not _problems_ready:
        for name in RUNTIME_METHOD_CVARS:
            _startup[name] = KismetSystemLibrary.GetConsoleVariableIntValue(name)
        _problems.clear()
        for setting in REQUIRED_SETTINGS:
            if KismetSystemLibrary.GetConsoleVariableIntValue(setting.cvar) != setting.value:
                _problems.append(setting.label)
        if not _problems and not _assets_ready():
            _problems.append("lit materials (run doom.importer:main in the editor)")
        _problems_ready = True
    return list(_problems)


def supported() -> bool:
    """True when the engine and the imported assets allow the lit mode (whatever is currently shown)."""
    return not missing_settings()


def _assets_ready() -> bool:
    for name in LIT_ASSETS:
        if cast(MaterialInterface, pylib.load_object(dataset.CONTENT + "/" + name + "." + name)) is None:
            return False
    return True


def decide() -> bool:
    """Lit mode or not: `DOOM_LIGHTING` (unlit|lit|auto, default auto) and what the engine supports."""
    value, found = KismetSystemLibrary.ParseParamValue(KismetSystemLibrary.GetCommandLine(), "DOOM_LIGHTING=")
    wanted = (value if found else "auto").strip().lower()
    problems = missing_settings()
    if wanted in ("unlit", "off", "flat"):
        return False
    if problems and wanted in ("lit", "lumen", "on"):
        KismetSystemLibrary.PrintString(
            InString="Doom: DOOM_LIGHTING=lit needs these project settings, using the unlit look: "
            + "; ".join(problems),
            bPrintToScreen=False,
        )
    return not problems


def active() -> bool:
    """True when the game runs in the lit (Lumen) mode."""
    if not _lit_decided:
        _lit = decide()
        _lit_decided = True
    return _lit


def parent_path(name: str, sky: bool = False) -> str:
    """Content path of a base material: its lit variant in lumen mode (the sky is the same unlit M_Sky)."""
    if sky:
        return dataset.CONTENT + "/M_Sky.M_Sky"
    suffix = "Lit" if active() else ""
    return dataset.CONTENT + "/" + name + suffix + "." + name + suffix


def surface_normals(vertices: list[Vector], triangles: list[int]) -> list[Vector]:
    """Per-vertex normals of a flat-shaded section (area weighted), facing like the section's winding."""
    sums: list[Vector] = []
    for vertex in vertices:
        sums.append(KismetMathLibrary.MakeVector(0.0, 0.0, 0.0))
    for i in range(0, len(triangles) - 2, 3):
        a = vertices[triangles[i]]
        b = vertices[triangles[i + 1]]
        c = vertices[triangles[i + 2]]
        ux, uy, uz = b.x - a.x, b.y - a.y, b.z - a.z
        vx, vy, vz = c.x - a.x, c.y - a.y, c.z - a.z
        # Unreal is left-handed with clockwise front faces: the front normal is (c - a) x (b - a).
        normal = KismetMathLibrary.MakeVector(vy * uz - vz * uy, vz * ux - vx * uz, vx * uy - vy * ux)
        for k in range(3):
            sums[triangles[i + k]] = sums[triangles[i + k]] + normal
    out: list[Vector] = []
    for s in sums:
        length = math.sqrt(s.x * s.x + s.y * s.y + s.z * s.z)
        if not length:  # Python's `or 1.0`
            length = 1.0
        out.append(KismetMathLibrary.MakeVector(s.x / length, s.y / length, s.z / length))
    return out


# Doom draws these frames fullbright: fire, magic, projectiles and explosions, torches, lamps, spheres.
FULLBRIGHT: list[str] = [
    "BAL1", "BAL2", "BAL7", "MISL", "PLSS", "PLSE", "BFS1", "BFE1", "BFE2", "BEXP", "TFOG", "IFOG",
    "TBLU", "TGRN", "TRED", "SMBT", "SMGT", "SMRT", "CAND", "CBRA", "COLU", "FCAN", "FSKU", "CEYE",
    "SOUL", "PINV", "PINS", "MEGA", "PSTR", "PVIS", "PUFF", "BLUD",
]

EMISSIVE_MIN = 0.20
EMISSIVE_SCALE = 0.70
SPRITE_EMISSIVE = 0.35

# Textures that glow in the lit mode (Doom and Freedoom names). A texel glows when its brightest channel plus
# `chroma` times its saturation passes the threshold (smoothstep over `band`), so screens, buttons and lamp
# pixels emit while the grey frame around them stays dark. `strength` multiplies the texture colour.
# (category, strength, chroma weight, threshold, band, name patterns); the first category that matches wins.
GLOW_CLASSES: list[GlowClass] = [
    GlowClass("switch: wall buttons, both states", 3.0, 1.0, 0.70, 0.30, ["SW1*", "SW2*"]),
    GlowClass("screen: computers, monitors, panels", 3.0, 1.0, 0.70, 0.30, ["COMP*", "PLANET1", "SPACEW*"]),
    GlowClass(
        "lamp: light strips, fixtures, ceiling and floor lights",
        4.0,
        0.0,
        0.60,
        0.15,
        ["LITE*", "TLITE*", "TEKLITE*", "GRNLITE*", "CEIL1_2", "CEIL1_3", "CEIL3_4", "FLAT2", "FLAT17", "FLOOR1_7"],
    ),
]
GLOW_MIX = 1.0  # overall multiplier of every strength above and below

# Liquids and fire (flats and walls): glow of the whole texture (threshold < 0) or only of its bright cracks,
# and the surface gloss Lumen reflects. Lava is strong orange, nukage a weaker green, blood dim, water does
# not glow but is a mirror. (category, glow strength, chroma weight, threshold, band, roughness, specular,
# name patterns); the walls (switch/screen/lamp table above) are looked up first.
LIQUIDS: list[LiquidClass] = [
    LiquidClass("lava: strong orange glow, semi-glossy", 3.0, 0.0, -1.0, 0.1, 0.35, 0.5, ["LAVA*"]),
    LiquidClass("lava rock: bright cracks", 3.0, 1.0, 0.7, 0.3, 1.0, 0.0, ["RROCK0[5-8]", "SLIME09", "SLIME1[0-2]"]),
    LiquidClass("fire walls: glow like lava", 2.5, 0.0, -1.0, 0.1, 1.0, 0.0, ["FIRE*"]),
    LiquidClass("nukage, acid, slime: weaker glow", 1.2, 0.0, -1.0, 0.1, 0.3, 0.6, ["NUKAGE*", "SLIME0[1-8]"]),
    LiquidClass("blood and its falls: dim red glow", 0.4, 0.0, -1.0, 0.1, 0.45, 0.4, ["BLOOD*", "BFALL*"]),
    LiquidClass("slime falls: dim green glow", 0.8, 0.0, -1.0, 0.1, 1.0, 0.0, ["SFALL*"]),
    LiquidClass("water: no glow, glossy mirror", 0.0, 0.0, 0.6, 0.15, 0.06, 1.0, ["FWATER*", "SWATER*"]),
]
DEFAULT_ROUGHNESS = 1.0  # the walls' matte look (the material parameters' defaults)
DEFAULT_SPECULAR = 0.0


def glow_class(key: str) -> tuple[GlowClass, bool]:
    """The glow category of a texture or flat; found false (Python's None) for an ordinary surface."""
    for glow in GLOW_CLASSES:
        for pattern in glow.patterns:
            if pylib.fnmatchcase(key, pattern):
                return glow, True
    return GlowClass(), False


def surface_class(key: str) -> tuple[SurfaceSpec, bool]:
    """(glow strength, chroma weight, threshold, band, roughness, specular) of a glowing or glossy surface;
    found false (Python's None) otherwise."""
    if GLOW_MIX <= 0:  # DOOM_GLOW=0: no glow, no gloss, no panel lights
        return SurfaceSpec(), False
    glow, found = glow_class(key)
    if found:
        return SurfaceSpec(glow.strength, glow.chroma, glow.threshold, glow.band, DEFAULT_ROUGHNESS, DEFAULT_SPECULAR), True
    for liquid in LIQUIDS:
        for pattern in liquid.patterns:
            if pylib.fnmatchcase(key, pattern):
                return SurfaceSpec(
                    liquid.strength, liquid.chroma, liquid.threshold, liquid.band, liquid.roughness, liquid.specular
                ), True
    return SurfaceSpec(), False


def tune_surface(material: MaterialInstanceDynamic, sprite: bool, key: str = "") -> None:
    """Emission of a lit world or sprite material instance: how much of the map's own light survives."""
    gain = world_gain()
    if sprite:
        MaterialInstanceDynamic.SetScalarParameterValue(material, "DoomEmissive", SPRITE_EMISSIVE * gain)
        return
    MaterialInstanceDynamic.SetScalarParameterValue(material, "DoomEmissiveMin", EMISSIVE_MIN * gain)
    MaterialInstanceDynamic.SetScalarParameterValue(material, "DoomEmissiveScale", EMISSIVE_SCALE * gain)
    spec, found = surface_class(key)
    if found:  # the instance keeps these when a switch swaps SW1 <-> SW2 or a liquid animates
        MaterialInstanceDynamic.SetScalarParameterValue(material, "DoomGlow", spec.strength * GLOW_MIX * gain)
        MaterialInstanceDynamic.SetScalarParameterValue(material, "DoomGlowChroma", spec.chroma)
        MaterialInstanceDynamic.SetScalarParameterValue(material, "DoomGlowThreshold", spec.threshold)
        MaterialInstanceDynamic.SetScalarParameterValue(material, "DoomGlowBand", spec.band)
        MaterialInstanceDynamic.SetScalarParameterValue(material, "DoomRoughness", spec.roughness)
        MaterialInstanceDynamic.SetScalarParameterValue(material, "DoomSpecular", spec.specular)


def tune_sprite(material: MaterialInstanceDynamic, key: str) -> None:
    """Fullbright sprites emit their whole texture, the rest only the modest default."""
    base = 1.0 if key[:4] in FULLBRIGHT else SPRITE_EMISSIVE
    MaterialInstanceDynamic.SetScalarParameterValue(material, "DoomEmissive", base * world_gain())


# Test sliders of the pause menu: (menu label, key, values, index of the neutral value). Neutral = the look
# the constants above give; the choice is kept for the whole session (levels, lit/classic switches).
BRIGHTNESS_STEPS: list[float] = [0.25, 0.35, 0.5, 0.7, 1.0, 1.35, 1.75, 2.2, 2.6, 3.0]
EXPOSURE_STEPS: list[float] = [-2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0]  # EV
SLIDERS: list[Slider] = [
    Slider("WORLD BRIGHTNESS", "world", BRIGHTNESS_STEPS, 4),
    Slider("LIGHT INTENSITY", "lights", BRIGHTNESS_STEPS, 4),
    Slider("EXPOSURE", "exposure", EXPOSURE_STEPS, 4),
]
RESET_ROW = "RESET LIGHTING"
_levels: dict[str, int] = {slider.key: slider.neutral for slider in SLIDERS}


def slider_rows() -> list[str]:
    """Menu rows of the sliders: only while the lit mode is on."""
    return [*[slider.label for slider in SLIDERS], RESET_ROW] if active() else []


def slider_key(label: str) -> str:
    """The key of the slider a menu row shows ("" for none: Python's None)."""
    for slider in SLIDERS:
        if slider.label == label:
            return slider.key
    return ""


def slider_value(key: str) -> float:
    for slider in SLIDERS:
        if slider.key == key:
            return slider.steps[_levels[key]]
    return 0.0


def slider_position(key: str) -> tuple[int, int]:
    """(current step, number of steps) of a slider, for drawing."""
    for slider in SLIDERS:
        if slider.key == key:
            return _levels[key], len(slider.steps)
    return 0, 0


def slider_text(key: str) -> str:
    value = slider_value(key)
    return f"{value:+.1f} EV" if key == "exposure" else f"x{value:.2f}"


def world_gain() -> float:
    return slider_value("world")


def light_gain() -> float:
    return slider_value("lights")


def apply_world(mode: LevelRuntime) -> None:
    """Re-scale the emission of every lit world and sprite material instance (no rebuild).

    Python's cache keys are tuples: (key, "billboard", flipped, fuzz) for a sprite's billboard, (key, sprite,
    sector, masked, sky) for the rest; here they are those parts joined by "|" (see `material`)."""
    for cache_key, material in mode.materials.items():
        parts = cache_key.split("|")
        if len(parts) == 4 and parts[3] != str(True):
            tune_sprite(material, parts[0])
        elif len(parts) == 5 and parts[4] != str(True):
            tune_surface(material, parts[1] == str(True), parts[0])
    apply_lights()  # the panel lights scale with it


def every_light() -> list[LightEntry]:
    """Python's `[*_rig.lights.values(), *_rig.pool, *_rig.sector_lights]`."""
    entries: list[LightEntry] = list(_rig.lights.values())
    for entry in _rig.pool:
        entries.append(entry)
    for entry in _rig.sector_lights:
        entries.append(entry)
    return entries


def apply_lights() -> None:
    """Re-apply the light gain to every light and the sun."""
    for entry in every_light():
        if valid(entry.actor):
            LightComponent.SetIntensity(entry.comp, entry.units * UNIT * entry_gain(entry))
    if valid(_rig.sun):
        LightComponent.SetIntensity(as_(LightComponent, _rig.sun.LightComponent), SUN_LUX * light_gain())


def apply_exposure() -> None:
    """Exposure compensation (EV) through an unbound post process volume spawned with the lit rig.

    Doom runs with eye adaptation off (`r.EyeAdaptationQuality 0`), which ignores the bias: the lit rig
    turns it on but pins the brightness range to 1, so the exposure stays fixed plus the chosen bias.
    """
    volume = _rig.exposure
    if not valid(volume):
        return
    # A Blueprint sets a post process member's override flag with the member (Python sets both).
    settings = as_(PostProcessSettings, volume.Settings)
    settings.AutoExposureMinBrightness = 1.0
    settings.AutoExposureMaxBrightness = 1.0
    settings.AutoExposureBias = slider_value("exposure")
    volume.Settings = settings


def apply_slider(mode: LevelRuntime, key: str) -> None:
    if key == "world":
        apply_world(mode)
    elif key == "lights":
        apply_lights()
    else:
        apply_exposure()


def adjust(mode: LevelRuntime, key: str, delta: int) -> None:
    """Move a slider by `delta` steps (clamped) and apply it live."""
    count = slider_position(key)[1]
    _levels[key] = max(0, min(count - 1, _levels[key] + delta))
    apply_slider(mode, key)


def reset(mode: LevelRuntime, key: str = "") -> None:
    """Back to neutral: one slider, or all of them ("" for all: Python's None)."""
    for slider in SLIDERS:
        if key in ("", slider.key):
            _levels[slider.key] = slider.neutral
            apply_slider(mode, slider.key)


# Light intensities below are in "units": one unit is UNIT candelas, so the whole rig scales together.
UNIT: Global[float] = 4.0
SUN_LUX = 3.0
SKY_INTENSITY = 1.0
INDIRECT = 3.0  # how much more than physical the lights bounce
SECTOR_PEAK = 6.0  # units of a flickering light sector at light level 255
MAX_SECTOR_LIGHTS = 24
DISTANCE = 4500.0  # lights further than this from the player (cm) are switched off
SWEEP = 0.25  # seconds between visibility sweeps

WHITE: LinearColor = KismetMathLibrary.MakeColor(1.0, 1.0, 1.0, 1.0)
# thing type -> colour, intensity in units, attenuation radius in cm, flicker 0..1
THING_LIGHTS: dict[int, ThingLight] = {
    2028: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.93, 0.78, 1.0), 6.0, 900.0, 0.0),  # floor lamp
    34: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.72, 0.38, 1.0), 1.0, 300.0, 0.5),  # candle
    35: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.72, 0.38, 1.0), 2.5, 500.0, 0.4),  # candelabra
    44: ThingLight(KismetMathLibrary.MakeColor(0.35, 0.5, 1.0, 1.0), 4.0, 750.0, 0.3),  # tall blue torch
    45: ThingLight(KismetMathLibrary.MakeColor(0.3, 1.0, 0.35, 1.0), 4.0, 750.0, 0.3),  # tall green torch
    46: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.3, 0.2, 1.0), 4.0, 750.0, 0.3),  # tall red torch
    55: ThingLight(KismetMathLibrary.MakeColor(0.35, 0.5, 1.0, 1.0), 3.0, 600.0, 0.3),  # short blue torch
    56: ThingLight(KismetMathLibrary.MakeColor(0.3, 1.0, 0.35, 1.0), 3.0, 600.0, 0.3),  # short green torch
    57: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.3, 0.2, 1.0), 3.0, 600.0, 0.3),  # short red torch
    70: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.55, 0.2, 1.0), 5.0, 800.0, 0.5),  # burning barrel
    42: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.5, 0.2, 1.0), 2.5, 450.0, 0.5),  # floating skulls
    41: ThingLight(KismetMathLibrary.MakeColor(0.3, 1.0, 0.8, 1.0), 1.5, 350.0, 0.2),  # evil eye
    2013: ThingLight(KismetMathLibrary.MakeColor(0.3, 0.5, 1.0, 1.0), 1.5, 300.0, 0.2),  # soulsphere
    2022: ThingLight(KismetMathLibrary.MakeColor(0.4, 1.0, 0.4, 1.0), 1.5, 300.0, 0.2),  # invulnerability
    2025: ThingLight(KismetMathLibrary.MakeColor(0.4, 1.0, 0.4, 1.0), 0.8, 250.0, 0.0),  # radiation suit
    2045: ThingLight(KismetMathLibrary.MakeColor(0.8, 0.8, 1.0, 1.0), 0.8, 250.0, 0.0),  # light amplification visor
    5: ThingLight(KismetMathLibrary.MakeColor(0.3, 0.4, 1.0, 1.0), 0.8, 250.0, 0.0),  # blue keycard
    6: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.9, 0.3, 1.0), 0.8, 250.0, 0.0),  # yellow keycard
    13: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.3, 0.2, 1.0), 0.8, 250.0, 0.0),  # red keycard
    38: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.3, 0.2, 1.0), 0.8, 250.0, 0.0),  # skull keys
    39: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.9, 0.3, 1.0), 0.8, 250.0, 0.0),
    40: ThingLight(KismetMathLibrary.MakeColor(0.3, 0.4, 1.0, 1.0), 0.8, 250.0, 0.0),
    3006: ThingLight(KismetMathLibrary.MakeColor(1.0, 0.55, 0.2, 1.0), 1.5, 350.0, 0.5),  # lost soul
}
# explosive barrel: dim green
BARREL: ThingLight = ThingLight(KismetMathLibrary.MakeColor(0.25, 1.0, 0.3, 1.0), 0.9, 260.0, 0.15)
# projectile sprite prefix -> colour, intensity, radius; explosions get brighter and fade out
PROJECTILE_LIGHTS: dict[str, ProjectileLight] = {
    "BAL1": ProjectileLight(KismetMathLibrary.MakeColor(1.0, 0.5, 0.15, 1.0), 4.0, 600.0),  # imp fireball
    "BAL2": ProjectileLight(KismetMathLibrary.MakeColor(0.5, 0.5, 1.0, 1.0), 4.0, 600.0),  # cacodemon ball
    "BAL7": ProjectileLight(KismetMathLibrary.MakeColor(0.3, 1.0, 0.3, 1.0), 5.0, 650.0),  # baron fireball
    "MISL": ProjectileLight(KismetMathLibrary.MakeColor(1.0, 0.65, 0.25, 1.0), 6.0, 700.0),  # rocket
    "PLSS": ProjectileLight(KismetMathLibrary.MakeColor(0.3, 0.5, 1.0, 1.0), 4.0, 550.0),  # plasma
    "PLSE": ProjectileLight(KismetMathLibrary.MakeColor(0.3, 0.5, 1.0, 1.0), 6.0, 700.0),
    "BFS1": ProjectileLight(KismetMathLibrary.MakeColor(0.3, 1.0, 0.3, 1.0), 8.0, 900.0),  # BFG ball
    "BFE1": ProjectileLight(KismetMathLibrary.MakeColor(0.4, 1.0, 0.4, 1.0), 12.0, 1100.0),
    "BFE2": ProjectileLight(KismetMathLibrary.MakeColor(0.4, 1.0, 0.4, 1.0), 12.0, 1100.0),
}
EXPLOSION_PREFIXES: list[str] = ["PLSE", "BFE1", "BFE2"]
MUZZLE: dict[str, MuzzleLight] = {  # weapon -> colour, units, radius, seconds
    "pistol": MuzzleLight(KismetMathLibrary.MakeColor(1.0, 0.8, 0.5, 1.0), 5.0, 650.0, 0.08),
    "shotgun": MuzzleLight(KismetMathLibrary.MakeColor(1.0, 0.75, 0.45, 1.0), 8.0, 800.0, 0.1),
    "chaingun": MuzzleLight(KismetMathLibrary.MakeColor(1.0, 0.8, 0.5, 1.0), 5.0, 650.0, 0.07),
    "rocket": MuzzleLight(KismetMathLibrary.MakeColor(1.0, 0.6, 0.25, 1.0), 6.0, 700.0, 0.12),
    "plasma": MuzzleLight(KismetMathLibrary.MakeColor(0.3, 0.5, 1.0, 1.0), 5.0, 650.0, 0.08),
    "bfg": MuzzleLight(KismetMathLibrary.MakeColor(0.3, 1.0, 0.3, 1.0), 9.0, 900.0, 0.25),
}
SECTOR_FLICKER: list[int] = [1, 2, 3, 8, 12, 13, 17]  # sector specials that blink or flicker the light


def hash_noise(seed: float) -> float:
    return abs(math.sin(seed * 12.9898) * 43758.5453) % 1.0


# Everything this mode spawns (Python's `Rig` instance): made new at every level start and teardown.
_rig: Global[LightRig] = LightRig(outer=GameplayStatics.GetGameInstance())


def shifted(location: Vector, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> Vector:
    return KismetMathLibrary.MakeVector(location.x + dx, location.y + dy, location.z + dz)


def make_light(location: Vector, color: LinearColor, units: float, radius: float) -> LightEntry:
    actor = cast(PointLight, spawn(PointLight, location))
    comp = as_(PointLightComponent, actor.PointLightComponent)
    SceneComponent.SetMobility(comp, EComponentMobility.Movable)
    LocalLightComponent.SetIntensityUnits(comp, ELightUnits.Candelas)
    LocalLightComponent.SetAttenuationRadius(comp, radius)
    LightComponent.SetLightColor(comp, color, True)
    PointLightComponent.SetSourceRadius(comp, 8.0)
    LightComponentBase.SetCastShadows(comp, True)
    LightComponent.SetIndirectLightingIntensity(comp, INDIRECT)
    LightComponent.SetIntensity(comp, units * UNIT * light_gain())
    entry = LightEntry(outer=_rig)
    entry.actor = actor
    entry.comp = comp
    entry.units = units
    entry.base = units
    entry.flicker = 0.0
    entry.on = True
    return entry


def entry_gain(entry: LightEntry) -> float:
    """Panel lights follow WORLD BRIGHTNESS like the glow they back up, the other lights LIGHT INTENSITY."""
    return world_gain() if entry.glow else light_gain()


def set_units(entry: LightEntry, units: float) -> None:
    entry.units = units
    LightComponent.SetIntensity(entry.comp, units * UNIT * entry_gain(entry))


def rescale(unit: float) -> None:
    """Change UNIT live (calibration sweeps): every light is re-applied."""
    UNIT = unit
    for entry in every_light():
        if valid(entry.actor):
            LightComponent.SetIntensity(entry.comp, entry.units * UNIT * entry_gain(entry))


def apply_cvars(on: bool) -> None:
    """Lumen on (the startup values) or off (method 0: unlit mode does not pay for Lumen)."""
    if not supported():
        return
    for name in RUNTIME_METHOD_CVARS:
        value = _startup.get(name, 1) if on else 0
        KismetSystemLibrary.ExecuteConsoleCommand(Command=f"{name} {value}")
    if on:
        for command in RUNTIME_CVARS:
            KismetSystemLibrary.ExecuteConsoleCommand(Command=command)


def start(mode: LevelRuntime) -> None:
    """Level start on this machine: screen settings, then Lumen tuning (lit) or off (classic look).

    Local and cosmetic, so every machine that shows the level runs it once: the game mode on the server
    (or the standalone game), the replicated game state on a client. Never both on one machine.
    """
    for command in DISPLAY_CVARS:
        KismetSystemLibrary.ExecuteConsoleCommand(Command=command)
    apply_cvars(active())
    _rig = LightRig(outer=GameplayStatics.GetGameInstance())  # new game mode: drop references to the previous world's actors


def teardown() -> None:
    """Destroy every light this mode spawned (the classic look has none)."""
    for entry in every_light():
        if valid(entry.actor):
            Actor.K2_DestroyActor(entry.actor)
    if _rig.exposure is not None:
        KismetSystemLibrary.ExecuteConsoleCommand(Command="r.EyeAdaptationQuality 0")  # Doom's fixed exposure
    if valid(_rig.sun):
        Actor.K2_DestroyActor(_rig.sun)
    if valid(_rig.sky):
        Actor.K2_DestroyActor(_rig.sky)
    if valid(_rig.exposure):
        Actor.K2_DestroyActor(_rig.exposure)
    _rig = LightRig(outer=GameplayStatics.GetGameInstance())


def swap_materials(mode: LevelRuntime) -> None:
    """Re-create every world and sprite material for the current mode and put it on whatever shows it.

    Same creation paths as a level build (`mode.material`, `common.sprite_material`), so the per-section
    parameters (texture, masked, sector) and the fuzz/sky special cases are kept; sections already carry
    normals when the machine supports the lit mode. Python keys the old instances by `id`; the instances
    themselves are the keys here.
    """
    current: dict[str, MaterialInstanceDynamic] = {}
    textures: dict[str, Texture] = {}
    for cache_key, material in mode.materials.items():
        current[cache_key] = material
        textures[cache_key] = MaterialInstanceDynamic.K2_GetTextureParameterValue(material, "DoomTexture")
    mode.materials.clear()
    mode.animated_materials.clear()
    swapped: dict[MaterialInstanceDynamic, MaterialInstanceDynamic] = {}
    by_name: dict[str, MaterialInstanceDynamic] = {}
    for cache_key, material in current.items():
        parts = cache_key.split("|")
        texture = textures[cache_key]
        if len(parts) == 2 or (len(parts) == 5 and parts[4] == str(True)):
            mode.materials[cache_key] = material  # fuzz and sky: the same material in both modes
            continue
        new: MaterialInstanceDynamic = None
        if len(parts) == 4:
            if parts[3] == str(True):
                mode.materials[cache_key] = material
                continue
            new = sprite_material(mode, parts[0], parts[2] == str(True), False)
        else:
            new = mode.material(parts[0], parts[1] == str(True), int(parts[2]), parts[3] == str(True), False)
        if texture is not None:
            MaterialInstanceDynamic.SetTextureParameterValue(new, "DoomTexture", texture)
        swapped[material] = new
        by_name[KismetSystemLibrary.GetObjectName(material)] = new
    for face in mode.wall_faces:
        face.material = swapped.get(face.material, face.material)
    for scroll_key in mode.scroll_materials.keys():
        scroll = mode.scroll_materials[scroll_key]
        scroll.material = swapped.get(scroll.material, scroll.material)
        mode.scroll_materials[scroll_key] = scroll
    for line_index in mode.button_materials.keys():
        buttons = mode.button_materials[line_index]
        for i, button in enumerate(buttons.items):
            button.material = swapped.get(button.material, button.material)
            buttons.items[i] = button
        mode.button_materials[line_index] = buttons
    for actor in mode.geometry:
        if not valid(actor):
            continue
        mesh = cast(DoomGeometry, actor).mesh
        for index in range(PrimitiveComponent.GetNumMaterials(mesh)):
            slot = PrimitiveComponent.GetMaterial(mesh, index)
            if slot is not None and KismetSystemLibrary.GetObjectName(slot) in by_name:
                PrimitiveComponent.SetMaterial(mesh, index, by_name[KismetSystemLibrary.GetObjectName(slot)])
    for obj in mode.things():
        billboard = billboard_of(obj)  # Python's getattr(obj, "billboard", None)
        if billboard is None or not valid(obj):
            continue
        # Python rebuilds each sprite element with the new material; a billboard's material slots are its
        # elements' materials, so the slots are set here (the sizes stay as they are).
        for index in range(PrimitiveComponent.GetNumMaterials(billboard)):
            slot = PrimitiveComponent.GetMaterial(billboard, index)
            if slot is not None and KismetSystemLibrary.GetObjectName(slot) in by_name:
                PrimitiveComponent.SetMaterial(billboard, index, by_name[KismetSystemLibrary.GetObjectName(slot)])
    mode.animation_frame = -1  # animated textures re-apply on the next tick


def billboard_of(obj: Actor) -> MaterialBillboardComponent:
    """Python's `getattr(obj, "billboard", None)`: the items', effects', projectiles' and barrels' billboard (a
    monster's is its `sprite`, which Python does not swap either)."""
    sprite = cast(DoomSprite, obj)
    if sprite is not None:
        return sprite.billboard
    barrel = cast(DoomBarrel, obj)
    if barrel is not None:
        return barrel.billboard
    return None


def set_enabled(mode: LevelRuntime, on: bool) -> bool:
    """Switch the lit mode on or off in the running level; False when the machine cannot do it."""
    if on and not supported():
        KismetSystemLibrary.PrintString(
            InString="Doom: lit mode needs " + "; ".join(missing_settings()), bPrintToScreen=False
        )
        return False
    if active() == on:
        return True
    _lit = on
    apply_cvars(on)
    teardown()  # lights, sun and sky light go; the lit mode's tick rebuilds them for the level
    swap_materials(mode)
    return True


def toggle(mode: LevelRuntime) -> bool:
    return set_enabled(mode, not active())


def build_level(mode: LevelRuntime) -> None:
    """Sun, sky light and the flickering sector lights for the loaded map (called on a map change)."""
    for entry in every_light():
        if valid(entry.actor):
            Actor.K2_DestroyActor(entry.actor)
    _rig.lights.clear()
    _rig.seen.clear()
    _rig.pool.clear()
    _rig.sector_lights.clear()
    _rig.level = mode.data
    if not valid(_rig.sun):
        _rig.sun = cast(DirectionalLight, spawn(DirectionalLight, KismetMathLibrary.MakeVector(0.0, 0.0, 4000.0)))
        comp = as_(LightComponent, _rig.sun.LightComponent)
        SceneComponent.SetMobility(comp, EComponentMobility.Movable)
        LightComponent.SetIntensity(comp, SUN_LUX * light_gain())
        LightComponent.SetLightColor(comp, KismetMathLibrary.MakeColor(0.75, 0.82, 1.0, 1.0), True)
        LightComponentBase.SetCastShadows(comp, True)
        LightComponent.SetIndirectLightingIntensity(comp, INDIRECT)
        Actor.K2_SetActorRotation(_rig.sun, KismetMathLibrary.MakeRotator(0.0, -48.0, 35.0), False)
    if not valid(_rig.exposure):
        _rig.exposure = cast(PostProcessVolume, spawn(PostProcessVolume, KismetMathLibrary.MakeVector(0.0, 0.0, 0.0)))
        _rig.exposure.bUnbound = True
        apply_exposure()
        KismetSystemLibrary.ExecuteConsoleCommand(Command="r.EyeAdaptationQuality 2")
    if not valid(_rig.sky):
        _rig.sky = cast(DoomSkyLight, spawn(DoomSkyLight, KismetMathLibrary.MakeVector(0.0, 0.0, 4000.0)))
        sky_comp = _rig.sky.light
        SceneComponent.SetMobility(sky_comp, EComponentMobility.Movable)
        SkyLightComponent.SetRealTimeCapture(sky_comp, False)  # real-time capture wants an atmosphere or a sky mesh
        # Python sets the sky distance threshold here (15000: the sky sphere, 24000 cm away, is what it
        # captures); a Blueprint cannot write it, DoomSkyLight's component has it.
        SkyLightComponent.SetIntensity(sky_comp, SKY_INTENSITY)
        _rig.recapture = [30, 150]
    # Flickering light sectors drive a point light under their ceiling.
    area: dict[int, float] = {}
    centre: dict[int, Vector2D] = {}
    for polygon in mode.data.polygons:
        index = polygon.sector
        points = polygon.points
        if mode.data.sectors[index].special not in SECTOR_FLICKER:
            continue
        count = len(points)
        twice = 0.0
        sum_x = 0.0
        sum_y = 0.0
        for i in range(count):
            twice += points[i].x * points[(i + 1) % count].y - points[(i + 1) % count].x * points[i].y
            sum_x += points[i].x
            sum_y += points[i].y
        weight = abs(twice) / 2
        acc = centre.get(index, KismetMathLibrary.MakeVector2D(0.0, 0.0))
        centre[index] = KismetMathLibrary.MakeVector2D(acc.x + weight * sum_x / count, acc.y + weight * sum_y / count)
        area[index] = area.get(index, 0.0) + weight
    # Python's sorted(area, key=lambda s: -area[s]): the largest first, the first seen first among equals.
    order: list[int] = []
    for index in area.keys():
        at = len(order)
        while at > 0 and area[order[at - 1]] < area[index]:
            at -= 1
        order.insert(at, index)
    for index in order[:MAX_SECTOR_LIGHTS]:
        sector = mode.data.sectors[index]
        x = centre[index].x / area[index]
        y = centre[index].y / area[index]
        z = sector.floor + 96 if sector.ceiling_tex == "F_SKY1" else sector.ceiling - 12
        radius = max(500.0, min(1500.0, math.sqrt(area[index]) * SCALE * 1.4))
        entry = make_light(vec(x, y, z), KismetMathLibrary.MakeColor(1.0, 0.95, 0.85, 1.0), 0.0, radius)
        entry.special = sector.special
        entry.seed = index * 1.37
        entry.peak = SECTOR_PEAK * sector.light / 255
        _rig.sector_lights.append(entry)
    for entry in panel_lights(mode):
        _rig.sector_lights.append(entry)


MAX_PANEL_LIGHTS = 48
PANEL_SPACING = 160.0  # map units: at most one light per panel texture within this distance


def panel_colour(key: str) -> tuple[LinearColor, bool]:
    """Mean colour of the glowing pixels of a texture (its brightest channel scaled to 1); found false (Python's
    None) when it has none.

    Python measures the texture's PNG here (the same score and smoothstep as the material) and caches it per
    texture. A Blueprint cannot read a PNG: tools/bake.py measures it the same way and the manifest keeps it.
    """
    return dataset.manifest().panel_colours.find(key)


def panel_lights(mode: LevelRuntime) -> list[LightEntry]:
    """A small coloured light in front of each switch and big screen wall (the emissive bounce is faint)."""
    entries: list[LightEntry] = []
    if GLOW_MIX <= 0:
        return entries
    data = mode.data
    found: list[PanelSpot] = []
    for line in data.lines:
        a = data.vertices[line.a]
        b = data.vertices[line.b]
        length = math.hypot(b.x - a.x, b.y - a.y)
        for right_side in [True, False]:
            side_index = line.right if right_side else line.left
            if side_index == 65535:
                continue
            side = data.sides[side_index]
            for key in [side.middle, side.upper, side.lower]:
                spec, glowing = glow_class(key)
                if not glowing or spec.name[:6] not in ("switch", "screen"):
                    continue
                colour, known = panel_colour(key)
                if not known or (spec.name[:6] == "screen" and length < 96):
                    continue
                sign = 1.0 if right_side else -1.0
                nx = sign * (b.y - a.y) / length
                ny = -sign * (b.x - a.x) / length
                sector = data.sectors[side.sector]
                units = 0.7 if spec.name[:6] == "switch" else 1.2 + 1.8 * min(length, 512.0) / 512.0
                x = (a.x + b.x) / 2 + nx * 40
                y = (a.y + b.y) / 2 + ny * 40
                found.append(PanelSpot(units, x, y, sector.floor + 56.0, colour, 300.0 if units == 0.7 else 450.0))
    # Python's found.sort(key=lambda f: -f[0]): stable, the strongest first.
    ordered: list[PanelSpot] = []
    for item in found:
        at = len(ordered)
        while at > 0 and ordered[at - 1].units < item.units:
            at -= 1
        ordered.insert(at, item)
    chosen: list[PanelSpot] = []
    for item in ordered:
        if len(chosen) >= MAX_PANEL_LIGHTS:
            break
        apart = True
        for other in chosen:
            if math.hypot(item.x - other.x, item.y - other.y) <= PANEL_SPACING:
                apart = False
        if apart:
            chosen.append(item)
    for item in chosen:
        entry = make_light(vec(item.x, item.y, item.z), item.colour, item.units, item.radius)
        entry.static = True
        entry.glow = True
        set_units(entry, item.units)
        entries.append(entry)
    return entries


def sector_factor(special: int, t: float, seed: float) -> float:
    """Brightness 0..1 of a Doom light special at time t (an approximation of the original timings)."""
    if special == 1:  # random flicker
        return 1.0 if hash_noise(math.floor(t * 12) + seed) > 0.35 else 0.15
    if special in (2, 12):  # blink every half second
        return 0.12 if (t + seed) % 0.5 < 0.12 else 1.0
    if special in (3, 13):  # blink every second
        return 0.12 if (t + seed) % 1.0 < 0.12 else 1.0
    if special == 8:  # glow
        return 0.55 + 0.45 * math.sin((t + seed) * math.tau / 2.4)
    return 0.55 + 0.45 * hash_noise(math.floor(t * 10) + seed)  # 17: fire flicker


def thing_spec(obj: Actor) -> tuple[ThingLight, bool]:
    """A thing's light; found false (Python's None) for a thing without one."""
    if isinstance(obj, DoomBarrel):
        return BARREL, True
    sprite = cast(DoomSprite, obj)
    # Python compares the exact class name: a projectile or an effect is not a DoomSprite there.
    if sprite is not None and not isinstance(obj, DoomProjectile) and not isinstance(obj, DoomEffect) \
            and sprite.kind in THING_LIGHTS:
        return THING_LIGHTS[sprite.kind], True
    demon = cast(DoomDemon, obj)
    if demon is not None and demon.type_id == 3006:
        return THING_LIGHTS[3006], True
    return ThingLight(), False


def acquire() -> LightEntry:
    for entry in _rig.pool:
        if not entry.busy:
            return entry
    entry = make_light(KismetMathLibrary.MakeVector(0.0, 0.0, -100000.0), WHITE, 0.0, 600.0)
    entry.busy = False
    _rig.pool.append(entry)
    return entry


def flash(location: Vector, color: LinearColor, units: float, radius: float, seconds: float) -> None:
    """A short-lived light that fades out: muzzle flashes."""
    entry = acquire()
    entry.busy = True
    entry.ttl = seconds
    entry.life = seconds
    entry.peak = units
    LightComponent.SetLightColor(entry.comp, color, True)
    LocalLightComponent.SetAttenuationRadius(entry.comp, radius)
    Actor.K2_SetActorLocation(entry.actor, location, False, True)
    Actor.SetActorHiddenInGame(entry.actor, False)
    set_units(entry, units)


def muzzle(mode: LevelRuntime, weapon: str, start: Vector, direction: Vector) -> None:
    """The player fires: a light just in front of the muzzle."""
    spec, known = MUZZLE.find(weapon)
    if known:
        flash(shifted(start, direction.x * 70, direction.y * 70, direction.z * 70), spec.colour, spec.units,
              spec.radius, spec.seconds)


def tick(mode: LevelRuntime, dt: float) -> None:
    rig = _rig
    if rig.level != mode.data:
        build_level(mode)
    rig.clock += dt
    rig.frame += 1
    if rig.frame in rig.recapture and valid(rig.sky):
        SkyLightComponent.RecaptureSky(rig.sky.light)  # the dome's shader may not be ready the first time
    player = player_now()
    eye = Actor.K2_GetActorLocation(player) if player is not None else KismetMathLibrary.MakeVector(0.0, 0.0, 0.0)
    # Give new things (items, barrels, projectiles) a light.
    for obj in mode.things():
        if obj in rig.lights:
            continue
        projectile = cast(DoomProjectile, obj)
        if projectile is not None:  # Python's DoomFireball is never spawned by the game, and is not ported
            spec, known = PROJECTILE_LIGHTS.find(projectile.key[:4])
            if known and valid(obj):
                entry = make_light(Actor.K2_GetActorLocation(obj), spec.colour, spec.units, spec.radius)
                entry.owner = obj
                entry.kind = "projectile"
                entry.spec = spec
                entry.offset = 0.0
                rig.lights[obj] = entry
            continue
        if obj in rig.seen:
            continue
        rig.seen.add(obj)
        thing, has_light = thing_spec(obj)
        if has_light and valid(obj):
            kind = "DoomBarrel" if isinstance(obj, DoomBarrel) else "DoomDemon" if isinstance(obj, DoomDemon) else "DoomSprite"
            offset = (24 if kind == "DoomBarrel" else 30) * SCALE
            entry = make_light(shifted(Actor.K2_GetActorLocation(obj), 0.0, 0.0, offset), thing.colour, thing.units,
                               thing.radius)
            rig.serial += 1
            entry.owner = obj
            entry.kind = kind
            entry.flicker = thing.flicker
            entry.offset = offset
            entry.seed = hash_noise(rig.serial % 9973) * 100  # Python: hash_noise(id(obj) % 9973)
            rig.lights[obj] = entry
    # Update the lights that follow things.
    dead: list[Actor] = []
    for owner, entry in rig.lights.items():
        if not valid(owner) or not valid(entry.actor):
            dead.append(owner)
            continue
        kind = entry.kind
        if kind == "projectile":
            projectile = cast(DoomProjectile, owner)
            key = projectile.key
            spec = PROJECTILE_LIGHTS.get(key[:4], entry.spec)
            units = spec.units
            if projectile.stage == "explosion" or key[:4] in EXPLOSION_PREFIXES:
                units = 2.5 * spec.units * max(0.0, 1.0 - projectile.age / 0.45)
                LocalLightComponent.SetAttenuationRadius(entry.comp, spec.radius * 1.5)
            LightComponent.SetLightColor(entry.comp, spec.colour, True)
            Actor.K2_SetActorLocation(entry.actor, Actor.K2_GetActorLocation(owner), False, True)
            set_units(entry, units)
        elif kind == "DoomBarrel" and cast(DoomBarrel, owner).exploded:
            fade = max(0.0, 1.0 - cast(DoomBarrel, owner).clock / 0.9)
            LightComponent.SetLightColor(entry.comp, KismetMathLibrary.MakeColor(1.0, 0.6, 0.25, 1.0), True)
            LocalLightComponent.SetAttenuationRadius(entry.comp, 1100.0)
            set_units(entry, 14.0 * fade)
        elif kind == "DoomSprite" and cast(DoomSprite, owner).taken:  # Python's getattr(owner, "taken", False)
            dead.append(owner)
        else:
            if kind == "DoomDemon":
                Actor.K2_SetActorLocation(
                    entry.actor, shifted(Actor.K2_GetActorLocation(owner), 0.0, 0.0, entry.offset), False, True
                )
            if entry.flicker and rig.frame % 3 == 0:
                wobble = 1.0 - entry.flicker * hash_noise(math.floor(rig.clock * 14) + entry.seed)
                set_units(entry, entry.base * wobble)
    for owner in dead:
        entry = rig.lights[owner]
        rig.lights.pop(owner)
        if valid(entry.actor):
            Actor.K2_DestroyActor(entry.actor)
    for entry in rig.pool:
        if entry.busy:
            entry.ttl -= dt
            if entry.ttl <= 0:
                entry.busy = False
                set_units(entry, 0.0)
                Actor.SetActorHiddenInGame(entry.actor, True)
            else:
                set_units(entry, entry.peak * entry.ttl / entry.life)
    if rig.frame % 2 == 0:
        for entry in rig.sector_lights:
            if entry.static:
                continue
            set_units(entry, entry.peak * sector_factor(entry.special, rig.clock, entry.seed))
    # Switch off lights far from the player.
    rig.sweep -= dt
    if rig.sweep <= 0 and player is not None:
        rig.sweep = SWEEP
        followers: list[LightEntry] = list(rig.lights.values())
        for entry in rig.sector_lights:
            followers.append(entry)
        for entry in followers:
            if not valid(entry.actor):
                continue
            spot = Actor.K2_GetActorLocation(entry.actor)
            far = KismetMathLibrary.Vector_Distance(spot, eye) > DISTANCE
            if far == entry.on:
                entry.on = not far
                Actor.SetActorHiddenInGame(entry.actor, far)
