"""Screenshots of the Blueprint game's screens, in a Play-In-Editor session of an editor that renders offscreen:

    python tools/ue_mcp.py start -RenderOffscreen
    python tests/screens.py [folder]          (default Saved/screens)

The title menu, the setup screen, the game with the status bar and the weapon firing, the automap with IDDT's
things, the console, the invulnerability tint (IDBEHOLDV), the end-of-level
intermission and the end of an episode. Each screen is set up by calling the game's functions (no
key is pressed) and shot with the engine's screenshot of the game viewport, HUD included.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
sys.path.insert(0, str(REPO / "tools"))
from smoke import EPILOGUE, PRELUDE, STEPS  # noqa: E402
from ue_mcp import Client  # noqa: E402

SHOOT = '''
async def shoot(name):
    """The game viewport with its HUD, written to FOLDER/<name>.png."""
    path = FOLDER + "/" + name + ".png"
    if os.path.exists(path):
        os.remove(path)
    unreal.SystemLibrary.execute_console_command(world, f'HighResShot {WIDTH}x{HEIGHT} filename="{path}"')
    for _ in range(200):
        if os.path.exists(path):
            break
        await asyncio.sleep(0.05)
    # The image is written after the frame it shows: the screen stays as it is until the file is complete.
    size = -1
    for _ in range(100):
        await asyncio.sleep(0.1)
        if os.path.exists(path) and os.path.getsize(path) == size and size > 0:
            break
        size = os.path.getsize(path) if os.path.exists(path) else -1
    check("screenshot " + name, os.path.exists(path), path)
'''

SCREENS = '''
import os
put(controller, "automated", True)
put(mode, "testing", True)
await frames(30)
await shoot("01-title")
put(mode, "menu", "setup")
put(mode, "menu_row", 1)
await frames(2)
await shoot("02-setup")
libcall("campaign", "load_level", mode, "E1M1", 3, libcall("campaign", "inventory", call(mode, "primary")), {})
put(mode, "testing", True)
await frames(60)
ps = call(mode, "primary")
put(ps, "god_mode", True)
libcall("console", "execute", mode, "idkfa", controller)
put(mode, "notice_timer", 0.0)
put(ps, "weapon", "shotgun")
put(ps, "cooldown", 0.0)
put(ps, "weapon_action", "")
call(mode, "fire", ps)
await frames(4)
await shoot("03-game-firing")
await frames(60)
put(ps, "health", 64)
put(ps, "armor", 25)
await shoot("04-status-bar")
put(mode, "show_map", True)
put(mode, "automap_level", 2)
await frames(2)
await shoot("05-automap")
put(mode, "show_map", False)
put(mode, "automap_level", 0)
put(mode, "menu", "console")
for line in ("help", "idmypos", "iddt", "iddt", "iddt", "idbeholdv", "xyzzy"):
    put(mode, "console_text", line)
    lines = list(get(mode, "console_lines"))
    lines.append("> " + line)
    lines.append(libcall("console", "execute", mode, line, controller))
    put(mode, "console_lines", lines[-12:])
put(mode, "console_text", "idclev1")
await frames(2)
await shoot("06-console")
put(mode, "menu", "")
await frames(2)
await shoot("07-invulnerable")
put(mode, "kills", 3)
libcall("campaign", "finish_level", mode, False)
await frames(2)
await shoot("08-intermission")
put(mode, "menu", "ending")
await frames(2)
await shoot("09-ending")
put(mode, "menu", "main")
'''


def main(argv: list[str]) -> int:
    folder = Path(argv[0]) if argv else REPO / "Saved" / "screens"
    folder.mkdir(parents=True, exist_ok=True)
    client = Client(timeout=1800)
    header = f"FOLDER = {str(folder.resolve()).replace(chr(92), '/')!r}\nWIDTH, HEIGHT = 1280, 720\n"
    failures = 0
    for name, body in (("start", STEPS["start"]), ("screens", SHOOT + SCREENS), ("stop", STEPS["stop"])):
        text = client.python(header + PRELUDE + body + EPILOGUE)
        result = json.loads(text) if isinstance(text, str) else text
        for check, ok, detail in result["checks"]:
            print(f"{name:8} {'ok  ' if ok else 'FAIL'} {check}" + ("" if ok or not detail else f"  ({detail})"))
            failures += not ok
    print(f"screenshots in {folder}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
