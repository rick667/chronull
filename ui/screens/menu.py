from __future__ import annotations

import pygame

from ui.deco import draw_art_deco_frame

from core.config import GameState, CONSOLE_TEXTS


class MenuScreen:
    def __init__(self, game):
        self.game = game
        self._font_title = None
        self._font_body = None
        self._welcomed = False

        self._buttons = []
        self._selected = 0

    def on_enter(self) -> None:
        if not self._welcomed:
            for line in CONSOLE_TEXTS.get("welcome", []):
                self.game.console.add_line(line)
            self.game.console.add_line("")
            self.game.console.add_line("Use mouse ou setas. ENTER seleciona.")
            self._welcomed = True

        return

    def on_exit(self) -> None:
        return

    def _ensure_fonts(self):
        if self._font_title is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_title = pygame.font.SysFont(font_name, 60)
        if self._font_body is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_body = pygame.font.SysFont(font_name, 24)

    def _layout_buttons(self, surface: pygame.Surface) -> None:
        w, _ = surface.get_size()
        btn_w = 320
        btn_h = 48
        gap = 14
        start_y = 320
        x = w // 2 - btn_w // 2

        labels = ["Continuar", "Novo Jogo", "Opções"]
        self._buttons = []
        for i, label in enumerate(labels):
            rect = pygame.Rect(x, start_y + i * (btn_h + gap), btn_w, btn_h)
            self._buttons.append((label, rect))

    def _button_at_pos(self, pos):
        for i, (_, rect) in enumerate(self._buttons):
            if rect.collidepoint(pos):
                return i
        return None

    def _activate_selected(self) -> None:
        label, _ = self._buttons[self._selected]

        if label == "Continuar":
            if self.game.has_save():
                self.game.continue_game()
            else:
                self.game.console.add_line("Continuar (indisponível).")
                self.game.console.add_line("Nenhum save encontrado.")
            return

        if label == "Novo Jogo":
            self.game.start_flow_new_game()
            return

        if label == "Opções":
            self.game.change_state(GameState.OPTIONS)
            return

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.MOUSEMOTION:
            if self._buttons:
                idx = self._button_at_pos(event.pos)
                if idx is not None:
                    self._selected = idx

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            idx = self._button_at_pos(event.pos)
            if idx is not None:
                self._selected = idx
            self._activate_selected()
            return

        if event.type != pygame.KEYDOWN:
            return

        if event.key == pygame.K_ESCAPE:
            self.game.running = False
            return

        if event.key in (pygame.K_UP, pygame.K_w):
            self._selected = (self._selected - 1) % len(self._buttons)
            return
        if event.key in (pygame.K_DOWN, pygame.K_s):
            self._selected = (self._selected + 1) % len(self._buttons)
            return
        if event.key == pygame.K_RETURN:
            self._activate_selected()
            return

    def update(self, dt: float) -> None:
        _ = dt

    def render(self, surface: pygame.Surface) -> None:
        self._ensure_fonts()
        w, _ = surface.get_size()

        # Stylized title: "Chro" accent + "null" gray.
        title_left = self._font_title.render("Chro", True, self.game.config.COLOR_ACCENT)
        title_right = self._font_title.render("null", True, self.game.config.COLOR_TEXT_DIM)
        title_w = title_left.get_width() + title_right.get_width()
        x0 = w // 2 - title_w // 2
        surface.blit(title_left, (x0, 120))
        surface.blit(title_right, (x0 + title_left.get_width(), 120))

        subtitle = self._font_body.render("O tempo não espera.", True, self.game.config.COLOR_TEXT_DIM)
        surface.blit(subtitle, (w // 2 - subtitle.get_width() // 2, 200))

        self._layout_buttons(surface)

        for i, (label, rect) in enumerate(self._buttons):
            is_selected = i == self._selected
            bg = self.game.config.COLOR_CONSOLE_BG if not is_selected else self.game.config.COLOR_BACKGROUND
            border = self.game.config.COLOR_TEXT_DIM if not is_selected else self.game.config.COLOR_ACCENT

            pygame.draw.rect(surface, bg, rect)
            draw_art_deco_frame(surface, rect, border, thickness=2)

            # Majority amber; selection is indicated by border/background.
            text_color = self.game.config.COLOR_TEXT
            text_surf = self._font_body.render(label, True, text_color)
            surface.blit(
                text_surf,
                (rect.centerx - text_surf.get_width() // 2, rect.centery - text_surf.get_height() // 2),
            )

        return
