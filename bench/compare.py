"""Compare the Python and the Blueprint runs of the micro-benchmarks.

    python bench/compare.py            prints the table and writes Saved/bench/report.md

Times are per call, net of the loop that drives the call (each benchmark names its baseline loop in
bench/benches.json). A checksum that differs means the two implementations disagree: the row is flagged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "Saved" / "bench"


def per_call(result: dict, name: str) -> float:
    return result[name]["seconds"] / result[name]["count"]


def main() -> int:
    spec = json.loads((REPO / "bench" / "benches.json").read_text(encoding="utf-8"))
    python = json.loads((OUT / "python.json").read_text(encoding="utf-8"))
    python = python.get("value", python)
    blueprint = json.loads((OUT / "blueprint.json").read_text(encoding="utf-8"))
    rows = []
    for job in spec["benches"]:
        name, base = job["name"], job["base"]
        if name not in python or name not in blueprint:
            continue
        py, bp = per_call(python, name), per_call(blueprint, name)
        if base:
            py, bp = max(py - per_call(python, base), 1e-12), max(bp - per_call(blueprint, base), 1e-12)
        same = abs(python[name]["checksum"] - blueprint[name]["checksum"]) < 1e-6 * max(
            1.0, abs(python[name]["checksum"]))
        rows.append((name, py * 1e6, bp * 1e6, bp / py, same))
    lines = [
        f"Map {spec['map']}. Python {python.get('_python', '?').split()[0]} "
        f"({'compiled' if python.get('_compiled') else 'interpreted'}), engine {python.get('_engine', '?')}.",
        "",
        "| Function | Python (us) | Blueprint (us) | Blueprint / Python | Same result |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for name, py, bp, ratio, same in rows:
        lines.append(f"| `{name}` | {py:,.3f} | {bp:,.3f} | {ratio:,.1f}x | {'yes' if same else '**NO**'} |")
    text = "\n".join(lines)
    print(text)
    (OUT / "report.md").write_text(text + "\n", encoding="utf-8")
    return 0 if all(row[4] for row in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
