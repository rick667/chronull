from __future__ import annotations

import pygame

from ui.deco import draw_art_deco_frame

from core.config import GameState


class IntroScreen:
    """One-time intro sequence.

    Visual spec:
    - a blinking console-like cursor centered
    - types '0', then replaces with '1'
    - bottom narration updates accordingly
    """

    def __init__(self, game):
        self.game = game
        self._font_center = None
        self._font_bottom = None

        self._skip_rect: pygame.Rect | None = None

        self._time = 0.0
        # Phases:
        # 0: cursor only (silence)
        # 1: shows 0 + line1
        # 2: clears digit (cursor only) while line1 lingers
        # 3: shows 1 + line2
        # 4: done
        self._phase = 0

        self._blink_t = 0.0
        self._cursor_on = True

    def on_enter(self) -> None:
        self._time = 0.0
        self._phase = 0
        self._blink_t = 0.0
        self._cursor_on = True

    def on_exit(self) -> None:
        return

    def _ensure_fonts(self):
        if self._font_center is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_center = pygame.font.SysFont(font_name, 96)
        if self._font_bottom is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_bottom = pygame.font.SysFont(font_name, 28)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self._skip_rect and self._skip_rect.collidepoint(event.pos):
                self.game.intro_seen_this_session = True
                self.game.change_state(GameState.CHARACTER_CREATION)

    def update(self, dt: float) -> None:
        self._time += dt
        self._blink_t += dt
        if self._blink_t >= 0.5:
            self._blink_t = 0.0
            self._cursor_on = not self._cursor_on

        # Slower, more impactful pacing.
        # Total ~13.5s, with a "clear" moment between 0 and 1.
        if self._time < 1.2:
            self._phase = 0
        elif self._time < 6.0:
            self._phase = 1
        elif self._time < 7.2:
            self._phase = 2
        elif self._time < 12.0:
            self._phase = 3
        elif self._time < 13.5:
            self._phase = 4
        else:
            # Mark intro as seen for this session and proceed.
            self.game.intro_seen_this_session = True
            self.game.change_state(GameState.CHARACTER_CREATION)

    def render(self, surface: pygame.Surface) -> None:
        self._ensure_fonts()
        w, h = surface.get_size()

        if self._phase == 1:
            digit = "0"
        elif self._phase == 3:
            digit = "1"
        else:
            digit = ""
        cursor = "|" if self._cursor_on else " "

        center_text = self._font_center.render(f"{digit}{cursor}", True, self.game.config.COLOR_TEXT)
        surface.blit(center_text, (w // 2 - center_text.get_width() // 2, h // 2 - center_text.get_height() // 2 - 40))

        if self._phase in (0,):
            bottom_line = ""
        elif self._phase in (1, 2):
            bottom_line = "antes da luz, da vida e da morte, antes de tudo... alguem começou a contar"
        else:
            bottom_line = "então o tempo se fez presente"
        bottom_surf = self._font_bottom.render(bottom_line, True, self.game.config.COLOR_TEXT)
        # Place near bottom with some padding (console is hidden during intro).
        surface.blit(bottom_surf, (w // 2 - bottom_surf.get_width() // 2, h - 80))

        # Skip button (bottom-right)
        pad = 18
        label = "PULAR"
        tw, th = self._font_bottom.size(label)
        bw = max(110, tw + 24)
        bh = 34
        rect = pygame.Rect(w - pad - bw, h - pad - bh, bw, bh)
        self._skip_rect = rect

        mouse_pos = self.game.get_mouse_pos()
        hover = rect.collidepoint(mouse_pos)
        fill = self.game.config.COLOR_CONSOLE_BG
        border = self.game.config.COLOR_ACCENT if hover else self.game.config.COLOR_TEXT_DIM

        pygame.draw.rect(surface, fill, rect)
        draw_art_deco_frame(surface, rect, border, thickness=2)

        # Simple outline for readability (do not affect console)
        tx = rect.centerx - tw // 2
        ty = rect.centery - th // 2
        outline = self.game.config.COLOR_CONSOLE_BG
        base = self._font_bottom.render(label, True, self.game.config.COLOR_TEXT)
        o = self._font_bottom.render(label, True, outline)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            surface.blit(o, (tx + dx, ty + dy))
        surface.blit(base, (tx, ty))
