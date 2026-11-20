from doom.animation import WEAPON_FRAMES
from doom.rules import WEAPONS

# Moving floors: geometry groups are keyed by sector for doors, FLOOR_KEY + sector for floors.
FLOOR_KEY = 100000
CEILING_KEY = 200000
SCALE = 2.0
TIC = 1 / 35


def weapon_frame(weapon: str, elapsed: float) -> str:
    """The weapon's frame `elapsed` seconds into its firing animation (its idle frame after)."""
    t = 0.0
    for frame in WEAPON_FRAMES[weapon].frames:
        t += frame.tics * TIC
        if elapsed < t:
            return frame.key
    return WEAPONS[weapon].idle


def weapon_time(weapon: str) -> float:
    total = 0
    for frame in WEAPON_FRAMES[weapon].frames:
        total += frame.tics
    return total * TIC


def vec(x: float, y: float, z: float = 0.0) -> Vector:
    return KismetMathLibrary.MakeVector(x * SCALE, -y * SCALE, z * SCALE)


def side(o: Vector2D, u: Vector2D, v: Vector2D) -> float:
    return (u.x - o.x) * (v.y - o.y) - (u.y - o.y) * (v.x - o.x)


def segments_cross(p: Vector2D, q: Vector2D, a: Vector2D, b: Vector2D) -> bool:
    return side(p, q, a) * side(p, q, b) < 0 and side(a, b, p) * side(a, b, q) < 0


def xy(actor: Actor) -> tuple[float, float]:
    p = Actor.K2_GetActorLocation(actor)
    return p.x / SCALE, -p.y / SCALE
