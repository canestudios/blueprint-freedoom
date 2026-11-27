"""The README's benchmark charts, drawn from a saved report (bench/results/*-shipping.md) as SVG, light and dark.

    python bench/charts.py                                       # the newest report
    python bench/charts.py bench/results/2026-11-24-shipping.md

Writes, in docs/bench, each as -light.svg and -dark.svg:

- frame: one frame of game logic on each Shipping side;
- functions: every function, the Blueprint time over UnrealPy's, by kind of work;
- native: what compiling the game's modules with Cython (UnrealPy Native) gains, by kind of work.
"""

from __future__ import annotations

import math
import re
import statistics
import sys
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "bench"
FONT = 'system-ui, -apple-system, "Segoe UI", Helvetica, Arial, sans-serif'
PY, NATIVE, BP = "UnrealPy", "UnrealPy Native", "Blueprints"

# UnrealPy's two flavors are two steps of one blue (an ordinal pair, Native the stronger); Blueprints recede.
THEMES = {
    "light": dict(
        surface="#fcfcfb", border="rgba(11,11,11,0.10)", primary="#0b0b0b", secondary="#52514e",
        muted="#898781", grid="#e1e0d9", baseline="#c3c2b7", python="#86b6ef", native="#2a78d6",
        blueprint="#898781",
    ),
    "dark": dict(
        surface="#1a1a19", border="rgba(255,255,255,0.10)", primary="#f0efec", secondary="#c3c2b7",
        muted="#898781", grid="#2c2c2a", baseline="#383835", python="#184f95", native="#3987e5",
        blueprint="#898781",
    ),
}

# Shorter names for the report's groups.
GROUPS = {
    "Loops": "Bare loops",
    "Level queries and geometry": "Level queries",
    "Animation and sprites": "Animation and sprites",
    "Scans over the map's lines and things": "Scans over the map",
    "Monster AI and pathfinding": "Monster AI",
    "Calls into the engine": "Calls into the engine",
    "Player state": "Player state",
    "Level setup": "Level setup",
    "Menus, console and saves": "Menus, console, saves",
    "Network game and lit mode": "Network and lit mode",
}


@dataclass
class Bench:
    name: str
    group: str
    times: dict[str, float]  # microseconds per call, by side

    def ratio(self, side: str, over: str) -> float:
        return self.times[side] / self.times[over]


def number(text: str) -> float:
    return float(text.split("(")[0].replace(",", "").strip())


def cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def machine_of(path: Path) -> str:
    """The CPU of the report's Machine line and the engine of its Engine line (compare.py writes both), as the charts'
    note says them: "<CPU>, Unreal Engine 5.8". An older report without them gives "One machine"."""
    cpu, engine = "One machine", ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("- Machine: "):
            cpu = line.removeprefix("- Machine: ").split(" (")[0]
        elif line.startswith("- Engine "):
            engine = ".".join(line.removeprefix("- Engine ").split(".")[:2])
    return f"{cpu}, Unreal Engine {engine}" if engine else cpu


def read_report(path: Path) -> tuple[list[Bench], dict[str, float]]:
    """The functions (their time on each side) and the whole frame's total on each side (ms)."""
    benches: list[Bench] = []
    frame: dict[str, float] = {}
    section = group = ""
    columns: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        elif line.startswith("### "):
            group = line[4:].strip()
        elif line.startswith("| Function |") or line.startswith("| Part |"):
            unit = " (us)" if line.startswith("| Function |") else " (ms)"
            columns = {c[: -len(unit)]: i for i, c in enumerate(cells(line)) if c.endswith(unit)}
        elif line.startswith("| `") and section == "Function by function":
            row = cells(line)
            name = re.match(r"`([^`]+)`", row[0]).group(1)
            benches.append(Bench(name, group, {side: number(row[i]) for side, i in columns.items()}))
        elif line.startswith("| **total**") and section == "Whole frames":
            row = cells(line)
            frame = {side: number(row[i]) for side, i in columns.items()}
    missing = {PY, NATIVE, BP} - set(frame)
    if not benches or missing:
        raise SystemExit(f"{path}: no function table, or no frame total for {sorted(missing)}")
    return benches, frame


def ms_text(ms: float) -> str:
    """Milliseconds to two decimals, halves rounded up (0.815 is 0.82)."""
    return f"{Decimal(str(ms)).quantize(Decimal('0.01'), ROUND_HALF_UP)} ms"


