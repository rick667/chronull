from __future__ import annotations

import pygame

from core.config import GameState, CONSOLE_TEXTS


class DeathScreen:
    def __init__(self, game):
        self.game = game
        self._font_title = None
        self._font_body = None
        self._shown = False

    def on_enter(self) -> None:
        if not self._shown:
            for line in CONSOLE_TEXTS.get("death", []):
                self.game.console.add_line(line)
            reason = ""
            try:
                reason = str(getattr(self.game, "last_death_reason", "") or "").strip()
            except Exception:
                reason = ""
            if reason:
                self.game.console.add_line(reason)
            self.game.console.add_line("ENTER: criar outro personagem")
            self._shown = True

    def on_exit(self) -> None:
        return

    def _ensure_fonts(self):
        if self._font_title is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_title = pygame.font.SysFont(font_name, 50)
        if self._font_body is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_body = pygame.font.SysFont(font_name, 24)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return

        if event.key == pygame.K_RETURN:
            self.game.end_run()
            # New character/run; keep world time as-is.
            self.game.change_state(GameState.CHARACTER_CREATION)

    def update(self, dt: float) -> None:
        _ = dt

    def render(self, surface: pygame.Surface) -> None:
        self._ensure_fonts()
        w, _ = surface.get_size()

        title = self._font_title.render("FIM", True, self.game.config.COLOR_DANGER)
        hint = self._font_body.render("Seu tempo acabou.", True, self.game.config.COLOR_TEXT_DIM)
        surface.blit(title, (w // 2 - title.get_width() // 2, 110))
        surface.blit(hint, (w // 2 - hint.get_width() // 2, 180))
