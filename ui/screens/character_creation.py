from __future__ import annotations

import math
import random
import pygame

from ui.deco import draw_art_deco_frame

from core.config import GameState, CharacterClass
from entities.character import Character


class CharacterCreationScreen:
    def __init__(self, game):
        self.game = game
        self._font_title = None
        self._font_body = None

        # UI classes (spec): only Aventureiro is available for now.
        # Internal mapping keeps the rest of the codebase stable.
        self._classes = [
            {"label": "Aventureiro", "available": True, "char_class": CharacterClass.ERRANTE},
            {"label": "Estudioso", "available": False, "char_class": CharacterClass.ERUDITO},
            {"label": "Bruto", "available": False, "char_class": CharacterClass.GUERREIRO},
        ]
        self._selected = 0
        self._t = 0.0
        self._card_rects: list[pygame.Rect] = []

    def on_enter(self) -> None:
        self.game.console.add_line("Escolha o seu caminho")
        self.game.console.add_line("←/→ navega | ENTER confirma | ESC volta")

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
                    selected = self._classes[self._selected]
                    if not selected["available"]:
                        self.game.console.add_line("Indisponível por enquanto.")
                        return
                    self.game.pending_class_label = selected["label"]
                    self.game.change_state(GameState.ANTECEDENTS)
                    return

        if event.type != pygame.KEYDOWN:
            return

        if event.key == pygame.K_ESCAPE:
            self.game.change_state(GameState.MENU)
            return

        if event.key == pygame.K_LEFT:
            self._selected = (self._selected - 1) % len(self._classes)
            return

        if event.key == pygame.K_RIGHT:
            self._selected = (self._selected + 1) % len(self._classes)
            return

        if event.key == pygame.K_RETURN:
            selected = self._classes[self._selected]
            if not selected["available"]:
                self.game.console.add_line("Indisponível por enquanto.")
                return
            self.game.pending_class_label = selected["label"]
            self.game.change_state(GameState.ANTECEDENTS)

    def update(self, dt: float) -> None:
        self._t += dt

    def render(self, surface: pygame.Surface) -> None:
        self._ensure_fonts()
        w, h = surface.get_size()

        title = self._font_title.render("escolha o seu caminho", True, self.game.config.COLOR_TEXT)
        surface.blit(title, (w // 2 - title.get_width() // 2, 110))

        # Three floating cards.
        card_w = 260
        card_h = 160
        gap = 40
        total_w = 3 * card_w + 2 * gap
        base_x = w // 2 - total_w // 2
        base_y = h // 2 - card_h // 2 + 20

        self._card_rects = []
        for i, info in enumerate(self._classes):
            x = base_x + i * (card_w + gap)

            # Slight floating motion.
            float_y = int(math.sin(self._t * 1.4 + i) * 6)
            rect = pygame.Rect(x, base_y + float_y, card_w, card_h)
            self._card_rects.append(rect)

            is_selected = i == self._selected
            available = info["available"]

            fill = self.game.config.COLOR_CONSOLE_BG
            border = self.game.config.COLOR_ACCENT if is_selected else self.game.config.COLOR_TEXT_DIM
            if not available:
                border = self.game.config.COLOR_TEXT_DIM

            pygame.draw.rect(surface, fill, rect)
            draw_art_deco_frame(surface, rect, border, thickness=2)

            label_color = self.game.config.COLOR_TEXT if available else self.game.config.COLOR_TEXT_DIM
            label = self._font_body.render(info["label"], True, label_color)
            surface.blit(label, (rect.centerx - label.get_width() // 2, rect.centery - label.get_height() // 2))

            if not available:
                lock = self._font_body.render("(indisponível)", True, self.game.config.COLOR_TEXT_DIM)
                surface.blit(lock, (rect.centerx - lock.get_width() // 2, rect.bottom - lock.get_height() - 12))
