"""The game's random numbers: one small seeded generator, so that a run can be repeated.

The Python game uses the `random` module; the benchmarks replace its functions with this same generator
(bench/python_bench.py), so both games draw the same numbers.
"""

_state: Global[int] = 12345


def seed(value: int) -> None:
    _state = value % 65537


def next_value() -> int:
    """The next 15 bits of a small linear congruential generator (it never leaves 32 bits)."""
    _state = (_state * 75 + 74) % 65537
    return _state % 32768


def random() -> float:
    return next_value() / 32768


def randrange(stop: int) -> int:
    return next_value() % stop


def randint(low: int, high: int) -> int:
    return low + next_value() % (high - low + 1)


def uniform(low: float, high: float) -> float:
    return low + (high - low) * random()
