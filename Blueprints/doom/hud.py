"""The screen of the player at this machine: status bar, weapon, screen flashes, automap and the end of a level;
the menus and the console are drawn by campaign.draw_menu and console.draw."""

from doom import campaign, console, net
from doom.benchrun import option
from doom.netcheck import NetCheckRunner
from doom.animation import WEAPON_FLASH
from doom.common import TIC, WHITE, mode_now, player_now, weapon_frame, xy
from doom.mode import DoomHangarMode
from doom.monsters import DoomDemon
from doom.rules import EPISODE_GRAPHICS, map_title
from doom.state import INVISIBILITY, INVULNERABILITY, SUIT
from doom.visual import hud_layout
from doom.world import DoomBarrel, DoomEffect, DoomSprite


class DoomHUD(HUD):
    def image(
        self,
        mode: LevelRuntime,
        key: str,
        x: float,
        y: float,
        width: float,
        height: float,
        clip_bottom: float = math.inf,
        alpha: float = 1.0,
    ) -> None:
        """A sprite lump on the screen; `clip_bottom` cuts it off at that height (math.inf: no cut, Python's
        None)."""
        texture = mode.texture(key, True)
        v_height = 1.0
        if clip_bottom != math.inf:
            visible = min(height, max(0.0, clip_bottom - y))
            if not visible:
                return
            v_height = visible / height
            height = visible
        if texture:
            HUD.DrawTexture(
                self,
                texture,
                x,
                y,
                width,
                height,
                0.0,
                0.0,
                1.0,
                v_height,
                KismetMathLibrary.MakeColor(1.0, 1.0, 1.0, alpha),
                EBlendMode.BLEND_Translucent,
                1.0,
                False,
                0.0,
                KismetMathLibrary.MakeVector2D(0.0, 0.0),
            )

    def digits(
        self,
        mode: LevelRuntime,
        value: int,
        right: float,
        y: float,
        scale: float,
        small: bool = False,
    ) -> None:
        for digit in reversed(str(max(0, value))):
            key = ("STYSNUM" if small else "STTNUM") + digit
            info = mode.data.sprites[key]
            w, h = info.width, info.height
            right -= float(w) * scale
            self.image(mode, key, right, y, w * scale, h * scale)

    def begin_play(self) -> None:
        # tests/net_shipping.py checks hosting and joining in a packaged game: the HUD is on every machine, the
        # game mode only on the server (Python's HUD has no begin_play).
        if option(KismetSystemLibrary.GetCommandLine(), "NetCheck") != "":
            spawn(NetCheckRunner)

    def receive_draw_hud(self, size_x: int, size_y: int) -> None:
        mode = mode_now()
        if mode is None or mode.data is None or not mode.ready:
            return
        if mode.menu == "console":
            console.draw(self, mode, size_x, size_y)
            return
        if mode.menu:
            campaign.draw_menu(self, mode, size_x, size_y)
            return
        if mode.networked and mode.finished_episode:
            self.draw_ending(mode, size_x, size_y)
            return
        # The player at this machine, whose fields Python reads through the mode (level.PLAYER_FIELDS); without
        # one Python draws neutral values, here there is nothing to draw.
        ps = mode.primary()
        if ps is None:
            return
        scale, left, bottom = hud_layout(size_x, size_y)
        HUD.DrawRect(self, KismetMathLibrary.MakeColor(0.12, 0.12, 0.12, 1.0), 0.0, bottom, float(size_x), 32 * scale)
        self.image(mode, "STBAR", left, bottom, 320 * scale, 32 * scale)
        frags = mode.networked and mode.match().count_frags
        if not frags:
            self.image(mode, "STARMS", left + 104 * scale, bottom, 40 * scale, 32 * scale)
        tier = min(4, (100 - min(100, ps.health)) // 20)
        face = (
            "STFDEAD0"
            if ps.dead
            else "STFGOD0"
            if ps.power(INVULNERABILITY) > 0 or ps.god_mode
            else f"STFOUCH{tier}"
            if ps.pain > 0
            else f"STFST{tier}{int(mode.elapsed * 2) % 3}"
        )
        w, h, ox, oy = mode.data.sprites[face]
        self.image(mode, face, left + (143 - ox) * scale, bottom - oy * scale, w * scale, h * scale)
        self.digits(
            mode,
            campaign.current_ammo(ps),
            left + 44 * scale,
            bottom + 3 * scale,
            scale,
        )
        self.digits(mode, ps.health, left + 90 * scale, bottom + 3 * scale, scale)
        self.image(mode, "STTPRCNT", left + 91 * scale, bottom + 3 * scale, 14 * scale, 16 * scale)
        self.digits(mode, ps.armor, left + 221 * scale, bottom + 3 * scale, scale)
        self.image(mode, "STTPRCNT", left + 222 * scale, bottom + 3 * scale, 14 * scale, 16 * scale)
        for i, colour in enumerate(("blue", "yellow", "red")):
            if colour in ps.keys:
                self.image(
                    mode,
                    f"STKEYS{i + (3 if ps.key_kinds.get(colour, 0) in (38, 39, 40) else 0)}",
                    left + 239 * scale,
                    bottom + (3 + 10 * i) * scale,
                    8 * scale,
                    5 * scale,
                )
        for i, ammo in enumerate(("bullets", "shells", "rockets", "cells")):
            self.digits(
                mode,
                ps.ammo(ammo),
                left + 288 * scale,
                bottom + (5 + 6 * i) * scale,
                scale,
                True,
            )
            self.digits(
                mode,
                campaign.ammo_limit(ps.backpack, ammo),
                left + 314 * scale,
                bottom + (5 + 6 * i) * scale,
                scale,
                True,
            )
        if frags:
            # A deathmatch shows the frags where the ARMS panel is.
            count = ps.frags
            self.digits(mode, abs(count), left + 138 * scale, bottom + 3 * scale, scale)
            if count < 0:  # a suicide costs a frag: the minus sign (a bar when the data set lacks the lump)
                zero = mode.data.sprites["STTNUM0"]
                digit_w, digit_h = float(zero.width), float(zero.height)
                left_edge = left + 138 * scale - len(str(-count)) * digit_w * scale
                if "STTMINUS" in mode.data.sprites:
                    minus = mode.data.sprites["STTMINUS"]
                    w, h = minus.width, minus.height
                    self.image(
                        mode, "STTMINUS", left_edge - w * scale, bottom + 3 * scale, w * scale, h * scale
                    )
                else:
                    HUD.DrawRect(
                        self,
                        WHITE,
                        left_edge - 12 * scale,
                        bottom + (3 + digit_h / 2) * scale,
                        10 * scale,
                        3 * scale,
                    )
        arms: list[str] = [] if frags else ["pistol", "shotgun", "chaingun", "rocket", "plasma", "bfg"]
        for number, weapon in enumerate(arms, 2):
            key = ("STYSNUM" if weapon in ps.weapons else "STGNUM") + str(number)
            if key in mode.data.sprites:
                info = mode.data.sprites[key]
                w, h = info.width, info.height
                self.image(
                    mode,
                    key,
                    left + (111 + 12 * ((number - 2) % 3)) * scale,
                    bottom + (4 + 10 * ((number - 2) // 3)) * scale,
                    w * scale,
                    h * scale,
                )
        if not mode.show_map and not mode.won:
            elapsed = ps.weapon_clock if ps.weapon_action == ps.weapon else math.inf
            frame = weapon_frame(ps.weapon, elapsed)
            if ps.weapon == "chainsaw" and ps.cooldown <= 0:
                frame = "SAWG" + "CD"[int(mode.elapsed / (4 * TIC)) % 2] + "0"
            alpha = 0.22 if ps.power(INVISIBILITY) > 0 else 1.0
            if frame in mode.data.sprites:
                w, h, ox, oy = mode.data.sprites[frame]
                self.image(
                    mode,
                    frame,
                    left - ox * scale,
                    bottom - (168 + oy) * scale,
                    w * scale,
                    h * scale,
                    bottom,
                    alpha,
                )
            flashes = WEAPON_FLASH.get(ps.weapon)  # None for a weapon without a flash
            if flashes is not None:
                for entry in flashes.items:
                    flash, start, tics = entry
                    if start * TIC <= elapsed < (start + tics) * TIC:
                        if ps.weapon == "plasma" and ps.flash_variant:
                            flash = "PLSFB0"
                        w, h, ox, oy = mode.data.sprites[flash]
                        self.image(
                            mode,
                            flash,
                            left - ox * scale,
                            bottom - (168 + oy) * scale,
                            w * scale,
                            h * scale,
                            bottom,
                            alpha,
                        )
        if mode.show_map:
            self.draw_automap(mode, size_x, bottom)
        if ps.pain > 0:
            HUD.DrawRect(self, KismetMathLibrary.MakeColor(1.0, 0.0, 0.0, min(0.3, ps.pain)), 0.0, 0.0, float(size_x), bottom)
        elif ps.berserk_flash > 0:
            HUD.DrawRect(
                self,
                KismetMathLibrary.MakeColor(1.0, 0.0, 0.0, min(0.3, ps.berserk_flash * 0.08)),
                0.0,
                0.0,
                float(size_x),
                bottom,
            )
        elif ps.pickup_flash > 0:
            HUD.DrawRect(
                self,
                KismetMathLibrary.MakeColor(1.0, 0.75, 0.0, min(0.25, ps.pickup_flash)),
                0.0,
                0.0,
                float(size_x),
                bottom,
            )
        elif ps.power(SUIT) > 0 and (ps.power(SUIT) > 4 or int(ps.power(SUIT) / TIC) & 8):
            HUD.DrawRect(self, KismetMathLibrary.MakeColor(0.0, 1.0, 0.0, 0.18), 0.0, 0.0, float(size_x), bottom)
        if mode.notice_timer > 0:
            HUD.DrawText(self, mode.notice, WHITE, 20.0, 15.0, Scale=1.4)
        if mode.networked:
            players = net.players()
            for i, other in enumerate(players):
                HUD.DrawText(
                    self,
                    f"P{other.start_index + 1} {'DEAD' if other.dead else other.health}  KILLS {other.kills}",
                    WHITE,
                    float(size_x - 230),
                    15.0 + 20 * i,
                    Scale=1.0,
                )
        if ps.dead:
            HUD.DrawText(
                self,
                "YOU DIED - YOU WILL BE BACK" if mode.networked else "YOU DIED - R TO RESTART",
                WHITE,
                float(size_x / 2 - 170),
                float(size_y / 2),
                Scale=2.0,
            )
        if mode.won:
            HUD.DrawRect(self, KismetMathLibrary.MakeColor(0.08, 0.03, 0.02, 1.0), 0.0, 0.0, float(size_x), bottom)
            if mode.networked:
                self.draw_intermission(mode, size_x)
                return
            HUD.DrawText(
                self,
                f"{map_title(mode.marker).upper()} / FINISHED",
                WHITE,
                float(size_x / 2 - 220),
                110.0,
                Scale=3.0,
            )
            HUD.DrawText(
                self,
                f"KILLS {mode.kills}/{mode.total}    ITEMS {mode.item_count}/{mode.total_items}",
                WHITE,
                150.0,
                210.0,
                Scale=2.0,
            )
            HUD.DrawText(
                self,
                f"SECRETS {len(mode.secrets)}/{campaign.secret_total(mode)}    "
                f"TIME {int(mode.elapsed) // 60}:{int(mode.elapsed) % 60:02d}",
                WHITE,
                150.0,
                265.0,
                Scale=2.0,
            )
            HUD.DrawText(self, "ENTER: NEXT LEVEL    ESC: MENU", WHITE, 150.0, 340.0, Scale=1.5)

    def screen(self, x: float, y: float, x0: float, y0: float, zoom: float, bottom: float) -> tuple[float, float]:
        """A map point on the automap. Python nests this function in draw_automap, where it reads x0, y0, zoom
        and bottom from there; a Blueprint function gets them as arguments."""
        return float((x - x0 + 50) * zoom), float(bottom - (y - y0 + 50) * zoom)

    def draw_automap(self, mode: LevelRuntime, size_x: int, bottom: float) -> None:
        """The automap: walls and special lines; the map power and IDDT add lines (IDDT twice, the things)."""
        HUD.DrawRect(self, KismetMathLibrary.MakeColor(0.0, 0.0, 0.0, 1.0), 0.0, 0.0, float(size_x), bottom)
        x0, y0, x1, y1 = mode.data.bounds[0], mode.data.bounds[1], mode.data.bounds[2], mode.data.bounds[3]
        zoom = min(size_x / (x1 - x0 + 100), bottom / (y1 - y0 + 100))
        level = mode.automap_level
        ps = mode.primary()
        all_map = ps is not None and ps.all_map  # Python's mode.all_map
        for line in mode.data.lines:
            a, b = mode.data.vertices[line.a], mode.data.vertices[line.b]
            # Python's colour is None for a line it does not draw; a struct has no None: `drawn` says it.
            drawn = False
            colour = KismetMathLibrary.MakeColor(0.0, 0.0, 0.0, 0.0)
            if line.left == 65535 or line.special:
                drawn, colour = True, KismetMathLibrary.MakeColor(0.8, 0.12, 0.04, 1.0)
            elif all_map or level >= 1:
                front = mode.data.sectors[mode.data.sides[line.right].sector]
                back = mode.data.sectors[mode.data.sides[line.left].sector]
                if front.floor != back.floor or front.ceiling != back.ceiling:
                    drawn, colour = True, KismetMathLibrary.MakeColor(0.55, 0.4, 0.1, 1.0)  # a step or a ledge
                elif level >= 1:
                    drawn, colour = True, KismetMathLibrary.MakeColor(0.3, 0.3, 0.3, 1.0)  # a passage, only with IDDT
            if drawn:
                sx, sy = self.screen(a.x, a.y, x0, y0, zoom, bottom)
                ex, ey = self.screen(b.x, b.y, x0, y0, zoom, bottom)
                HUD.DrawLine(self, sx, sy, ex, ey, colour, 1.0)
        if level >= 2:
            for thing in mode.things():
                demon = cast(DoomDemon, thing)
                sprite = cast(DoomSprite, thing)
                barrel = cast(DoomBarrel, thing)
                # Python's getattr(thing, "dead", False) and getattr(thing, "taken", False).
                if not valid(thing) or (demon is not None and demon.dead) or (sprite is not None and sprite.taken):
                    continue
                if demon is not None:
                    colour = KismetMathLibrary.MakeColor(1.0, 0.1, 0.1, 1.0)
                elif (sprite is not None or barrel is not None) and not isinstance(thing, DoomEffect):
                    colour = KismetMathLibrary.MakeColor(0.9, 0.8, 0.2, 1.0)
                else:
                    continue
                tx, ty = xy(thing)
                px, py = self.screen(tx, ty, x0, y0, zoom, bottom)
                HUD.DrawRect(self, colour, px - 1.5, py - 1.5, 3.0, 3.0)
        mine = player_now()
        for marine in net.marines():
            mx, my = xy(marine)
            px, py = self.screen(mx, my, x0, y0, zoom, bottom)
            colour = WHITE if marine is mine else KismetMathLibrary.MakeColor(0.2, 1.0, 0.2, 1.0)
            HUD.DrawRect(self, colour, px - 3, py - 3, 6.0, 6.0)

    def draw_intermission(self, mode: LevelRuntime, size_x: int) -> None:
        """The co-op intermission: one row per marine, then the time and the par."""
        stats = campaign.intermission_stats(mode)
        x = float(size_x) * 0.12
        HUD.DrawText(self, f"{map_title(stats.map).upper()} / FINISHED", WHITE, float(size_x / 2 - 220), 60.0,
                     Scale=3.0)
        if stats.frags:
            self.draw_frag_matrix(stats, x)
            return
        # Python's list of (title, offset) pairs: a map keeps the order they are written in.
        columns: dict[str, int] = {"PLAYER": 0, "KILLS": 150, "ITEMS": 290, "SECRETS": 430, "FRAGS": 590}
        for title, offset in columns.items():
            HUD.DrawText(self, title, KismetMathLibrary.MakeColor(0.85, 0.15, 0.08, 1.0), x + offset, 150.0, Scale=1.5)
        offsets = list(columns.values())
        for index, row in enumerate(stats.rows):
            y = 195 + 38 * index
            cells: list[str] = [
                f"P{row.player}",
                f"{row.kills_percent}%",
                f"{row.items_percent}%",
                f"{row.secrets_percent}%",
                str(row.frags),
            ]
            for column, text in enumerate(cells):
                HUD.DrawText(self, text, WHITE, x + offsets[column], float(y), Scale=2.0)
        y = 195 + 38 * max(1, len(stats.rows)) + 40
        time = stats.time
        par = stats.par
        times = f"TIME {time // 60}:{time % 60:02d}"
        if par:  # Python's `par is not None`: no par is 0 here
            times += f"    PAR {par // 60}:{par % 60:02d}"
        HUD.DrawText(self, times, WHITE, x, float(y), Scale=2.0)
        HUD.DrawText(self, "NEXT MAP SOON    ENTER: SKIP", WHITE, x, float(y + 60), Scale=1.2)

    def draw_frag_matrix(self, stats: IntermissionStats, x: float) -> None:
        """The deathmatch intermission (WI_drawDeathmatchStats): who killed whom, and each marine's total."""
        red = KismetMathLibrary.MakeColor(0.85, 0.15, 0.08, 1.0)
        rows = stats.rows
        starts: list[int] = [row.player - 1 for row in rows]
        HUD.DrawText(self, "KILLER", red, x, 135.0, Scale=1.5)
        HUD.DrawText(self, "VICTIM", red, x + 150, 135.0, Scale=1.5)
        for column, start in enumerate(starts):
            HUD.DrawText(self, f"P{start + 1}", red, x + 150 + 90 * column, 165.0, Scale=1.5)
        HUD.DrawText(self, "FRAGS", red, x + 150 + 90 * len(starts) + 30, 165.0, Scale=1.5)
        for index, row in enumerate(rows):
            y = 205 + 38 * index
            HUD.DrawText(self, f"P{row.player}", WHITE, x, float(y), Scale=2.0)
            for column, start in enumerate(starts):
                count = row.victims[start]
                HUD.DrawText(
                    self,
                    str(-count if start == row.player - 1 and count else count),
                    WHITE,
                    x + 150 + 90 * column,
                    float(y),
                    Scale=2.0,
                )
            HUD.DrawText(self, str(row.frags), WHITE, x + 150 + 90 * len(starts) + 30, float(y), Scale=2.0)
        y = 205 + 38 * max(1, len(rows)) + 30
        time = stats.time
        HUD.DrawText(self, f"TIME {time // 60}:{time % 60:02d}", WHITE, x, float(y), Scale=2.0)
        HUD.DrawText(self, "NEXT MAP SOON    ENTER: SKIP", WHITE, x, float(y + 60), Scale=1.2)

    def draw_ending(self, mode: LevelRuntime, size_x: int, size_y: int) -> None:
        """The end of an episode in a co-op game: shown on every machine until the next episode begins."""
        episode = int(mode.marker[1])
        HUD.DrawRect(self, KismetMathLibrary.MakeColor(0.04, 0.01, 0.01, 1.0), 0.0, 0.0, float(size_x), float(size_y))
        x = float(size_x) * 0.12
        HUD.DrawText(self, f"EPISODE {episode} COMPLETE", KismetMathLibrary.MakeColor(0.85, 0.15, 0.08, 1.0), x, 130.0,
                     Scale=3.0)
        lump = EPISODE_GRAPHICS[episode - 1]
        if lump in mode.data.sprites:
            info = mode.data.sprites[lump]
            width, height = info.width, info.height
            self.image(mode, lump, x, 210.0, width * 2.5, height * 2.5)
        HUD.DrawText(self, f"NEXT: EPISODE {episode % 4 + 1}", WHITE, x, 320.0, Scale=1.5)
