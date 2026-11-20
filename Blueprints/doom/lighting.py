"""The look of the game. Only the classic flat look is ported so far: the lit (Lumen) mode of the Python
game is not, so `active` and `supported` always answer no."""

from doom import dataset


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
