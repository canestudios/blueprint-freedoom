"""Sprite selection and layout shared by the native Doom renderer and its checks."""

from doom.data import MapData, SpriteView

# The memo of `sprite_view`: the map it was filled for, and stem + rotation -> view.
_views_data: Global[MapData] = None
_views: dict[str, SpriteView] = {}


def sprite_view(data: MapData, stem: str, rotation: int = 0) -> tuple[str, bool]:
    """Resolve packed Doom lumps (A2A8), including their mirrored second view (memoised per sprite set)."""
    if _views_data != data:
        _views_data = data
        _views.clear()
    request = stem + str(rotation)
    if request not in _views:
        key, flipped = find_sprite_view(data, stem, rotation)
        _views[request] = SpriteView(key, flipped)
    view = _views[request]
    return view.key, view.flipped


def find_sprite_view(data: MapData, stem: str, rotation: int) -> tuple[str, bool]:
    if stem + "0" in data.sprites:
        return stem + "0", False
    wanted = str(rotation or 1)
    if stem + wanted in data.sprites:
        return stem + wanted, False
    for key in data.sprites:
        if key[:5] == stem and key[5:6] == wanted:
            return key, False
        if len(key) == 8 and key[:4] == stem[:4] and key[6:8] == stem[4] + wanted:
            return key, True
    return "", False


def view_rotation(x: float, y: float, camera_x: float, camera_y: float, facing: float) -> int:
    angle = math.degrees(math.atan2(camera_y - y, camera_x - x))
    # Angle here is actor -> camera; Doom's renderer uses camera -> actor.
    return math.floor((angle - facing + 22.5) / 45) % 8 + 1


def hud_layout(width: int, height: int) -> tuple[float, float, float]:
    scale = min(width / 320, height / 240)
    return scale, (width - 320 * scale) / 2, height - 32 * scale


def projectile_family(key: str, weapon: str) -> str:
    if weapon != "monster":
        return weapon
    families: dict[str, str] = {"BAL1": "imp", "BAL2": "caco", "BAL7": "baron", "MISL": "rocket"}
    return families.get(key[:4], "imp")
