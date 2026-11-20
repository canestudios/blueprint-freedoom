"""The look of the game. Only the classic flat look is ported so far: the lit (Lumen) mode of the Python
game is not, so `active` and `supported` always answer no. The menu's lighting rows and sliders are here as far
as they are menu logic; what they would change in the lit mode (materials, lights, exposure) is not."""

from doom import dataset
from doom.data import Slider
from doom.level import LevelRuntime


def supported() -> bool:
    """True when the engine and the imported assets allow the lit mode (whatever is currently shown)."""
    return False


def active() -> bool:
    """True when the game runs in the lit (Lumen) mode."""
    return False


def parent_path(name: str, sky: bool = False) -> str:
    """Content path of a base material: its lit variant in lumen mode (the sky is the same unlit M_Sky)."""
    if sky:
        return dataset.CONTENT + "/M_Sky.M_Sky"
    suffix = "Lit" if active() else ""
    return dataset.CONTENT + "/" + name + suffix + "." + name + suffix


# The classic look's screen settings, applied on every machine that shows the level (server and clients).
DISPLAY_CVARS: list[str] = [
    "r.EyeAdaptationQuality 0",  # Doom's fixed exposure: the engine's auto exposure would blow the level out
    "r.AntiAliasingMethod 0",
    "r.MotionBlurQuality 0",
    "r.ScreenPercentage 100",
    "r.DynamicRes.OperationMode 0",
]


def start(mode: LevelRuntime) -> None:
    """Level start on this machine: screen settings, then Lumen tuning (lit) or off (classic look).

    The Lumen part (`apply_cvars`, and the lit mode's lights that `_rig` keeps) does nothing where the lit mode is
    not supported, which is always here.
    """
    for command in DISPLAY_CVARS:
        KismetSystemLibrary.ExecuteConsoleCommand(Command=command)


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


def apply_slider(mode: LevelRuntime, key: str) -> None:
    """Python re-scales the lit materials, lights or exposure here: the lit mode is not ported."""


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


def set_enabled(mode: LevelRuntime, on: bool) -> bool:
    """Switch the lit mode on or off in the running level; False when the machine cannot do it.

    Python logs the engine settings the lit mode misses before it refuses; switching it (cvars, lights,
    materials) is the lit mode's, which is not ported: `supported` is false, so that part never runs.
    """
    if on and not supported():
        return False
    if active() == on:
        return True
    return False  # never reached: switching the lit mode on or off is not ported


def toggle(mode: LevelRuntime) -> bool:
    return set_enabled(mode, not active())
