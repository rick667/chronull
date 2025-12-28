from __future__ import annotations

import random
import pygame

from core.config import GameState
from entities.enemy import EnemyFactory


class CombatScreen:
    def __init__(self, game):
        self.game = game
        self._font_title = None
        self._font_body = None

        self._enemy_key: str | None = None
        self._enemy = None
        self._enemy_hp: int = 1
        self._enemy_max_hp: int = 1

        self._turn: str = "player"  # player | enemy
        self._dc_attack: int = 15
        self._dc_defend: int = 15

        self._transition_from: pygame.Surface | None = None
        self._transition_start_ms: int = 0
        self._transition_ms: int = 520

    def on_enter(self) -> None:
        self._enemy_key = str(getattr(self.game, "combat_enemy_key", None) or "bandido").strip().lower() or "bandido"
        enemy = None
        try:
            enemy = EnemyFactory.create_by_template(self._enemy_key, 1.0)
        except Exception:
            enemy = None
        if enemy is None:
            try:
                enemy = EnemyFactory.create_by_template("bandido", 1.0)
                self._enemy_key = "bandido"
            except Exception:
                enemy = None

        self._enemy = enemy
        if self._enemy is not None:
            self._enemy_hp = int(getattr(self._enemy, "health", 1) or 1)
            self._enemy_max_hp = int(getattr(self._enemy, "max_health", self._enemy_hp) or self._enemy_hp)
        else:
            self._enemy_hp = 10
            self._enemy_max_hp = 10

        # Initiative (temporary rules): bandit always starts, local always goes after.
        if self._enemy_key == "bandido":
            self._turn = "enemy"
        elif self._enemy_key == "local":
            self._turn = "player"
        else:
            self._turn = "player"

        # Legacy/unused: current design keeps combat inside ExplorationScreen.
        try:
            self._transition_from = getattr(self.game, "combat_transition_surface", None)
        except Exception:
            self._transition_from = None
        try:
            self._transition_start_ms = int(pygame.time.get_ticks())
        except Exception:
            self._transition_start_ms = 0

        name = "Inimigo"
        try:
            name = str(getattr(self._enemy, "name", "Inimigo") or "Inimigo")
        except Exception:
            name = "Inimigo"
        self.game.console.add_line(f"Combate: {name}")

    def on_exit(self) -> None:
        try:
            self.game.console.clear_action_button()
        except Exception:
            pass
        return

    def _ensure_fonts(self):
        if self._font_title is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_title = pygame.font.SysFont(font_name, 40)
        if self._font_body is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_body = pygame.font.SysFont(font_name, 24)

    def handle_event(self, event: pygame.event.Event) -> None:
        try:
            if self.game.console.handle_event(event):
                return
        except Exception:
            pass

    def update(self, dt: float) -> None:
        _ = dt

        # Keep the big action button synced with the current turn.
        label = "ATACAR" if self._turn == "player" else "DEFENDER"

        def on_click() -> None:
            if self._turn == "player":
                self._player_attack()
            else:
                self._player_defend_enemy_attack()

        try:
            self.game.console.set_action_button(label=label, on_click=on_click, enabled=True)
        except Exception:
            pass

    def _roll_vs_dc(self, *, label: str, dc: int) -> bool:
        res = self.game.request_dice_roll(sides=20, add=0)
        die = 0
        try:
            die = int(res.rolls[0])
        except Exception:
            die = int(res.total)
        total = int(res.total)
        self.game.console.add_line(f"{label}: d20({die}) = {total} (DC {int(dc)})")
        return bool(total >= int(dc))

    def _end_combat_victory(self) -> None:
        self.game.console.add_line("Sistema: Você venceu.", color=self.game.config.COLOR_SUCCESS)
        try:
            self.game.combat_enemy_key = None
            self.game.combat_reason = None
            self.game.combat_from_node_id = None
            self.game.combat_transition_surface = None
        except Exception:
            pass
        self.game.change_state(GameState.EXPLORING)

    def _player_attack(self) -> None:
        if self._enemy_hp <= 0:
            self._end_combat_victory()
            return

        ok = self._roll_vs_dc(label="Ataque", dc=self._dc_attack)
        if ok:
            damage = 4
            self._enemy_hp = max(0, int(self._enemy_hp) - int(damage))
            self.game.console.add_line(f"Sistema: Golpe certeiro. (-{damage} HP)")
        else:
            self.game.console.add_line("Sistema: Você erra.", color=self.game.config.COLOR_TEXT_DIM)

        if self._enemy_hp <= 0:
            self._end_combat_victory()
            return

        self._turn = "enemy"

    def _player_defend_enemy_attack(self) -> None:
        ok = self._roll_vs_dc(label="Defesa", dc=self._dc_defend)
        if ok:
            self.game.console.add_line("Sistema: Você defende o golpe.", color=self.game.config.COLOR_TEXT_DIM)
        else:
            damage = 4
            self.game.console.add_line(f"Sistema: O golpe atravessa sua guarda. (-{damage} HP)", color=self.game.config.COLOR_DANGER)
            if self.game.character:
                try:
                    self.game.character.take_damage(int(damage))
                except Exception:
                    pass

        self._turn = "player"

    def render(self, surface: pygame.Surface) -> None:
        self._ensure_fonts()
        w, h = surface.get_size()

        console_h = 170
        try:
            console_h = int(self.game.console.get_height())
        except Exception:
            console_h = 170

        combat_rect = pygame.Rect(0, 0, w, max(0, h - console_h))

        # Base background
        pygame.draw.rect(surface, self.game.config.COLOR_BACKGROUND, combat_rect)

        # Enemy scene
        enemy_name = "Inimigo"
        try:
            enemy_name = str(getattr(self._enemy, "name", "Inimigo") or "Inimigo")
        except Exception:
            enemy_name = "Inimigo"

        title = self._font_title.render(enemy_name, True, self.game.config.COLOR_TEXT)
        surface.blit(title, (w // 2 - title.get_width() // 2, combat_rect.top + 34))

        # Simple "front view" placeholder
        box = pygame.Rect(0, 0, min(420, int(w * 0.6)), min(260, int(combat_rect.height * 0.55)))
        box.center = (combat_rect.centerx, combat_rect.top + int(combat_rect.height * 0.58))
        pygame.draw.rect(surface, self.game.config.COLOR_TEXT_DIM, box, width=2, border_radius=8)
        inner = box.inflate(-16, -16)
        pygame.draw.rect(surface, self.game.config.COLOR_CONSOLE_BG, inner, border_radius=8)

        # HP line (compact)
        hp_txt = self._font_body.render(f"HP: {int(self._enemy_hp)}/{int(self._enemy_max_hp)}", True, self.game.config.COLOR_TEXT_DIM)
        surface.blit(hp_txt, (w // 2 - hp_txt.get_width() // 2, box.bottom + 14))

        # Transition cross-fade (map -> combat scene)
        try:
            now = int(pygame.time.get_ticks())
        except Exception:
            now = self._transition_start_ms + self._transition_ms

        if self._transition_from is not None:
            t = (now - int(self._transition_start_ms)) / float(max(1, int(self._transition_ms)))
            if t < 1.0:
                # Old screen snapshot fades out.
                old = self._transition_from
                try:
                    old_scaled = pygame.transform.smoothscale(old, (w, h))
                except Exception:
                    old_scaled = old
                alpha_out = int(255 * max(0.0, min(1.0, 1.0 - t)))
                try:
                    tmp = old_scaled.copy()
                    tmp.set_alpha(alpha_out)
                    surface.blit(tmp, (0, 0))
                except Exception:
                    pass

                # Dark fade-in to emphasize the switch.
                alpha_in = int(210 * max(0.0, min(1.0, t)))
                overlay = pygame.Surface((combat_rect.width, combat_rect.height), pygame.SRCALPHA)
                overlay.fill((0, 0, 0, alpha_in))
                surface.blit(overlay, (combat_rect.left, combat_rect.top))
