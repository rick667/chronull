"""
Classe principal do jogo Chronull.
Gerencia o loop principal e estados do jogo.
"""

import pygame
import os
import random
import traceback
from typing import Optional

from core.config import Config, GameState
from core.save_manager import SaveManager
from systems.time_system import TimeSystem
from systems.world import World
from systems.legacy import LegacySystem
from systems.narrative_agent import NarrativeAgent
from ui.console import Console
from ui.screens.menu import MenuScreen
from ui.screens.intro import IntroScreen
from ui.screens.character_creation import CharacterCreationScreen
from ui.screens.antecedents import AntecedentsScreen
from ui.screens.exploration import ExplorationScreen
from ui.screens.combat import CombatScreen
from ui.screens.death import DeathScreen
from ui.screens.options import OptionsScreen
from ui.crt_overlay import CRTOverlay
from ui.clock_cursor import ClockCursor
from systems.dice import DiceRoller, DiceSpec
from ui.dice_overlay import DiceOverlay


class Game:
    """
    Classe principal do Chronull.
    
    O jogo acontece em runs.
    Cada run representa a vida inteira de um personagem.
    Toda ação consome tempo.
    A morte é inevitável.
    """
    
    def __init__(self, screen: pygame.Surface, config: Config):
        # A janela real (resolução do monitor / tamanho do window)
        self.window = screen
        # Resolução virtual base (layout). A escala de UI ajusta essa resolução.
        self.base_virtual_size = (int(config.SCREEN_WIDTH), int(config.SCREEN_HEIGHT))
        self.virtual_size = self.base_virtual_size
        # Superfície virtual onde a UI desenha.
        self.screen = pygame.Surface(self.virtual_size, flags=pygame.SRCALPHA)

        # Viewport (onde a superfície virtual será desenhada dentro da janela)
        self._scale: float = 1.0
        # Escala de UI: 1.0 = base. <1.0 => UI menor (render em resolução maior). >1.0 => UI maior.
        # None => 1.0
        self._ui_scale_choice: float | None = None
        self._viewport = pygame.Rect(0, 0, *self.window.get_size())
        self._mouse_virtual_pos: tuple[int, int] = (0, 0)
        self._recompute_viewport()
        self.config = config
        self.clock = pygame.time.Clock()
        self.running = True
        
        # Estado atual do jogo
        self.state = GameState.MENU
        
        # Sistemas centrais
        self.time_system = TimeSystem(config)
        self.world = World(config)
        self.legacy = LegacySystem(config)

        # Persistência (para "Continuar")
        self.save_manager = SaveManager(config)
        
        # Console narrativo
        self.console = Console(config)

        # Offline narrative generator (console + future NPC dialogs)
        self.narrative_agent = NarrativeAgent(config)

        # Full-screen CRT/noise overlay (animated)
        self._crt_overlay = CRTOverlay(accent_color=self.config.COLOR_TEXT)

        # Custom mouse cursor (clock hand)
        self._clock_cursor = ClockCursor(color=self.config.COLOR_TIME, outline=self.config.COLOR_TEXT_DIM)
        try:
            pygame.mouse.set_visible(False)
        except Exception:
            pass

        # Sem persistência por enquanto: a intro é "primeira vez" apenas por sessão.
        self.intro_seen_this_session = False

        # Dice rolling + animated overlay (d20 GIF)
        self.dice_roller = DiceRoller()
        self.dice_overlay = DiceOverlay(self.config)

        # Fluxo de criação (em memória)
        self.pending_class_label: str | None = None
        self.pending_antecedents: dict | None = None

        # Dados de run atual
        self.run_start_label: str | None = None

        # Combat context (filled by exploration / encounters)
        self.combat_active: bool = False
        self.combat_enemy_key: str | None = None
        self.combat_reason: str | None = None
        self.combat_from_node_id: int | None = None
        self.combat_transition_surface: pygame.Surface | None = None
        
        # Personagem atual (None entre runs)
        self.character = None
        
        # Telas
        self.screens = {
            GameState.MENU: MenuScreen(self),
            GameState.OPTIONS: OptionsScreen(self),
            GameState.INTRO: IntroScreen(self),
            GameState.CHARACTER_CREATION: CharacterCreationScreen(self),
            GameState.ANTECEDENTS: AntecedentsScreen(self),
            GameState.EXPLORING: ExplorationScreen(self),
            GameState.COMBAT: CombatScreen(self),
            GameState.DEATH: DeathScreen(self),
        }
        
        # Run atual
        self.current_run = 0

    def begin_combat(self, *, enemy_key: str, reason: str = "", from_node_id: int | None = None) -> None:
        self.combat_enemy_key = str(enemy_key or "").strip() or None
        self.combat_reason = str(reason or "").strip() or None
        self.combat_from_node_id = int(from_node_id) if from_node_id is not None else None

        self.combat_active = True

        # The exploration screen owns the top-half transition; keep current state.
        self.combat_transition_surface = None

    def end_combat(self) -> None:
        self.combat_active = False
        self.combat_enemy_key = None
        self.combat_reason = None
        self.combat_from_node_id = None
        self.combat_transition_surface = None

    def has_save(self) -> bool:
        return self.save_manager.save_exists()

    def reset_for_new_game(self) -> None:
        """Reseta o estado base para um novo jogo (novo personagem/run).

        Regras do projeto:
        - Data inicial sempre começa em Ano 1, Mês 1, Dia 1.
        - Posição só é persistida quando o jogador salva e usa Continuar.
        """
        self.current_run = 0
        self.character = None
        self.pending_class_label = None
        self.pending_antecedents = None
        self.run_start_label = None

        # Tempo inicial do jogo: dia 0 => Ano 1/Mês 1/Dia 1 no formatter.
        self.time_system = TimeSystem(self.config)

        # Mundo de uma run nova.
        self.world = World(self.config)

        # Ao iniciar novo jogo, limpa save antigo (para evitar "Continuar" em run antiga).
        self.save_manager.delete_save()
    
    def run(self):
        """Loop principal do jogo."""
        while self.running:
            # Calcula delta time
            dt = self.clock.tick(self.config.FPS) / 1000.0
            
            # Processa eventos
            self._handle_events()
            
            # Atualiza estado atual
            self._update(dt)
            
            # Renderiza
            self._render()

            # Apresenta na janela real (escala/letterbox)
            self._present()
            
            # Atualiza display
            pygame.display.flip()
    
    def _handle_events(self):
        """Processa eventos do Pygame."""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type in (pygame.VIDEORESIZE, getattr(pygame, "WINDOWSIZECHANGED", object())):
                w = int(getattr(event, "w", 0) or 0)
                h = int(getattr(event, "h", 0) or 0)
                if w > 0 and h > 0:
                    self.window = pygame.display.set_mode((w, h), pygame.RESIZABLE)
                    self._recompute_viewport()
            else:
                # Delega para a tela atual
                current_screen = self.screens.get(self.state)
                if current_screen:
                    try:
                        current_screen.handle_event(self._map_event_to_virtual(event))
                    except Exception as exc:
                        traceback.print_exc()
                        try:
                            self.console.add_line("ERRO: algo quebrou no fluxo.")
                            self.console.add_line(str(exc))
                            self.console.add_line("Voltando ao menu...")
                        except Exception:
                            pass
                        self.change_state(GameState.MENU)
    
    def _update(self, dt: float):
        """Atualiza lógica do jogo."""
        # Atualiza console
        self.console.update(dt)

        # Dice overlay animation
        try:
            self.dice_overlay.update(dt)
        except Exception:
            pass

        # CRT overlay animation
        try:
            self._crt_overlay.update(dt)
        except Exception:
            pass

        # Cursor idle animation
        try:
            self._mouse_virtual_pos = self._window_pos_to_virtual(pygame.mouse.get_pos()) or self._mouse_virtual_pos
            self._clock_cursor.update(dt, self._mouse_virtual_pos)
        except Exception:
            pass
        
        # Atualiza tela atual
        current_screen = self.screens.get(self.state)
        if current_screen:
            try:
                current_screen.update(dt)
            except Exception as exc:
                traceback.print_exc()
                try:
                    self.console.add_line("ERRO: algo quebrou ao atualizar a tela.")
                    self.console.add_line(str(exc))
                    self.console.add_line("Voltando ao menu...")
                except Exception:
                    pass
                self.change_state(GameState.MENU)
        
        # Verifica morte do personagem
        if self.character and self.character.is_dead():
            self.change_state(GameState.DEATH)
    
    def _render(self):
        """Renderiza o jogo."""
        # Limpa tela
        self.screen.fill(self.config.COLOR_BACKGROUND)
        
        # Renderiza tela atual
        current_screen = self.screens.get(self.state)
        if current_screen:
            try:
                current_screen.render(self.screen)
            except Exception as exc:
                traceback.print_exc()
                try:
                    self.console.add_line("ERRO: algo quebrou ao renderizar a tela.")
                    self.console.add_line(str(exc))
                    self.console.add_line("Voltando ao menu...")
                except Exception:
                    pass
                self.change_state(GameState.MENU)
        
        # Console: renderizado apenas na tela de jogo (EXPLORING), dentro do layout da própria tela.

        # Global CRT/noise overlay
        try:
            self._crt_overlay.render(self.screen)
        except Exception:
            pass

        # Dice overlay above the CRT for readability
        try:
            self.dice_overlay.render(self.screen)
        except Exception:
            pass

        # Custom cursor (last, above overlay for readability)
        try:
            self._clock_cursor.render(self.screen, self._mouse_virtual_pos)
        except Exception:
            pass

    def _recompute_viewport(self) -> None:
        """Recalcula escala e viewport para caber a resolução virtual na janela."""
        win_w, win_h = self.window.get_size()
        virt_w, virt_h = self.virtual_size

        if win_w <= 0 or win_h <= 0 or virt_w <= 0 or virt_h <= 0:
            self._scale = 1.0
            self._viewport = pygame.Rect(0, 0, win_w, win_h)
            return

        # Sempre encaixa (FIT) a resolução virtual na janela.
        self._scale = min(win_w / virt_w, win_h / virt_h)
        dst_w = max(1, int(round(virt_w * self._scale)))
        dst_h = max(1, int(round(virt_h * self._scale)))
        off_x = (win_w - dst_w) // 2
        off_y = (win_h - dst_h) // 2
        self._viewport = pygame.Rect(off_x, off_y, dst_w, dst_h)

    def _present(self) -> None:
        """Desenha a superfície virtual na janela real com escala + letterbox."""
        # Background (barras)
        try:
            self.window.fill(self.config.COLOR_BACKGROUND)
        except Exception:
            pass

        if self._viewport.width <= 0 or self._viewport.height <= 0:
            return

        # Escala
        if self._viewport.size == self.virtual_size:
            scaled = self.screen
        else:
            # smoothscale fica melhor para downscale; ok para upscale também.
            scaled = pygame.transform.smoothscale(self.screen, self._viewport.size)

        self.window.blit(scaled, self._viewport.topleft)

    def _window_pos_to_virtual(self, pos: tuple[int, int]) -> tuple[int, int] | None:
        """Converte coordenadas da janela (real) para coordenadas virtuais (UI)."""
        try:
            x, y = int(pos[0]), int(pos[1])
        except Exception:
            return None

        if self._viewport.width <= 0 or self._viewport.height <= 0:
            return None

        if not self._viewport.collidepoint(x, y):
            return None

        vx = (x - self._viewport.x) / max(self._scale, 1e-6)
        vy = (y - self._viewport.y) / max(self._scale, 1e-6)

        virt_w, virt_h = self.virtual_size
        vx_i = max(0, min(virt_w - 1, int(vx)))
        vy_i = max(0, min(virt_h - 1, int(vy)))
        return (vx_i, vy_i)

    def _map_event_to_virtual(self, event: pygame.event.Event) -> pygame.event.Event:
        """Reescreve eventos de mouse para coordenadas virtuais (mantém resto igual)."""
        et = getattr(event, "type", None)
        if et in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            data = dict(getattr(event, "dict", {}) or {})
            if "pos" in data:
                mapped = self._window_pos_to_virtual(data["pos"])
                if mapped is None:
                    # Clique fora da área útil (letterbox): ignora mantendo pos original
                    return event
                data["pos"] = mapped
                # Alguns handlers usam x/y
                data["x"], data["y"] = mapped
            return pygame.event.Event(et, data)

        return event

    def get_mouse_pos(self) -> tuple[int, int]:
        """Posição do mouse em coordenadas virtuais (para hover/cliques)."""
        return self._mouse_virtual_pos

    def set_ui_scale(self, scale: float | None) -> None:
        """Define escala de UI.

        Interpretação:
        - 1.0 => usa a resolução virtual base (1280x720)
        - < 1.0 => UI menor (aumenta resolução virtual e encaixa na tela)
        - > 1.0 => UI maior (reduz resolução virtual e encaixa na tela)
        """
        if scale is None:
            self._ui_scale_choice = None
            target_scale = 1.0
        else:
            target_scale = float(scale)
            if target_scale <= 0:
                target_scale = 1.0
            # Evita valores extremos que estouram memória/ficam ilegíveis.
            target_scale = max(0.5, min(2.0, target_scale))
            self._ui_scale_choice = target_scale

        bw, bh = self.base_virtual_size
        # UI menor => virtual maior (dividir). UI maior => virtual menor.
        new_w = max(320, int(round(bw / target_scale)))
        new_h = max(240, int(round(bh / target_scale)))
        new_size = (new_w, new_h)

        if new_size != self.virtual_size:
            self.virtual_size = new_size
            self.screen = pygame.Surface(self.virtual_size, flags=pygame.SRCALPHA)

        self._recompute_viewport()

    def get_ui_scale(self) -> float | None:
        return self._ui_scale_choice

    def request_dice_roll(
        self,
        *,
        sides: int = 20,
        count: int = 1,
        add: int = 0,
        subtract: int = 0,
        random_adjust: int | tuple[int, int] | None = None,
        extra_dice: list[tuple[int, int]] | None = None,
    ):
        """Roll dice and show the animated overlay.

        Args:
            sides: die sides (4, 6, 8, 10, 12, 20; but any is allowed)
            count: number of dice of the base type
            add/subtract: constant modifiers
            random_adjust: int N => [-N, +N] or (lo, hi)
            extra_dice: list of (sides, count)

        Returns:
            DiceRollResult
        """
        extras = None
        if extra_dice:
            extras = [DiceSpec(sides=int(s), count=int(c)) for (s, c) in extra_dice]

        result = self.dice_roller.roll(
            sides=int(sides),
            count=int(count),
            add=int(add),
            subtract=int(subtract),
            random_adjust=random_adjust,
            extra_dice=extras,
            allow_any_sides=True,
        )

        try:
            self.dice_overlay.request_roll(die_sides=result.die_sides, total=result.total, over_max=result.over_max)
        except Exception:
            pass

        return result

    def start_flow_new_game(self):
        """Menu action: start a new game, showing intro only the first time."""
        self.reset_for_new_game()
        if self.intro_seen_this_session:
            self.change_state(GameState.CHARACTER_CREATION)
        else:
            self.change_state(GameState.INTRO)

    def continue_game(self) -> None:
        data = self.save_manager.load_game()
        if not data:
            self.console.add_line("Nenhum save encontrado.")
            return

        try:
            from entities.character import Character
            from core.config import CharacterClass

            ch = data.get("character") or {}
            name = ch.get("name") or "Viajante"
            class_raw = ch.get("class") or "ERRANTE"
            background = ch.get("background") or "errante"
            initial_age_years = int(ch.get("initial_age_years") or 15)

            # Reconstrói personagem mínimo.
            cc = (
                CharacterClass[class_raw]
                if isinstance(class_raw, str) and class_raw in CharacterClass.__members__
                else self.save_manager.parse_character_class(str(class_raw))
            )

            character = Character(
                name=name,
                char_class=cc,
                background=background,
                initial_age=initial_age_years,
                config=self.config,
            )

            # Retrato: carregar seed/id do save (ou gerar se faltar)
            portrait = data.get("portrait") or {}
            try:
                character.portrait_id = portrait.get("id") or ch.get("portrait_id")
                character.portrait_seed = int(portrait.get("seed") or ch.get("portrait_seed") or 0) or None
            except Exception:
                character.portrait_seed = None

            self._ensure_character_portrait(character, force_new=False)

            # Restaura tempo pessoal (se existir)
            pt = data.get("personal_time") or {}
            if hasattr(character, "personal_time"):
                if "age_days" in pt:
                    character.personal_time.age_days = int(pt["age_days"])
                if "days_lived_this_run" in pt:
                    character.personal_time.days_lived_this_run = int(pt["days_lived_this_run"])
                # Reaplica modificadores por idade
                try:
                    character._update_age_modifiers()
                    character.max_health = character._calculate_max_health()
                    character.health = min(character.health, character.max_health)
                except Exception:
                    pass

            # Restaura tempo do mundo
            world_time = data.get("world_time") or {}
            if "total_days" in world_time:
                self.time_system.total_days = int(world_time["total_days"])

            # Restaura run e posição
            self.current_run = int(data.get("run") or 1)
            self.character = character

            self.run_start_label = None

            # Ajusta mundo e mapa
            self.world.prepare_for_run(self.current_run)
            self.change_state(GameState.EXPLORING)

            node_id = int((data.get("map") or {}).get("current_node_id") or 0)
            scr = self.screens.get(GameState.EXPLORING)
            if scr and hasattr(scr, "set_current_node"):
                scr.set_current_node(node_id)

            self.console.add_line("Run carregada.")
        except Exception as exc:
            traceback.print_exc()
            self.console.add_line("Falha ao carregar save.")
            self.console.add_line(str(exc))
            self.change_state(GameState.MENU)

    def save_current_game(self) -> None:
        if not self.character:
            self.console.add_line("Nada para salvar.")
            return

        # Descobre posição atual do mapa via tela.
        node_id = 0
        scr = self.screens.get(GameState.EXPLORING)
        if scr and hasattr(scr, "get_current_node"):
            node_id = int(scr.get_current_node() or 0)

        payload = {
            "run": int(self.current_run or 1),
            "world_time": {
                "total_days": int(getattr(self.time_system, "total_days", 0)),
            },
            "personal_time": {
                "age_days": int(getattr(self.character.personal_time, "age_days", 15 * 365)),
                "days_lived_this_run": int(getattr(self.character.personal_time, "days_lived_this_run", 0)),
            },
            "character": {
                "name": getattr(self.character, "name", "Viajante"),
                "class": getattr(getattr(self.character, "char_class", None), "name", "ERRANTE"),
                "background": getattr(self.character, "background_key", "errante"),
                "initial_age_years": 15,
            },
            "portrait": {
                "id": getattr(self.character, "portrait_id", None),
                "seed": getattr(self.character, "portrait_seed", None),
                "path": getattr(self.character, "portrait_path", None),
            },
            "map": {
                "current_node_id": node_id,
            },
        }

        self.save_manager.save_game(payload)
        self.console.add_line("Jogo salvo.")
    
    def change_state(self, new_state: GameState):
        """Muda o estado do jogo."""
        old_state = self.state
        self.state = new_state
        
        # Notifica telas
        old_screen = self.screens.get(old_state)
        if old_screen:
            old_screen.on_exit()
        
        new_screen = self.screens.get(new_state)
        if new_screen:
            new_screen.on_enter()
    
    def start_new_run(self, character):
        """Inicia uma nova run com um personagem."""
        self.current_run += 1
        self.character = character

        # Data inicial do jogo: não avança entre runs aqui.
        
        # Regenera partes do mapa
        self.world.prepare_for_run(self.current_run)
        
        # Mensagem no console
        self.console.add_line(f"Run #{self.current_run}")
        self.console.add_line(f"{character.name} entra no mundo.")
        self.console.add_line(f"Idade: {character.age} anos.")
        if self.pending_antecedents:
            start = self.pending_antecedents.get("start")
            desire = self.pending_antecedents.get("desire")
            achievement = self.pending_antecedents.get("achievement")
            if start:
                self.console.add_line(f"Começo: {start}")
                self.run_start_label = str(start)
            if desire:
                self.console.add_line(f"Desejo: {desire}")
            if achievement:
                self.console.add_line(f"Conquista: {achievement}")
        self.console.add_line("")

        # Limpa pendências do criador
        self.pending_class_label = None
        self.pending_antecedents = None
        
        # Muda para exploração
        self.change_state(GameState.EXPLORING)

    def start_run_from_pending(self) -> None:
        """Finaliza o fluxo de criação usando escolhas em memória."""
        from entities.character import Character

        label = (self.pending_class_label or "Aventureiro").lower()
        # Map UI classes to internal CharacterClass (keep rest of game stable).
        from core.config import CharacterClass

        if label == "aventureiro":
            cc = CharacterClass.ERRANTE
        elif label == "estudioso":
            cc = CharacterClass.ERUDITO
        elif label == "bruto":
            cc = CharacterClass.GUERREIRO
        else:
            cc = CharacterClass.ERRANTE

        # Requisito: idade inicial sempre 15.
        age = 15
        character = Character(
            name="Viajante",
            char_class=cc,
            background="errante",
            initial_age=age,
            config=self.config,
        )

        # Novo personagem => novo retrato (mas determinístico via seed armazenado).
        # Força regeneração para refletir mudanças no gerador durante desenvolvimento.
        self._ensure_character_portrait(character, force_new=True)
        self.start_new_run(character)
        # Garantia: após antecedentes, sempre cai na tela de jogo.
        if self.state != GameState.EXPLORING:
            self.change_state(GameState.EXPLORING)
    
    def end_run(self):
        """Finaliza a run atual."""
        if self.character:
            # Calcula legado
            legacy_data = self.legacy.calculate_legacy(self.character, self.world)
            
            # Aplica legado (se houver impacto suficiente)
            if legacy_data.get("impact", 0) >= self.config.LIMIAR_LEGADO:
                self.legacy.save_legacy(legacy_data)
                self.console.add_line("Algo ecoa além do fim.")
            else:
                self.console.add_line("Nada permanece.")
            
            # Limpa personagem
            self.character = None

    def _ensure_character_portrait(self, character, force_new: bool) -> None:
        """Disable random portrait generation; always use the shipped placeholder."""
        try:
            placeholder = os.path.join("assets", "portraits", "portrait.png")
        except Exception:
            placeholder = "assets/portraits/portrait.png"

        # Keep save compatibility fields deterministic.
        if not getattr(character, "portrait_id", None):
            character.portrait_id = "placeholder"
        if getattr(character, "portrait_seed", None) is None:
            character.portrait_seed = 0

        try:
            character.portrait_path = placeholder if os.path.exists(placeholder) else None
        except Exception:
            character.portrait_path = None
    
    def pass_time(self, days: int = 1):
        """
        Avança o tempo.
        O tempo é o protagonista - toda ação tem custo.
        """
        if self.character:
            self.time_system.advance(days)
            self.character.age_days(days)
            
            # O mundo também avança
            self.world.advance_time(days)
