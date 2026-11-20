"""The screen: so far a plain text status line (the Python game's status bar, automap and menus are not
ported yet)."""

from doom.common import mode_now
from doom.rules import WEAPONS


class DoomHUD(HUD):
    def receive_draw_hud(self, size_x: int, size_y: int) -> None:
        mode = mode_now()
        if mode is None or not mode.loaded_map:
            return
        white = KismetMathLibrary.MakeColor(1.0, 1.0, 1.0, 1.0)
        ps = mode.primary()
        if mode.menu == "main":
            HUD.DrawText(self, "DOOM ON BLUEPRINTS - PRESS ENTER", white, size_x * 0.5 - 220, size_y * 0.4, None, 2.0, False)
            return
        if mode.notice_timer > 0:
            HUD.DrawText(self, mode.notice, white, 20.0, 20.0, None, 1.5, False)
        if ps is None:
            return
        ammo = WEAPONS[ps.weapon].ammo
        status = f"HEALTH {ps.health}  ARMOR {ps.armor}  {ps.weapon.upper()}"
        if ammo:
            status = status + " " + str(ps.ammo(ammo))
        status = status + f"  KILLS {mode.kills}/{mode.total}"
        if mode.won:
            status = "LEVEL COMPLETE - PRESS ENTER"
        elif ps.dead:
            status = "YOU DIED - PRESS R"
        HUD.DrawText(self, status, white, 20.0, size_y - 40.0, None, 1.5, False)
