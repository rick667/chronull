from __future__ import annotations

import pygame

from ui.deco import draw_art_deco_frame

from core.config import GameState


class OptionsScreen:
    """Tela simples de opções.

    MVP: somente seleção de escala de UI em fullscreen.
    """

    def __init__(self, game):
        self.game = game
        self._font_title = None
        self._font_body = None

        # (label, scale) onde scale=None => FIT
        self._items: list[tuple[str, float | None]] = [
            ("Escala: Ajustar à tela (FIT)", None),
            ("Escala: 70%", 0.70),
            ("Escala: 80%", 0.80),
            ("Escala: 90%", 0.90),
            ("Escala: 100%", 1.0),
            ("Escala: 125%", 1.25),
            ("Escala: 150%", 1.5),
            ("Voltar", 0.0),
        ]
        self._rects: list[pygame.Rect] = []
        self._selected: int = 0

    def on_enter(self) -> None:
        self.game.console.add_line("Opções")
        self.game.console.add_line("Selecione uma escala de UI para fullscreen.")
        self.game.console.add_line("ESC para voltar.")
        self.game.console.add_line("")

    def on_exit(self) -> None:
        return

    def _ensure_fonts(self):
        if self._font_title is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_title = pygame.font.SysFont(font_name, 44)
        if self._font_body is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_body = pygame.font.SysFont(font_name, 24)

    def _layout(self, surface: pygame.Surface) -> None:
        w, _ = surface.get_size()
        btn_w = min(680, max(360, w - 200))
        btn_h = 48
        gap = 14
        start_y = 260
        x = w // 2 - btn_w // 2

        self._rects = []
        for i in range(len(self._items)):
            self._rects.append(pygame.Rect(x, start_y + i * (btn_h + gap), btn_w, btn_h))

    def _item_at_pos(self, pos: tuple[int, int]) -> int | None:
        for i, r in enumerate(self._rects):
            if r.collidepoint(pos):
                return i
        return None

    def _apply_selected(self) -> None:
        label, scale = self._items[self._selected]

        if label == "Voltar":
            self.game.change_state(GameState.MENU)
            return

        # scale=None => FIT
        self.game.set_ui_scale(scale)
        if scale is None:
            self.game.console.add_line("Escala ajustada: FIT")
        else:
            pct = int(round(scale * 100))
            self.game.console.add_line(f"Escala ajustada: {pct}%")

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.MOUSEMOTION:
            idx = self._item_at_pos(event.pos)
            if idx is not None:
                self._selected = idx

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            idx = self._item_at_pos(event.pos)
            if idx is not None:
                self._selected = idx
            self._apply_selected()
            return

        if event.type != pygame.KEYDOWN:
            return

        if event.key == pygame.K_ESCAPE:
            self.game.change_state(GameState.MENU)
            return

        if event.key in (pygame.K_UP, pygame.K_w):
            self._selected = (self._selected - 1) % len(self._items)
            return
        if event.key in (pygame.K_DOWN, pygame.K_s):
            self._selected = (self._selected + 1) % len(self._items)
            return
        if event.key == pygame.K_RETURN:
            self._apply_selected()
            return

    def update(self, dt: float) -> None:
        _ = dt

    def render(self, surface: pygame.Surface) -> None:
        self._ensure_fonts()
        w, _ = surface.get_size()

        title = self._font_title.render("Opções", True, self.game.config.COLOR_ACCENT)
        surface.blit(title, (w // 2 - title.get_width() // 2, 140))

        self._layout(surface)

        for i, ((label, scale), rect) in enumerate(zip(self._items, self._rects)):
            is_selected = i == self._selected
            bg = self.game.config.COLOR_CONSOLE_BG if not is_selected else self.game.config.COLOR_BACKGROUND
            border = self.game.config.COLOR_TEXT_DIM if not is_selected else self.game.config.COLOR_ACCENT

            pygame.draw.rect(surface, bg, rect)
            draw_art_deco_frame(surface, rect, border, thickness=2)

            # Indica a seleção atual com um marcador.
            active = False
            if label != "Voltar":
                active = self.game.get_ui_scale() == scale

            prefix = "> " if active else "  "
            text = self._font_body.render(prefix + label, True, self.game.config.COLOR_TEXT)
            surface.blit(text, (rect.left + 18, rect.centery - text.get_height() // 2))