def times(ratio: float) -> str:
    if ratio >= 10:
        return f"{ratio:.0f}×"
    if ratio >= 1:
        return f"{ratio:.1f}×"
    return f"{ratio:.2f}×"


def text(x: float, y: float, body: str, size: int, fill: str, anchor: str = "start", weight: int = 400) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"'
        f' font-weight="{weight}">{escape(body)}</text>'
    )


def bar(x: float, y: float, width: float, height: float, fill: str) -> str:
    """A bar that grows right from x: square at the baseline, 4px round at its end."""
    r = min(4.0, width / 2)
    return (
        f'<path d="M{x:.1f},{y:.1f} H{x + width - r:.1f} Q{x + width:.1f},{y:.1f} {x + width:.1f},{y + r:.1f}'
        f" V{y + height - r:.1f} Q{x + width:.1f},{y + height:.1f} {x + width - r:.1f},{y + height:.1f}"
        f' H{x:.1f} Z" fill="{fill}"/>'
    )


def svg(width: int, height: int, theme: dict[str, str], title: str, desc: str, body: list[str]) -> str:
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"'
            f' viewBox="0 0 {width} {height}" role="img" font-family=\'{FONT}\'>',
            f"<title>{escape(title)}</title>",
            f"<desc>{escape(desc)}</desc>",
            f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12" fill="{theme["surface"]}"'
            f' stroke="{theme["border"]}"/>',
            *body,
            "</svg>",
            "",
        ]
    )


def header(body: list[str], theme: dict[str, str], title: str, lines: list[str], left: int = 28) -> None:
    body.append(text(left, 44, title, 19, theme["primary"], weight=600))
    for i, line in enumerate(lines):
        body.append(text(left, 68 + 20 * i, line, 14, theme["secondary"]))


def frame_chart(frame: dict[str, float], theme: dict[str, str], machine: str) -> str:
    width, left, plot = 800, 28, 250
    step = 0.25
    top_ms = math.ceil(max(frame[side] for side in (PY, NATIVE, BP)) / step) * step
    scale = 340 / top_ms
    rows = [
        (NATIVE, "game modules compiled with Cython", theme["native"]),
        (PY, "game modules as bytecode (the default)", theme["python"]),
        (BP, "the same game in Blueprints", theme["blueprint"]),
    ]
    faster = frame[BP] / frame[PY]
    title = f"UnrealPy runs the game's logic {faster:.1f}× faster than Blueprints"
    body: list[str] = []
    header(body, theme, title, [
        "One frame of game logic with 29 monsters hunting, in milliseconds: shorter is faster.",
        "Shipping builds of both games; the same functions on every side, ending in the same state.",
    ])
    ticks = [round(i * step, 2) for i in range(int(round(top_ms / step)) + 1)]
    top, pitch, thick = 120, 52, 24
    axis_y = top + pitch * len(rows) - 8
    for ms in ticks:
        x = plot + ms * scale
        body.append(f'<line x1="{x:.1f}" y1="{top - 8}" x2="{x:.1f}" y2="{axis_y}" stroke="{theme["grid"]}"/>')
        body.append(text(x, axis_y + 18, f"{ms:g} ms" if ms else "0", 12, theme["muted"], "middle"))
    body.append(f'<line x1="{plot}" y1="{top - 8}" x2="{plot}" y2="{axis_y}" stroke="{theme["baseline"]}"/>')
    for i, (name, detail, fill) in enumerate(rows):
        y = top + i * pitch
        ms = frame[name]
        body.append(text(left, y + 11, name, 15, theme["primary"], weight=600))
        body.append(text(left, y + 29, detail, 12, theme["muted"]))
        length = ms * scale
        body.append(f"<g><title>{escape(name)}: {ms:.3f} ms per frame</title>")
        body.append(bar(plot, y, length, thick, fill))
        body.append("</g>")
        label_x = plot + length + 10
        body.append(text(label_x, y + 17, ms_text(ms), 15, theme["primary"], weight=600))
        if name != PY:
            ratio = ms / frame[PY]
            note = f"{1 / ratio:.1f}× faster" if ratio < 1 else f"{ratio:.1f}× slower"
            body.append(text(label_x + 66, y + 17, note, 13, theme["secondary"]))
    note = "Freedoom E1M1, 300 frames at a fixed 30 fps, median of 5 runs; ratios against UnrealPy's defaults."
    body.append(text(left, axis_y + 48, note, 12, theme["muted"]))
    body.append(text(left, axis_y + 66, f"{machine}.", 12, theme["muted"]))
    desc = "; ".join(f"{name}: {ms_text(frame[name])} per frame" for name, _, _ in rows)
    return svg(width, axis_y + 86, theme, title, desc, body)


