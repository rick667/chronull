from __future__ import annotations

import math
import pygame

from ui.deco import draw_art_deco_frame

from core.config import GameState


class AntecedentsScreen:
    """Three-step antecedents selection.

    Steps:
    1) Where to start
    2) Desire
    3) Achievement

    Each step offers 3 placeholder options.
    """

    def __init__(self, game):
        self.game = game
        self._font_title = None
        self._font_body = None

        self._t = 0.0
        self._step = 0
        self._selected = 0
        self._card_rects: list[pygame.Rect] = []

        self._choices = {
            "start": ["Refúgio de Cinzas", "Porto Sem Relógios", "Ruínas do Primeiro Sinal"],
            "desire": ["Redimir o impossível", "Quebrar o ciclo", "Ouvir o fim"],
            "achievement": ["Sobreviveu ao Inverno Mudo", "Carregou a Marca", "Viu o Tempo Hesitar"],
        }

        self._picked = {"start": None, "desire": None, "achievement": None}

    def on_enter(self) -> None:
        self._t = 0.0
        self._step = 0
        self._selected = 0
        self._picked = {"start": None, "desire": None, "achievement": None}
        self.game.console.add_line("Antecedentes")
        self.game.console.add_line("Clique para escolher | ENTER confirma | ESC volta")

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

    def _current_key(self) -> str:
        return ("start", "desire", "achievement")[self._step]

    def _current_title(self) -> str:
        return (
            "onde começar",
            "desejo",
            "conquista",
        )[self._step]

    def _current_options(self) -> list[str]:
        return self._choices[self._current_key()]

    def _layout_cards(self, surface: pygame.Surface) -> list[pygame.Rect]:
        w, h = surface.get_size()
        card_w = 340
        card_h = 120
        gap = 26
        total_w = 3 * card_w + 2 * gap
        base_x = w // 2 - total_w // 2
        base_y = h // 2 - card_h // 2 + 40

        rects: list[pygame.Rect] = []
        for i in range(3):
            x = base_x + i * (card_w + gap)
            float_y = int(math.sin(self._t * 1.2 + i) * 5)
            rects.append(pygame.Rect(x, base_y + float_y, card_w, card_h))
        return rects

    def _activate(self) -> None:
        key = self._current_key()
        option = self._current_options()[self._selected]
        self._picked[key] = option

        if self._step < 2:
            self._step += 1
            self._selected = 0
            return

        # Finished all 3.
        self.game.pending_antecedents = dict(self._picked)
        # Go back to character creation flow end: start run now.
        # Class selection already stored in game.pending_class_label.
        self.game.start_run_from_pending()

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.MOUSEMOTION:
            for i, rect in enumerate(self._card_rects):
                if rect.collidepoint(event.pos):
                    self._selected = i
                    break

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for i, rect in enumerate(self._card_rects):
                if rect.collidepoint(event.pos):
                    self._selected = i
                    self._activate()
                    return

        if event.type != pygame.KEYDOWN:
            return

        if event.key == pygame.K_ESCAPE:
            self.game.change_state(GameState.CHARACTER_CREATION)
            return

        if event.key in (pygame.K_LEFT, pygame.K_a):
            self._selected = (self._selected - 1) % 3
            return

        if event.key in (pygame.K_RIGHT, pygame.K_d):
            self._selected = (self._selected + 1) % 3
            return

        if event.key == pygame.K_RETURN:
            self._activate()
            return

    def update(self, dt: float) -> None:
        self._t += dt

    def render(self, surface: pygame.Surface) -> None:
        self._ensure_fonts()
        w, _ = surface.get_size()

        title = self._font_title.render("antecedentes", True, self.game.config.COLOR_TEXT)
        subtitle = self._font_body.render(self._current_title(), True, self.game.config.COLOR_TEXT_DIM)
        surface.blit(title, (w // 2 - title.get_width() // 2, 110))
        surface.blit(subtitle, (w // 2 - subtitle.get_width() // 2, 170))

        options = self._current_options()
        self._card_rects = self._layout_cards(surface)

        for i, rect in enumerate(self._card_rects):
            is_selected = i == self._selected
            border = self.game.config.COLOR_ACCENT if is_selected else self.game.config.COLOR_TEXT_DIM
            pygame.draw.rect(surface, self.game.config.COLOR_CONSOLE_BG, rect)
            draw_art_deco_frame(surface, rect, border, thickness=2)

            text = self._font_body.render(options[i], True, self.game.config.COLOR_TEXT)
            surface.blit(text, (rect.centerx - text.get_width() // 2, rect.centery - text.get_height() // 2))

        # Small progress indicator
        steps = ["1/3", "2/3", "3/3"][self._step]
        prog = self._font_body.render(steps, True, self.game.config.COLOR_TEXT_DIM)
        surface.blit(prog, (w // 2 - prog.get_width() // 2, 210))
