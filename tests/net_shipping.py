"""The multiplayer menu's host and join in a Shipping package: two processes of the packaged game.

    python tests/net_shipping.py [--package]

Packages the project in Shipping (as bench/run_cooked.py --shipping, when there is no package or with
`--package`), then starts a host (`-NetCheck=host`) and, three seconds later, a client (`-NetCheck=join`) without a
renderer. `Blueprints/doom/netcheck.py` drives the menu's functions in each and saves what it saw to a save slot,
which this reads back and checks. Exit code 0 when every check passed.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "bench"))
import run_cooked  # noqa: E402

TAG = "NETCHECK "


def slots(build: run_cooked.Build, role: str) -> list[Path]:
    name = Path("BlueprintDoom") / "Saved" / "SaveGames" / f"DoomNetCheck-{role}.sav"
    return [build.stage / "Windows" / name, Path(run_cooked.os.environ.get("LOCALAPPDATA", "")) / name]


def report(build: run_cooked.Build, role: str) -> dict[str, str]:
    found = next((slot for slot in slots(build, role) if slot.exists()), None)
    if found is None:
        return {}
    seen: dict[str, str] = {}
    for line in run_cooked.saved_lines(found, TAG):
        key, _, value = line[len(TAG):].partition(" ")
        if value in ("true", "false"):
            value = value.capitalize()  # a Blueprint writes a bool as "true" or "false"
        seen[key] = value if key != "row" else seen.get("row", "") + value + "|"
    return seen


def main(argv: list[str]) -> int:
    build = run_cooked.Build("Shipping")
    if "--package" in argv or run_cooked.stale(build):
        code = run_cooked.package(build)
        if code != 0:
            return code
    for role in ("host", "join"):
        for slot in slots(build, role):
            slot.unlink(missing_ok=True)
    procs = []
    for role in ("host", "join"):
        command = [str(build.game), "-nullrhi", "-unattended", "-nosplash", "-nopause", f"-NetCheck={role}"]
        procs.append(subprocess.Popen(command, cwd=build.game.parent))
        time.sleep(3)
    for proc in procs:
        try:
            proc.wait(timeout=240)
        except subprocess.TimeoutExpired:
            proc.kill()
    host, join = report(build, "host"), report(build, "join")
    rows = "GAME: DEATHMATCH|EPISODE: 1|MAP: E1M2: Communications Center|MONSTERS: OFF|FRAG LIMIT: 10|"
    checks = [
        ("the multiplayer screen shows the host's choices", host.get("row", "").startswith(rows), host.get("row")),
        ("HOST GAME travels with them in the URL",
         "?listen?match=deathmatch?fraglimit=10?timelimit=0?monsters=0?map=E1M2" in host.get("game_options", ""),
         host.get("game_options")),
        ("the host runs E1M2 as deathmatch, frag limit 10, no monsters",
         (host.get("marker"), host.get("match"), host.get("fraglimit"), host.get("monsters"))
         == ("E1M2", "deathmatch", "10", "False"), host),
        ("a client joins and leaves the host", host.get("client_joined") == "True" and host.get("client_left") == "True",
         host),
        ("the client joined E1M2 as a client and built it",
         (join.get("client"), join.get("players"), join.get("marker"), join.get("match"), join.get("synced"))
         == ("True", "2", "E1M2", "deathmatch", "True"), join),
        ("LEAVE GAME goes back to the title", join.get("back_to_title") == "True", join.get("back_to_title")),
    ]
    for name, ok, detail in checks:
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": {detail}"))
    failed = sum(not ok for _, ok, _ in checks)
    print("all checks passed" if not failed else f"{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