def place(xs: list[float], radius: float) -> list[float]:
    """Vertical offsets that keep the dots of one row from covering each other."""
    placed: list[tuple[float, float]] = []
    offsets = []
    for x in xs:
        dy = 0.0
        for dy in (0.0, -9.0, 9.0, -18.0, 18.0):
            if all((x - px) ** 2 + (dy - py) ** 2 >= (2 * radius + 2) ** 2 for px, py in placed):
                break
        placed.append((x, dy))
        offsets.append(dy)
    return offsets


def by_group(benches: list[Bench]) -> dict[str, list[Bench]]:
    groups: dict[str, list[Bench]] = {}
    for b in benches:
        groups.setdefault(b.group, []).append(b)
    return groups


def functions_chart(benches: list[Bench], theme: dict[str, str], machine: str) -> str:
    width, left, plot, plot_width = 800, 28, 236, 470
    low, high = -2.0, 5.5  # log2 of the ratio: 0.25x to 45x
    scale = plot_width / (high - low)

    def x_of(ratio: float) -> float:
        return plot + (math.log2(ratio) - low) * scale

    wins = sum(b.ratio(BP, PY) > 1 for b in benches)
    native_wins = sum(b.ratio(BP, NATIVE) > 1 for b in benches)
    title = f"UnrealPy is faster in {wins} of the {len(benches)} functions ({native_wins} with Native)"
    body: list[str] = []
    header(body, theme, title, [
        "Each dot is one function of the game: how many times longer it takes as a Blueprint than in",
        "UnrealPy (both Shipping builds, UnrealPy with its defaults). Right of 1×, UnrealPy is faster.",
    ])
    groups = by_group(benches)
    order = sorted(groups, key=lambda g: -statistics.median(b.ratio(BP, PY) for b in groups[g]))
    top, pitch, radius = 150, 46, 5.0
    bottom = top + pitch * (len(order) - 1) + 26
    one = x_of(1.0)
    legend_y = top - 30
    body.append(f'<circle cx="{one - 12}" cy="{legend_y - 4}" r="{radius}" fill="{theme["blueprint"]}"/>')
    body.append(text(one - 22, legend_y, "Blueprints faster", 13, theme["secondary"], "end"))
    body.append(f'<circle cx="{one + 12}" cy="{legend_y - 4}" r="{radius}" fill="{theme["native"]}"/>')
    body.append(text(one + 22, legend_y, "UnrealPy faster", 13, theme["secondary"]))
    for exp in range(-2, 6):
        x = x_of(2.0**exp)
        stroke = theme["baseline"] if exp == 0 else theme["grid"]
        body.append(f'<line x1="{x:.1f}" y1="{top - 18}" x2="{x:.1f}" y2="{bottom}" stroke="{stroke}"/>')
        label = {-2: "¼×", -1: "½×"}.get(exp, f"{2**exp}×")
        body.append(text(x, bottom + 18, label, 12, theme["muted"], "middle"))
    body.append(text(plot + plot_width / 2, bottom + 40, "Blueprint time ÷ UnrealPy time (log scale)", 12,
                     theme["muted"], "middle"))
    for row, group in enumerate(order):
        y = top + row * pitch
        members = sorted(groups[group], key=lambda b: b.ratio(BP, PY))
        median = statistics.median(b.ratio(BP, PY) for b in members)
        body.append(text(left, y, GROUPS.get(group, group), 14, theme["primary"], weight=600))
        body.append(text(left, y + 17, f"{len(members)} functions, median {times(median)}", 12, theme["muted"]))
        xs = [x_of(b.ratio(BP, PY)) for b in members]
        for b, x, dy in zip(members, xs, place(xs, radius), strict=True):
            fill = theme["native"] if b.ratio(BP, PY) > 1 else theme["blueprint"]
            tip = (f"{b.name} ({GROUPS.get(group, group)}): UnrealPy {b.times[PY]:,.3g} µs, Blueprint "
                   f"{b.times[BP]:,.3g} µs per call, {times(b.ratio(BP, PY))}")
            body.append(
                f'<g><title>{escape(tip)}</title><circle cx="{x:.1f}" cy="{y + 2 + dy:.1f}" r="{radius}"'
                f' fill="{fill}" stroke="{theme["surface"]}" stroke-width="2"/></g>'
            )
        top_bench = members[-1]
        body.append(text(xs[-1] + 11, y + 6, f"{top_bench.name} {times(top_bench.ratio(BP, PY))}", 12,
                         theme["secondary"]))
        if members[0].ratio(BP, PY) < 1 and len(members) > 1:
            body.append(text(xs[0] - 11, y + 6, f"{members[0].name} {times(members[0].ratio(BP, PY))}", 12,
                             theme["secondary"], "end"))
    note = f"Shipping Win64 builds of both games. {machine}."
    body.append(text(left, bottom + 70, note, 12, theme["muted"]))
    desc = "; ".join(f"{b.name}: {times(b.ratio(BP, PY))}" for b in sorted(benches, key=lambda b: -b.ratio(BP, PY)))
    return svg(width, int(bottom + 90), theme, title, desc, body)


def native_chart(benches: list[Bench], frame: dict[str, float], theme: dict[str, str], machine: str) -> str:
    width, left, plot, plot_width = 800, 28, 236, 420
    groups = by_group(benches)
    medians = {g: statistics.median(b.ratio(PY, NATIVE) for b in groups[g]) for g in groups}
    order = sorted(medians, key=lambda g: -medians[g])
    top_x = 2.5
    scale = plot_width / (top_x - 1.0)
    gain = frame[PY] / frame[NATIVE]
    title = f"Native modules make the same Python {gain:.1f}× faster on a whole frame"
    body: list[str] = []
    header(body, theme, title, [
        "UnrealPy compiles the game's modules with Cython, unchanged: how many times faster each kind of",
        "work runs than as bytecode (the median of its functions). Engine work gains least.",
    ])
    top, pitch, thick = 120, 34, 18
    axis_y = top + pitch * len(order) - 8
    for tick in (1.0, 1.5, 2.0, 2.5):
        x = plot + (tick - 1.0) * scale
        stroke = theme["baseline"] if tick == 1.0 else theme["grid"]
        body.append(f'<line x1="{x:.1f}" y1="{top - 8}" x2="{x:.1f}" y2="{axis_y}" stroke="{stroke}"/>')
        body.append(text(x, axis_y + 18, f"{tick:g}×", 12, theme["muted"], "middle"))
    for i, group in enumerate(order):
        y = top + i * pitch
        value = medians[group]
        body.append(text(left, y + 14, GROUPS.get(group, group), 14, theme["primary"], weight=600))
        body.append(f"<g><title>{escape(GROUPS.get(group, group))}: {value:.2f}× faster with Native</title>")
        body.append(bar(plot, y, max(2.0, (value - 1.0) * scale), thick, theme["native"]))
        body.append("</g>")
        body.append(text(plot + (value - 1.0) * scale + 8, y + 14, f"{value:.1f}×", 13, theme["secondary"]))
    body.append(text(plot + plot_width / 2, axis_y + 40, "UnrealPy time ÷ UnrealPy Native time (1× is no gain)",
                     12, theme["muted"], "middle"))
    note = f"Shipping Win64 builds. {machine}."
    body.append(text(left, axis_y + 66, note, 12, theme["muted"]))
    desc = "; ".join(f"{GROUPS.get(g, g)}: {medians[g]:.2f}×" for g in order)
    return svg(width, axis_y + 86, theme, title, desc, body)


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else max((ROOT / "bench" / "results").glob("*-shipping.md"))
    benches, frame = read_report(path)
    machine = machine_of(path)
    OUT.mkdir(parents=True, exist_ok=True)
    for mode, theme in THEMES.items():
        charts = {
            "frame": frame_chart(frame, theme, machine),
            "functions": functions_chart(benches, theme, machine),
            "native": native_chart(benches, frame, theme, machine),
        }
        for name, chart in charts.items():
            (OUT / f"{name}-{mode}.svg").write_text(chart, encoding="utf-8", newline="\n")
    print(f"{path.name}: {len(benches)} functions -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
