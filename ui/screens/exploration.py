from __future__ import annotations

import hashlib
import math
import os
import random
import pygame

from ui.attribute_icons import ICONS
from ui.deco import draw_art_deco_frame

from core.config import GameState
from ui.world_map import WorldMap
from systems.npc_forge import DialogueState, NPC, NPCForge
from entities.enemy import EnemyFactory


class ExplorationScreen:
    def __init__(self, game):
        self.game = game
        self._font_title = None
        self._font_body = None
        self._font_date_world = None
        self._font_date_run = None
        self._font_clock_main = None
        self._font_clock_sub = None
        self._font_icon_num = None
        self._font_bar_value = None
        # Ground map image lives in assets/sprites.
        self._map = WorldMap(image_path="assets/sprites/mapa.jpeg", node_count=360, seed=1337)
        self._map_zoom = 2.2
        self._visible_radius = 0.30
        self._visible_max = 3
        self._last_node = self._map.current_node_id
        self._reveal_all_nodes: bool = False

        # Smooth movement: animate player between nodes instead of teleporting.
        self._move_active: bool = False
        self._move_from_node: int = int(self._map.current_node_id)
        self._move_to_node: int = int(self._map.current_node_id)
        self._move_start_ms: int = 0
        # Slower travel by default; actual duration is re-computed per hop.
        self._move_duration_ms: int = 1400

        # Night sweep overlay over the ground while moving (cached per size)
        self._night_grad_cache: dict[tuple[int, int, int], pygame.Surface] = {}

        # Clouds intentionally disabled for now.

        # Sky (top half of map): tiled with wrap.
        self._sky_path: str = "assets/sprites/ceu.jpeg"
        self._sky_base: pygame.Surface | None = None
        self._sky_rot: pygame.Surface | None = None
        self._sky_scaled_by_width: dict[int, pygame.Surface] = {}
        self._sky_scroll_base_px: int = 0
        self._sky_scroll_move_start_px: int = 0
        self._sky_cycle_px: int = 0

        # Celestial sprites pinned to the sky texture (move with the sky scroll)
        self._sky_sun_path: str = "assets/sprites/sol.png"
        self._sky_moon_path: str = "assets/sprites/lua.png"
        self._sky_sun_base: pygame.Surface | None = None
        self._sky_moon_base: pygame.Surface | None = None
        self._sky_sun_scaled_by_width: dict[int, pygame.Surface] = {}
        self._sky_moon_scaled_by_width: dict[int, pygame.Surface] = {}

        # Fixed anchors in the sky tile (0..1). Y is chosen so sun starts visible; moon starts below.
        self._sky_sun_anchor_norm: tuple[float, float] = (0.5, 0.01)
        self._sky_moon_anchor_norm: tuple[float, float] = (0.22, 0.5)

        # NPC/event state (simple node-based encounters)
        self._npc_forge = NPCForge(seed=1337)
        self._npc_by_node: dict[int, NPC] = {}
        self._npc_seen_nodes: set[int] = set()
        # Quick dice roll (F6) default; can be changed via think command /dado d10
        self._quick_roll_sides: int = 20
        self._active_npc_node: int | None = None
        self._active_npc: NPC | None = None
        self._dialogue_by_node: dict[int, DialogueState] = {}

        # Portrait cache
        self._portrait_placeholder_path: str = "assets/portraits/portrait.png"
        self._portrait_placeholder_surf: pygame.Surface | None = None

        # (env portrait intentionally not implemented yet)

        # UI: modal buttons + current modal
        self._modal: str | None = None
        self._modal_rect: pygame.Rect | None = None
        self._modal_close_rect: pygame.Rect | None = None
        self._modal_button_rects: dict[str, pygame.Rect] = {}

        # Extortion encounter (no combat system yet)
        self._extortion_node_id: int | None = None
        self._extortion_active: bool = False

        # Combat overlay (top-half only)
        self._combat_active: bool = False
        self._combat_enemy_key: str | None = None
        self._combat_enemy_name: str = "Inimigo"
        self._combat_enemy_hp: int = 1
        self._combat_enemy_max_hp: int = 1
        self._combat_turn: str = "player"  # player | enemy
        self._combat_dc_attack: int = 15
        self._combat_dc_defend: int = 15
        self._combat_transition_from: pygame.Surface | None = None
        self._combat_transition_start_ms: int = 0
        self._combat_transition_ms: int = 520
        self._last_map_snapshot: pygame.Surface | None = None

        # Combat UX: anti-spam + floaters + bar ripple
        self._combat_action_lock_until_ms: int = 0
        self._combat_action_pending: bool = False
        self._combat_floaters: list[dict] = []
        self._combat_enemy_bar_rect: pygame.Rect | None = None
        self._player_bar_rects: dict[str, pygame.Rect] = {}

        self._last_resource_values: dict[str, int] = {"pv": -1, "pe": -1, "pf": -1, "enemy_hp": -1}
        self._bar_ripples: dict[str, dict] = {}

    def on_enter(self) -> None:
        self.game.console.add_line("Exploração")
        self.game.console.add_line("ESPAÇO: pular texto / passar 1 dia | ↑/↓: modo fala/faz/pensa | TAB: autocomplete | F5: salvar | F6: rolar dado rápido | ESC: menu")

        # Reset portrait cache (placeholder only)
        self._portrait_placeholder_surf = None

        # Clouds intentionally disabled for now.

        # Rebuild node layout to match the current map image extent.
        try:
            self._map.remap(node_count=360)
        except Exception:
            pass

        # Starting node depends on character creation choice ("onde começar").
        start_label = getattr(self.game, "run_start_label", None)
        if start_label:
            try:
                self._map.current_node_id = self._map.pick_start_node_for_start_label(str(start_label))
                self._last_node = self._map.current_node_id
            except Exception:
                pass

        # Minimal quest state (used for NPC motivations/rumors).
        self._ensure_bandit_quest()

        # (Re)build node NPC placements deterministically each time we enter.
        self._npc_by_node = self._build_npc_placements()
        self._npc_seen_nodes = set()
        self._active_npc_node = None
        self._active_npc = None
        self._dialogue_by_node = {}
        self._extortion_node_id = None
        self._extortion_active = False

        # Combat overlay state
        self._combat_active = False
        self._combat_enemy_key = None
        self._combat_transition_from = None
        self._last_map_snapshot = None
        self._combat_action_lock_until_ms = 0
        self._combat_action_pending = False
        try:
            self.game.console.clear_action_button()
        except Exception:
            pass

        # Movement animation state
        self._move_active = False
        self._move_from_node = int(getattr(self._map, "current_node_id", 0))
        self._move_to_node = int(getattr(self._map, "current_node_id", 0))
        self._move_start_ms = 0
        self._sky_scroll_base_px = 0
        self._sky_scroll_move_start_px = 0
        self._sky_cycle_px = 0

        # Sky caches (in case code/assets changed between runs)
        self._sky_base = None
        self._sky_rot = None
        try:
            self._sky_scaled_by_width.clear()
        except Exception:
            self._sky_scaled_by_width = {}

        # Celestial caches
        self._sky_sun_base = None
        self._sky_moon_base = None
        try:
            self._sky_sun_scaled_by_width.clear()
        except Exception:
            self._sky_sun_scaled_by_width = {}
        try:
            self._sky_moon_scaled_by_width.clear()
        except Exception:
            self._sky_moon_scaled_by_width = {}

        # Clouds intentionally disabled for now.

    def on_exit(self) -> None:
        try:
            self.game.console.clear_action_button()
        except Exception:
            pass

        try:
            if getattr(self.game, "combat_active", False):
                self.game.end_combat()
        except Exception:
            pass

        self._combat_active = False
        return

    def _current_place_ctx(self) -> tuple[str, str, str, str]:
        """(display_name, territory, place_type, where) for the current node."""
        try:
            node_id = int(getattr(self._map, "current_node_id", 0))
        except Exception:
            node_id = 0

        display_name = ""
        territory = ""
        place_type = ""
        try:
            display_name = self._map.get_node_display_name(node_id)
            territory = self._map.get_node_territory(node_id)
            place_type = self._map.get_node_place_type(node_id)
        except Exception:
            display_name = ""
        where = (display_name or place_type or "aqui").strip()
        return str(display_name), str(territory), str(place_type), str(where)

    def _node_resource_hints(self, node_id: int) -> list[str]:
        """Lightweight resource hints for /visao.

        The game doesn't have a full resource system yet, so we provide
        deterministic "hints" based on the node's territory/place_type.
        """
        try:
            info = self._map.get_node_info(int(node_id))
        except Exception:
            info = None

        territory = (getattr(info, "territory", "") or "").lower() if info else ""
        place_type = (getattr(info, "place_type", "") or "").lower() if info else ""

        hints: list[str] = []
        if "ferro" in territory:
            hints += ["sucata", "metal velho"]
        if "carv" in territory:
            hints += ["carvão", "cinzas"]
        if "sal" in territory:
            hints += ["sal bruto"]
        if "vidro" in territory:
            hints += ["cacos", "vidro fosco"]
        if "névo" in territory or "bruma" in territory:
            hints += ["condensado", "resíduo"]

        if "ru" in place_type:
            hints += ["fragmentos", "relíquias"]
        if "porto" in place_type:
            hints += ["peças", "cabos"]
        if "refú" in place_type:
            hints += ["suprimentos", "ferramentas"]

        # Deterministic trimming: keep 3 max.
        out: list[str] = []
        for h in hints:
            if h not in out:
                out.append(h)
        if not out:
            out = ["fragmentos", "poeira", "eco"]
        return out[:3]

    def _system_dialogue_reply(self, *, mode: str, player_text: str, intent: str, topics: set[str]) -> list[str]:
        agent = getattr(self.game, "narrative_agent", None)
        gen = getattr(agent, "generate_dialogue", None) if agent is not None else None

        display_name, territory, place_type, where = self._current_place_ctx()
        world_days = int(getattr(self.game.time_system, "total_days", 0))
        seed = self._stable_seed(f"sys:{mode}:{world_days}:{where}:{intent}:{player_text}")

        if callable(gen):
            try:
                lines = gen(
                    {
                        "mode": f"player_{mode}",
                        "intent": intent,
                        "topics": set(topics),
                        "tone": "melancólico",
                        "emotion": "calma",
                        "place_type": place_type,
                        "territory": territory,
                        "display_name": display_name or where,
                        "player_text": player_text,
                        "history": [],
                    },
                    seed=int(seed),
                    max_lines=2,
                )
                if isinstance(lines, list):
                    out = [str(x).strip() for x in lines if str(x).strip()]
                    if out:
                        return out
            except Exception:
                pass

        # Fallback: deterministic minimal responses.
        if mode == "think":
            return ["Você junta as ideias. Nada responde." if player_text else "Silêncio."]
        if mode == "do":
            return ["O mundo aceita a ação sem comentar."]
        return ["As palavras ficam no ar."]

    def _print_player_line(self, *, mode: str, player_text: str) -> None:
        mode = str(mode or "say").strip().lower()
        if mode == "think":
            prefix = "Você pensa"
            pcolor = self.game.config.COLOR_TIME
        elif mode == "do":
            prefix = "Você faz"
            pcolor = self.game.config.COLOR_DANGER
        else:
            prefix = "Você"
            pcolor = self.game.config.COLOR_TEXT

        if player_text:
            self.game.console.add_line(f"{prefix}: {player_text}", color=pcolor)
        else:
            self.game.console.add_line(f"{prefix}: …", color=self.game.config.COLOR_TEXT_DIM)

    def _handle_think_command(self, player_text: str) -> bool:
        txt = (player_text or "").strip().lower()
        if not txt:
            return False

        if txt.startswith("/ajuda"):
            self.game.console.add_line("Sistema: Comandos disponíveis:", color=self.game.config.COLOR_TEXT)
            self.game.console.add_line("- /ajuda", color=self.game.config.COLOR_TEXT_DIM)
            self.game.console.add_line("- /dado d20  (ou /dado 20)", color=self.game.config.COLOR_TEXT_DIM)
            self.game.console.add_line("- /visao", color=self.game.config.COLOR_TEXT_DIM)
            self.game.console.add_line("Sistema: Perguntas úteis:", color=self.game.config.COLOR_TEXT)
            self.game.console.add_line("- 'Quais ações posso tomar aqui?'", color=self.game.config.COLOR_TEXT_DIM)
            self.game.console.add_line("- 'Onde estou?' / 'O que é este lugar?'", color=self.game.config.COLOR_TEXT_DIM)
            self.game.console.add_line("- 'O que fazer agora?'", color=self.game.config.COLOR_TEXT_DIM)
            self.game.console.add_line("- 'Como rolar dados?'", color=self.game.config.COLOR_TEXT_DIM)
            return True

        if txt.startswith("/visao"):
            # Toggle full-vision on the map (debug/cheat view).
            self._reveal_all_nodes = not bool(getattr(self, "_reveal_all_nodes", False))

            if not bool(self._reveal_all_nodes):
                self.game.console.add_line(
                    "Sistema: Visão total desativada.",
                    color=self.game.config.COLOR_TEXT_DIM,
                )
                return True

            try:
                total = int(len(getattr(self._map, "nodes", []) or []))
            except Exception:
                total = 0

            try:
                node_id = int(getattr(self._map, "current_node_id", 0) or 0)
            except Exception:
                node_id = 0

            try:
                info = self._map.get_node_info(node_id)
            except Exception:
                info = None

            self.game.console.add_line(
                f"Sistema: Visão total ativada. Nodes existentes: {total}",
                color=self.game.config.COLOR_SUCCESS,
            )

            try:
                n = self._map.nodes[int(node_id)]
                nn = int(len(getattr(n, "neighbors", []) or []))
                pos = f"({float(n.x):.3f}, {float(n.y):.3f})"
            except Exception:
                nn = 0
                pos = "(?, ?)"

            if info is not None:
                self.game.console.add_line(
                    f"Sistema: Node atual #{int(getattr(info, 'node_id', node_id))} | Área {int(getattr(info, 'area_id', -1))} | {getattr(info, 'place_type', '')} — {getattr(info, 'display_name', '')}",
                    color=self.game.config.COLOR_TEXT,
                )
                terr = str(getattr(info, "territory", "") or "").strip()
                if terr:
                    self.game.console.add_line(f"Sistema: Território: {terr}", color=self.game.config.COLOR_TEXT_DIM)
            else:
                self.game.console.add_line(f"Sistema: Node atual #{node_id}", color=self.game.config.COLOR_TEXT)

            self.game.console.add_line(f"Sistema: Vizinhos: {nn} | Posição: {pos}", color=self.game.config.COLOR_TEXT_DIM)
            resources = self._node_resource_hints(node_id)
            self.game.console.add_line(
                f"Sistema: Recursos (hints): {', '.join(resources)}",
                color=self.game.config.COLOR_TEXT_DIM,
            )
            return True

        if txt.startswith("/dado"):
            import re

            m = re.search(r"/dado\s+d?(\d+)", txt)
            if m:
                sides = int(m.group(1))
                if 2 <= sides <= 100:
                    self._quick_roll_sides = sides
                    self.game.console.add_line(
                        f"Sistema: Você ajusta o dado rápido (F6) para d{sides}.",
                        color=self.game.config.COLOR_SUCCESS,
                    )
                else:
                    self.game.console.add_line(
                        "Sistema: Escolha um dado entre d2 e d100.",
                        color=self.game.config.COLOR_TEXT_DIM,
                    )
            else:
                self.game.console.add_line(
                    "Sistema: Use /dado d20 (ou /dado 20).",
                    color=self.game.config.COLOR_TEXT_DIM,
                )
            return True

        return False

    def _start_free_input(self) -> None:
        def on_submit(player_text: str) -> None:
            player_text = (player_text or "").strip()
            try:
                mode = str(self.game.console.get_player_mode() or "say").strip().lower()
            except Exception:
                mode = "say"

            self._print_player_line(mode=mode, player_text=player_text)

            # Intent/topics via the same deterministic analyzer used for NPC dialogue.
            try:
                intent, topics = self._npc_forge.analyze_player_intent(player_text)
            except Exception:
                intent, topics = ("statement", set())

            if mode == "think":
                if self._handle_think_command(player_text):
                    return

                # Non-command: procedural system reply.
                lines = self._system_dialogue_reply(mode="think", player_text=player_text, intent=intent, topics=topics)
                for ln in lines:
                    self.game.console.add_line(f"Sistema: {ln}", color=self.game.config.COLOR_TEXT_DIM)
                return

            if mode == "do":
                # Lightweight action interpretation outside NPC encounters.
                low = (player_text or "").lower()
                is_attack = any(k in low for k in ("ataco", "atacar", "ataque", "mato", "matar", "agredo", "bato"))
                if is_attack:
                    self.game.console.add_line(
                        "Sistema: Você tenta partir para a violência, mas não há alvo aqui.",
                        color=self.game.config.COLOR_TEXT_DIM,
                    )
                    return

                lines = self._system_dialogue_reply(mode="do", player_text=player_text, intent=intent, topics=topics)
                for ln in lines:
                    self.game.console.add_line(f"Sistema: {ln}", color=self.game.config.COLOR_TEXT_DIM)
                return

            # SAY outside NPC: use the same procedural dialogue system as a world-facing echo.
            lines = self._system_dialogue_reply(mode="say", player_text=player_text, intent=intent, topics=topics)
            for ln in lines:
                self.game.console.add_line(f"Sistema: {ln}", color=self.game.config.COLOR_TEXT_DIM)

        self.game.console.start_input(on_submit=on_submit, prompt="> ")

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

        # Dates: slightly different sizes for hierarchy (world > run)
        if self._font_date_world is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_date_world = pygame.font.SysFont(font_name, 50, bold=True)
        if self._font_date_run is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_date_run = pygame.font.SysFont(font_name, 30, bold=True)

        # Bottom-right clock (Windows-like): smaller than header dates.
        if self._font_clock_main is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_clock_main = pygame.font.SysFont(font_name, 18, bold=True)
        if self._font_clock_sub is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_clock_sub = pygame.font.SysFont(font_name, 14, bold=True)

        # Slightly smaller font for hover values inside resource bars (e.g. 30/35).
        if self._font_bar_value is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_bar_value = pygame.font.SysFont(font_name, 22, bold=True)

        # Slightly larger font for hover numbers on attribute icons.
        if self._font_icon_num is None:
            font_name = None
            for candidate in getattr(self.game.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font_icon_num = pygame.font.SysFont(font_name, 30)

    def _stable_seed(self, text: str) -> int:
        # Avoid platform-specific kwargs; determinism is what we need here.
        h = hashlib.md5(str(text).encode("utf-8")).digest()
        return int.from_bytes(h[:4], "little", signed=False)

    def _ensure_bandit_quest(self) -> None:
        # Keep it deterministic per map seed + run, but store it on the game.
        try:
            existing = getattr(self.game, "quest_bandit", None)
            if isinstance(existing, dict) and existing.get("map_seed") == self._map.seed:
                return
        except Exception:
            pass

        node_ids = list(range(len(self._map.nodes)))
        if not node_ids:
            return

        run_no = int(getattr(self.game, "current_run", 0) or 0)
        rng = random.Random(self._stable_seed(f"quest_bandit:{self._map.seed}:{run_no}"))

        candidates = [i for i in node_ids if int(i) != int(self._map.current_node_id)]
        target_id = int(rng.choice(candidates or node_ids))

        try:
            target_name = self._map.get_node_display_name(target_id)
            target_terr = self._map.get_node_territory(target_id)
            target_type = self._map.get_node_place_type(target_id)
        except Exception:
            target_name, target_terr, target_type = ("", "", "")

        try:
            setattr(
                self.game,
                "quest_bandit",
                {
                    "map_seed": self._map.seed,
                    "target_node_id": int(target_id),
                    "target_name": str(target_name),
                    "target_territory": str(target_terr),
                    "target_place_type": str(target_type),
                },
            )
        except Exception:
            pass

    def _build_npc_placements(self) -> dict[int, NPC]:
        """Assign a small set of NPCs to nodes (deterministic)."""
        node_ids = list(range(len(self._map.nodes)))
        if not node_ids:
            return {}

        # A few NPCs across the map; keep it sparse.
        count = max(6, min(12, len(node_ids) // 18))
        rng = random.Random(self._stable_seed(f"npc_layout:{self._map.seed}:{len(node_ids)}"))
        chosen = rng.sample(node_ids, k=min(count, len(node_ids)))

        placements: dict[int, NPC] = {}

        quest = None
        try:
            q = getattr(self.game, "quest_bandit", None)
            if isinstance(q, dict) and q.get("map_seed") == self._map.seed:
                quest = q
        except Exception:
            quest = None

        informant_assigned = False
        for i, nid in enumerate(chosen):
            npc_seed = self._stable_seed(f"npc:{self._map.seed}:{nid}")
            npc = self._npc_forge.forge(seed=int(npc_seed))

            # Assign a motivation: some NPCs carry actionable info.
            if quest is not None:
                should_inform = (not informant_assigned) or (rng.random() < 0.35)
                if should_inform:
                    facts = {
                        "bandit_last_seen_node_id": int(quest.get("target_node_id", -1)),
                        "bandit_last_seen_name": str(quest.get("target_name", "")),
                        "bandit_last_seen_territory": str(quest.get("target_territory", "")),
                        "bandit_last_seen_place_type": str(quest.get("target_place_type", "")),
                    }
                    npc = self._npc_forge.with_motivation(npc, motivation="bandit_rumor", facts=facts)
                    informant_assigned = True

            placements[int(nid)] = npc

        # Ensure one aggressive/extortion NPC exists (deterministic per map seed + run).
        try:
            run_no = int(getattr(self.game, "current_run", 0) or 0)
        except Exception:
            run_no = 0
        rng_m = random.Random(self._stable_seed(f"npc_mugger:{self._map.seed}:{run_no}:{len(node_ids)}"))
        candidates = [i for i in node_ids if int(i) != int(getattr(self._map, "current_node_id", 0))]
        mugger_node = int(rng_m.choice(candidates or node_ids))
        mugger_seed = self._stable_seed(f"npc_mugger:{self._map.seed}:{mugger_node}:{run_no}")
        mugger = self._npc_forge.forge_aggressive(seed=int(mugger_seed))
        mugger = self._npc_forge.with_motivation(mugger, motivation="mugger", facts={"demand_gold": 2})
        placements[mugger_node] = mugger

        return placements

    def _extortion_blink_on(self) -> bool:
        try:
            return (pygame.time.get_ticks() // 320) % 2 == 0
        except Exception:
            return True

    def _trigger_game_over(self, reason: str) -> None:
        # Stash a short reason for the death screen.
        try:
            setattr(self.game, "last_death_reason", str(reason or ""))
        except Exception:
            pass

        if self.game.character:
            try:
                self.game.character.take_damage(int(getattr(self.game.character, "health", 9999) or 9999))
            except Exception:
                pass

        try:
            self.game.change_state(GameState.DEATH)
        except Exception:
            pass

    def _player_attr(self, key: str) -> int:
        ch = getattr(self.game, "character", None)
        if ch is None:
            return 10
        try:
            return int(ch.get_attribute(str(key)))
        except Exception:
            return 10

    def _resolve_extortion_decision(self, *, mode: str, player_text: str, npc: NPC, node_id: int) -> bool:
        """Returns True if the extortion encounter was resolved (success or combat started)."""
        txt = (player_text or "").strip()
        low = txt.lower()
        mode = str(mode or "say").strip().lower()

        social = self._player_attr("charisma")
        physical = self._player_attr("strength")
        mental = self._player_attr("wisdom")

        def roll_check(*, label: str, add: int) -> bool:
            res = self.game.request_dice_roll(sides=20, add=int(add))
            die = 0
            try:
                die = int(res.rolls[0])
            except Exception:
                die = int(res.total)
            total = int(res.total)
            self.game.console.add_line(f"Teste: {label} => d20({die}) + {int(add)} = {total} (precisa > 15)")
            return bool(total > 15)

        # Player chooses to fight.
        if mode == "do":
            is_attack = any(k in low for k in ("ataco", "atacar", "ataque", "mato", "matar", "agredo", "bato", "brigo", "luto"))
            if is_attack:
                try:
                    self._npc_by_node.pop(int(node_id), None)
                except Exception:
                    pass
                self._extortion_active = False
                self._extortion_node_id = None
                self._active_npc_node = None
                self._active_npc = None
                self.game.console.add_line("Sistema: Você parte para a violência.", color=self.game.config.COLOR_DANGER)
                try:
                    self.game.begin_combat(enemy_key="bandido", reason="Extorsão virou combate", from_node_id=int(node_id))
                except Exception:
                    pass
                return True

        # --- Convencer ---
        convince_explicit = (mode == "do" and low in ("convencer", "convenca", "convenca-o", "convencer ele", "convencer o"))
        convince_described = any(k in low for k in ("me deixe", "me deixa", "deixe-me", "deixa eu", "por favor", "eu te dou", "dou ", "moeda", "ouro", "sou pai", "sou mãe", "crianç", "famí", "famil"))

        if "convenc" in low or convince_explicit or convince_described:
            mod = social if not convince_explicit else (social // 2)
            ok = roll_check(label="Convencer", add=mod)
            if ok:
                self.game.console.add_line("Sistema: Ele hesita… e recua. Você passa.", color=self.game.config.COLOR_SUCCESS)
                try:
                    self._npc_by_node.pop(int(node_id), None)
                except Exception:
                    pass
                self._extortion_active = False
                self._extortion_node_id = None
                self._active_npc_node = None
                self._active_npc = None
                return True

            self.game.console.add_line("Sistema: A tentativa falha. Ele se irrita.", color=self.game.config.COLOR_DANGER)
            try:
                self._npc_by_node.pop(int(node_id), None)
            except Exception:
                pass
            self._extortion_active = False
            self._extortion_node_id = None
            self._active_npc_node = None
            self._active_npc = None
            try:
                self.game.begin_combat(enemy_key="bandido", reason="Falha ao convencer", from_node_id=int(node_id))
            except Exception:
                pass
            return True

        # --- Intimidar (3 categorias) ---
        intimidate_explicit = (mode == "do" and low in ("intimidar", "intimida", "ameaçar", "ameacar"))
        intimidate_any = ("intimid" in low) or ("amea" in low) or any(k in low for k in ("eu te mato", "vou te matar", "te destruo", "cala a boca"))

        phys_markers = ("arma", "lâmina", "lamina", "faca", "espada", "punhal", "pescoç", "pescoc", "encosto", "aponto", "corto", "cortar")
        mental_markers = ("palavra", "maldição", "maldicao", "magia", "conjuro", "explod", "te apago", "te quebro")

        is_phys = any(m in low for m in phys_markers)
        is_mental = any(m in low for m in mental_markers) or ("insulto" in self._npc_forge.analyze_player_intent(txt)[1] if txt else False)

        if intimidate_explicit or intimidate_any or is_phys or is_mental:
            if intimidate_explicit and not (is_phys or is_mental):
                add = social // 2
                label = "Intimidar (genérico)"
            elif is_phys:
                add = social + (physical // 2)
                label = "Intimidar (físico)"
            elif is_mental:
                add = social + (mental // 2)
                label = "Intimidar (mental)"
            else:
                add = social // 2
                label = "Intimidar (genérico)"

            ok = roll_check(label=label, add=add)
            if ok:
                self.game.console.add_line("Sistema: Ele recua, assustado. Você passa.", color=self.game.config.COLOR_SUCCESS)
                try:
                    self._npc_by_node.pop(int(node_id), None)
                except Exception:
                    pass
                self._extortion_active = False
                self._extortion_node_id = None
                self._active_npc_node = None
                self._active_npc = None
                return True

            self.game.console.add_line("Sistema: A intimidação falha. Ele avança.", color=self.game.config.COLOR_DANGER)
            try:
                self._npc_by_node.pop(int(node_id), None)
            except Exception:
                pass
            self._extortion_active = False
            self._extortion_node_id = None
            self._active_npc_node = None
            self._active_npc = None
            try:
                self.game.begin_combat(enemy_key="bandido", reason="Falha ao intimidar", from_node_id=int(node_id))
            except Exception:
                pass
            return True

        # If we reached here, the player didn't choose a valid action.
        self.game.console.add_line("Sistema: Você hesita. Ele não.", color=self.game.config.COLOR_DANGER)
        try:
            self._npc_by_node.pop(int(node_id), None)
        except Exception:
            pass
        self._extortion_active = False
        self._extortion_node_id = None
        self._active_npc_node = None
        self._active_npc = None
        try:
            self.game.begin_combat(enemy_key="bandido", reason="Hesitação na extorsão", from_node_id=int(node_id))
        except Exception:
            pass
        return True

    def _maybe_start_npc_dialogue(self, node_id: int) -> None:
        """If the node has an NPC and it's the first visit, start a dialogue."""
        node_id = int(node_id)
        if self.game.console.is_input_active():
            return

        npc = self._npc_by_node.get(node_id)
        if npc is None:
            return
        if node_id in self._npc_seen_nodes:
            return

        # Mark as seen so it doesn't loop on revisit.
        self._npc_seen_nodes.add(node_id)
        self._active_npc_node = node_id
        self._active_npc = npc

        # Per-node dialogue state (memory/history)
        state = self._dialogue_by_node.get(node_id)
        if state is None:
            state = self._npc_forge.new_dialogue(npc=npc)
            self._dialogue_by_node[node_id] = state

        display_name = self._map.get_node_display_name(node_id)
        territory = self._map.get_node_territory(node_id)
        place_type = self._map.get_node_place_type(node_id)
        world_days = int(getattr(self.game.time_system, "total_days", 0))

        try:
            greeting, state = self._npc_forge.start_dialogue(
                game=self.game,
                npc=npc,
                state=state,
                place_type=place_type,
                territory=territory,
                display_name=display_name,
                world_days=world_days,
            )
        except Exception:
            greeting = "Um estranho te cumprimenta."

        role = (npc.role or "estranho").strip()
        self.game.console.add_line(f"{role.title()}: {greeting}", color=self.game.config.COLOR_TIME)

        # Extortion encounter: after greeting, the player must choose convince/intimidate.
        if str(getattr(npc, "motivation", "") or "").strip().lower() == "mugger":
            self._extortion_node_id = int(node_id)
            self._extortion_active = True

        # Persist updated state after greeting
        self._dialogue_by_node[node_id] = state

        def on_submit(player_text: str) -> None:
            player_text = (player_text or "").strip()

            try:
                mode = str(self.game.console.get_player_mode() or "say").strip().lower()
            except Exception:
                mode = "say"

            if mode == "think":
                prefix = "Você pensa"
                pcolor = self.game.config.COLOR_TIME
            elif mode == "do":
                prefix = "Você faz"
                pcolor = self.game.config.COLOR_DANGER
            else:
                prefix = "Você"
                pcolor = self.game.config.COLOR_TEXT

            if player_text:
                self.game.console.add_line(f"{prefix}: {player_text}", color=pcolor)
            else:
                self.game.console.add_line(f"{prefix}: …", color=self.game.config.COLOR_TEXT_DIM)

            # Retrieve current dialogue state
            state = self._dialogue_by_node.get(node_id) or self._npc_forge.new_dialogue(npc=npc)

            # Mandatory decision for extortion encounters.
            if self._extortion_active and self._extortion_node_id == int(node_id):
                resolved = self._resolve_extortion_decision(mode=mode, player_text=player_text, npc=npc, node_id=int(node_id))
                if resolved:
                    return

            # THINK mode: system-only responses (out of dialogue context) and simple commands
            if mode == "think":
                if self._handle_think_command(player_text):
                    self.game.console.start_input(on_submit=on_submit, prompt="Você> ")
                    return

                try:
                    intent, topics = self._npc_forge.analyze_player_intent(player_text)
                except Exception:
                    intent, topics = ("statement", set())

                # Use the same procedural dialogue generator for non-command thoughts.
                lines = self._system_dialogue_reply(mode="think", player_text=player_text, intent=intent, topics=topics)
                for ln in lines:
                    self.game.console.add_line(f"Sistema: {ln}", color=self.game.config.COLOR_TEXT_DIM)

                self.game.console.start_input(on_submit=on_submit, prompt="Você> ")
                return

            # DO mode: interpret as an action; some actions short-circuit the dialogue
            if mode == "do":
                low = (player_text or "").lower()
                is_attack = any(
                    k in low
                    for k in (
                        "ataco",
                        "atacar",
                        "ataque",
                        "mato",
                        "matar",
                        "golpeio",
                        "esfaqueio",
                        "bato",
                        "agredo",
                    )
                )

                if is_attack:
                    fearful = bool(getattr(npc, "caution", 0.0) > 0.65)
                    role2 = (npc.role or "estranho").strip().title()

                    if fearful:
                        self.game.console.add_line(f"{role2}: Por favor nã…", color=self.game.config.COLOR_TIME)
                        self.game.console.add_line(
                            "Sistema: Você não dá tempo. O corpo cai e o silêncio volta.",
                            color=self.game.config.COLOR_TEXT_DIM,
                        )
                        try:
                            self._npc_by_node.pop(int(node_id), None)
                        except Exception:
                            pass
                    else:
                        self.game.console.add_line("Sistema: Você avança. O conflito é inevitável.", color=self.game.config.COLOR_DANGER)
                        try:
                            self._npc_by_node.pop(int(node_id), None)
                        except Exception:
                            pass
                        self._active_npc_node = None
                        self._active_npc = None
                        try:
                            self.game.begin_combat(enemy_key="local", reason=f"Briga com {role2}", from_node_id=int(node_id))
                        except Exception:
                            pass
                        return

                    self._active_npc_node = None
                    self._active_npc = None
                    return

                self.game.console.add_line(
                    f"Sistema: Você tenta {player_text or 'agir'}.",
                    color=self.game.config.COLOR_TEXT_DIM,
                )

            try:
                npc_lines, end_dialogue, state = self._npc_forge.respond(
                    game=self.game,
                    npc=npc,
                    state=state,
                    player_text=player_text,
                    place_type=place_type,
                    territory=territory,
                    display_name=display_name,
                    world_days=int(getattr(self.game.time_system, "total_days", 0)),
                )
            except Exception:
                npc_lines, end_dialogue = (["Ele responde com poucas palavras.", "Ele se despede."], True)

            # Save updated state
            self._dialogue_by_node[node_id] = state

            # Print NPC lines
            if npc_lines:
                self.game.console.add_line(f"{role.title()}: {npc_lines[0]}", color=self.game.config.COLOR_TIME)
                for extra in npc_lines[1:]:
                    self.game.console.add_line(f"{role.title()}: {extra}", color=self.game.config.COLOR_TIME)

            if end_dialogue:
                # Dialogue ends; movement becomes available again.
                self._active_npc_node = None
                self._active_npc = None
            else:
                # Continue conversation: prompt again.
                self.game.console.start_input(on_submit=on_submit, prompt="Você> ")

        self.game.console.start_input(on_submit=on_submit, prompt="Você> ")

    def handle_event(self, event: pygame.event.Event) -> None:
        # While the console is "typing" (typewriter or player input), block map clicks,
        # but still allow the console to handle its own UI (e.g. mode buttons).
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            try:
                if self.game.console.handle_event(event):
                    return
            except Exception:
                pass

            # In combat, block clicks on the map (movement), keeping only console interactions.
            if self._combat_active:
                return

            try:
                if self.game.console.is_click_locked():
                    return
            except Exception:
                pass

        # If we're in input mode (NPC dialogue), console captures keyboard input.
        if self.game.console.is_input_active():
            consumed = self.game.console.handle_event(event)
            # While input is active, we block all other interactions (e.g. map clicks).
            if consumed:
                # If input was cancelled/submitted, clear dialogue state.
                if not self.game.console.is_input_active():
                    self._active_npc_node = None
                    self._active_npc = None
            return

        # If a modal is open, it captures input.
        if self._modal is not None:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self._modal = None
                return

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                # Close button
                if self._modal_close_rect and self._modal_close_rect.collidepoint(event.pos):
                    self._modal = None
                    return
                # Clicking outside closes (simple UX)
                if self._modal_rect and not self._modal_rect.collidepoint(event.pos):
                    self._modal = None
                    return

            # Ignore other inputs while modal is open.
            return

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            # Modal buttons (top of console area)
            for key, rect in self._modal_button_rects.items():
                if rect.collidepoint(event.pos):
                    self._modal = key
                    return

            # Click-to-move on visible nodes.
            if hasattr(self, "_map_rect"):
                # While moving, ignore further map clicks (prevents queueing).
                if self._move_active:
                    return

                ground_zoom = float(self._map_zoom) * 1.8
                try:
                    eff_radius = float(self._map.radius_norm_for_rect(self._map_rect, zoom=ground_zoom, margin_px=44))
                except Exception:
                    eff_radius = float(self._visible_radius)
                if not bool(getattr(self, "_reveal_all_nodes", False)):
                    eff_radius = min(float(self._visible_radius), float(eff_radius))
                else:
                    eff_radius = 2.0

                try:
                    max_visible = int(self._visible_max)
                except Exception:
                    max_visible = 3
                if bool(getattr(self, "_reveal_all_nodes", False)):
                    try:
                        max_visible = int(len(getattr(self._map, "nodes", []) or []))
                    except Exception:
                        max_visible = 9999

                picked = self._map.pick_node_at_pos(
                    event.pos,
                    self._map_rect,
                    zoom=ground_zoom,
                    radius_norm=eff_radius,
                    max_visible=max_visible,
                    max_pick_px=30,
                )

                if picked is not None:
                    cur_id = int(getattr(self._map, "current_node_id", 0))
                    moved = int(picked)
                    if moved == cur_id:
                        return

                    # Start smooth movement animation; commit travel on arrival.
                    self._move_active = True
                    self._move_from_node = int(cur_id)
                    self._move_to_node = int(moved)
                    # Sky scroll starts from current base and completes a full cycle over this move.
                    self._sky_scroll_move_start_px = int(self._sky_scroll_base_px)
                    try:
                        self._move_start_ms = int(pygame.time.get_ticks())
                    except Exception:
                        self._move_start_ms = 0

                    # Duration scales with node distance (clamped) for a nicer feel.
                    try:
                        a = self._map.nodes[int(self._move_from_node)]
                        b = self._map.nodes[int(self._move_to_node)]
                        dx = float(b.x) - float(a.x)
                        dy = float(b.y) - float(a.y)
                        dist = (dx * dx + dy * dy) ** 0.5
                    except Exception:
                        dist = 0.10
                        # Slower travel: longer base + higher cap.
                        self._move_duration_ms = int(max(650, min(2400, 650 + dist * 3800.0)))
            return

        if event.type != pygame.KEYDOWN:
            return

        # While not typing, allow quick mode switching on arrow keys.
        if event.key in (pygame.K_UP, pygame.K_DOWN):
            try:
                self.game.console.cycle_player_mode(-1 if event.key == pygame.K_UP else 1)
                return
            except Exception:
                pass

        # Open free input outside encounters.
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if not self._combat_active and not self.game.console.is_input_active() and self._modal is None:
                self._start_free_input()
                return

        if event.key == pygame.K_ESCAPE:
            self.game.change_state(GameState.MENU)
            return

        if event.key == pygame.K_F5:
            self.game.save_current_game()
            return

        if event.key == pygame.K_F6:
            try:
                sides = int(getattr(self, "_quick_roll_sides", 20) or 20)
                res = self.game.request_dice_roll(sides=sides)
                self.game.console.add_line(f"Rolagem d{sides}: {res.total}")
            except Exception:
                self.game.console.add_line("Rolagem: erro")
            return

        if event.key == pygame.K_SPACE:
            # Space acts as "skip dialogue" when the console is still typing.
            try:
                if self.game.console.is_text_animating():
                    self.game.console.skip_typewriter()
                    return
            except Exception:
                pass

            self.game.pass_time(1)
            if self.game.character:
                self.game.console.add_line(f"Um dia passa. Idade: {self.game.character.age} anos.")
            else:
                self.game.console.add_line("O tempo passa.")

    def update(self, dt: float) -> None:
        # Smooth movement update: commit travel only when the animation completes.
        if self._move_active and (not self._combat_active):
            try:
                now_ms = int(pygame.time.get_ticks())
            except Exception:
                now_ms = int(self._move_start_ms) + int(self._move_duration_ms)

            elapsed = max(0, int(now_ms) - int(self._move_start_ms))
            if elapsed >= int(self._move_duration_ms):
                self._move_active = False
                moved = int(self._move_to_node)

                # Persist sky scroll offset: one full cycle per travel.
                try:
                    cycle = int(getattr(self, "_sky_cycle_px", 0) or 0)
                    if cycle > 0:
                        self._sky_scroll_base_px = int(self._sky_scroll_move_start_px) + int(cycle)
                except Exception:
                    pass

                try:
                    self._map.current_node_id = int(moved)
                except Exception:
                    pass

                # Movement is a decision: time advances (on arrival).
                self.game.pass_time(1)

                display_name = ""
                territory = ""
                place_type = ""
                try:
                    display_name = self._map.get_node_display_name(moved)
                    territory = self._map.get_node_territory(moved)
                    place_type = self._map.get_node_place_type(moved)
                except Exception:
                    display_name = ""

                # Narrative arrival text (offline/local agent)
                text = None
                try:
                    agent = getattr(self.game, "narrative_agent", None)
                    if agent is not None:
                        seed = int(moved) * 1009 + int(getattr(self.game.time_system, "total_days", 0))
                        text = agent.generate(
                            {
                                "type": "travel",
                                "era": "decadente",
                                "tone": "melancólico",
                                "emotion": "perda",
                                "place_type": place_type,
                                "territory": territory,
                                "display_name": display_name,
                            },
                            seed=seed,
                        )
                except Exception:
                    text = None

                if text:
                    self.game.console.add_line(text)
                else:
                    self.game.console.add_line(f"Você chega a {display_name or 'um lugar desconhecido'}.")

                # Node events (NPC greeting + input)
                self._maybe_start_npc_dialogue(moved)

                self._last_node = moved

        # Sync combat overlay state from Game without changing screens.
        active = False
        try:
            active = bool(getattr(self.game, "combat_active", False))
        except Exception:
            active = False

        if active and not self._combat_active:
            self._start_combat_overlay_from_game()
        elif (not active) and self._combat_active:
            self._end_combat_overlay()

        if self._combat_active:
            label = "ATACAR" if self._combat_turn == "player" else "DEFENDER"

            try:
                now_ms = int(pygame.time.get_ticks())
            except Exception:
                now_ms = 0
            dice_busy = False
            try:
                dice_busy = bool(getattr(self.game, "dice_overlay", None) and self.game.dice_overlay.is_active())
            except Exception:
                dice_busy = False

            # Release the hard lock when the roll animation is done and cooldown elapsed.
            if self._combat_action_pending and (not dice_busy) and (now_ms >= int(self._combat_action_lock_until_ms)):
                self._combat_action_pending = False

            enabled = bool(
                (now_ms >= int(self._combat_action_lock_until_ms))
                and (not dice_busy)
                and (not self._combat_action_pending)
            )

            def on_click() -> None:
                if not self._combat_active:
                    return
                try:
                    now2 = int(pygame.time.get_ticks())
                except Exception:
                    now2 = 0
                if self._combat_action_pending:
                    return
                if now2 < int(self._combat_action_lock_until_ms):
                    return
                try:
                    dice_busy2 = bool(getattr(self.game, "dice_overlay", None) and self.game.dice_overlay.is_active())
                except Exception:
                    dice_busy2 = False
                if dice_busy2:
                    return
                # Lock for a short moment to prevent button-spam.
                self._combat_action_lock_until_ms = int(now2) + 950
                self._combat_action_pending = True

                # Immediately disable the button (even before the next update/render).
                try:
                    self.game.console.set_action_button(label=label, on_click=on_click, enabled=False)
                except Exception:
                    pass
                if self._combat_turn == "player":
                    self._combat_player_attack()
                else:
                    self._combat_player_defend()

            try:
                self.game.console.set_action_button(label=label, on_click=on_click, enabled=enabled)
            except Exception:
                pass
        else:
            try:
                self.game.console.clear_action_button()
            except Exception:
                pass

    def _start_combat_overlay_from_game(self) -> None:
        self._combat_active = True
        self._combat_action_lock_until_ms = 0
        self._combat_action_pending = False
        self._combat_enemy_key = str(getattr(self.game, "combat_enemy_key", None) or "bandido").strip().lower() or "bandido"

        enemy = None
        try:
            enemy = EnemyFactory.create_by_template(self._combat_enemy_key, 1.0)
        except Exception:
            enemy = None
        if enemy is None:
            try:
                enemy = EnemyFactory.create_by_template("bandido", 1.0)
                self._combat_enemy_key = "bandido"
            except Exception:
                enemy = None

        if enemy is not None:
            self._combat_enemy_name = str(getattr(enemy, "name", "Inimigo") or "Inimigo")
            self._combat_enemy_hp = int(getattr(enemy, "health", 1) or 1)
            self._combat_enemy_max_hp = int(getattr(enemy, "max_health", self._combat_enemy_hp) or self._combat_enemy_hp)
        else:
            self._combat_enemy_name = "Inimigo"
            self._combat_enemy_hp = 10
            self._combat_enemy_max_hp = 10

        # Initiative rules (temporary): bandit always starts; local always goes after.
        if self._combat_enemy_key == "bandido":
            self._combat_turn = "enemy"
        elif self._combat_enemy_key == "local":
            self._combat_turn = "player"
        else:
            self._combat_turn = "player"

        # Transition uses the latest captured map snapshot.
        self._combat_transition_from = self._last_map_snapshot
        try:
            self._combat_transition_start_ms = int(pygame.time.get_ticks())
        except Exception:
            self._combat_transition_start_ms = 0

        self.game.console.add_line(f"Combate: {self._combat_enemy_name}")

    def _end_combat_overlay(self) -> None:
        self._combat_active = False
        self._combat_enemy_key = None
        self._combat_transition_from = None
        self._combat_action_lock_until_ms = 0
        self._combat_action_pending = False

    def _combat_roll_vs_dc(self, *, label: str, dc: int) -> bool:
        res = self.game.request_dice_roll(sides=20, add=0)
        die = 0
        try:
            die = int(res.rolls[0])
        except Exception:
            die = int(res.total)
        total = int(res.total)
        self.game.console.add_line(f"{label}: d20({die}) = {total} (DC {int(dc)})")
        return bool(total >= int(dc))

    def _combat_end_victory(self) -> None:
        self.game.console.add_line("Sistema: Você venceu.", color=self.game.config.COLOR_SUCCESS)
        try:
            self.game.end_combat()
        except Exception:
            # Fallback if end_combat isn't available
            try:
                setattr(self.game, "combat_active", False)
            except Exception:
                pass

    def _combat_player_attack(self) -> None:
        if self._combat_enemy_hp <= 0:
            self._combat_end_victory()
            return

        ok = self._combat_roll_vs_dc(label="Ataque", dc=self._combat_dc_attack)
        if ok:
            damage = 4
            self._combat_enemy_hp = max(0, int(self._combat_enemy_hp) - int(damage))
            self.game.console.add_line(f"Sistema: Golpe certeiro. (-{damage} HP)")
            self._spawn_combat_floater(target="enemy", amount=-int(damage))
        else:
            self.game.console.add_line("Sistema: Você erra.", color=self.game.config.COLOR_TEXT_DIM)

        if self._combat_enemy_hp <= 0:
            self._combat_end_victory()
            return

        self._combat_turn = "enemy"

    def _combat_player_defend(self) -> None:
        ok = self._combat_roll_vs_dc(label="Defesa", dc=self._combat_dc_defend)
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
            self._spawn_combat_floater(target="player", amount=-int(damage))

        self._combat_turn = "player"

    def _spawn_combat_floater(self, *, target: str, amount: int) -> None:
        # amount < 0 => damage; amount > 0 => heal
        try:
            now_ms = int(pygame.time.get_ticks())
        except Exception:
            now_ms = 0

        t = str(target or "player").strip().lower()
        if t not in ("player", "enemy"):
            t = "player"

        label = f"{amount:+d}" if int(amount) != 0 else "0"
        color = self.game.config.COLOR_SUCCESS if int(amount) > 0 else self.game.config.COLOR_DANGER

        # Position will be anchored to the last-known bar rect.
        x = 0
        y = 0
        if t == "enemy":
            r = self._combat_enemy_bar_rect
            if r is not None:
                x = int(r.centerx)
                y = int(r.top - 6)
        else:
            r = self._player_bar_rects.get("pv")
            if r is not None:
                x = int(r.centerx)
                y = int(r.top - 6)

        self._combat_floaters.append(
            {
                "x": int(x),
                "y": int(y),
                "text": str(label),
                "color": tuple(color),
                "start_ms": int(now_ms),
                "duration_ms": 900,
                "rise_px": 38,
            }
        )

    def render(self, surface: pygame.Surface) -> None:
        self._ensure_fonts()
        w, h = surface.get_size()

        mouse_pos = self.game.get_mouse_pos()

        def blit_text_outlined(
            *,
            text: str,
            font: pygame.font.Font,
            color: tuple[int, int, int],
            pos: tuple[int, int],
            outline_color: tuple[int, int, int] | None = None,
            outline_px: int = 1,
        ) -> None:
            """Draw outlined text (used everywhere except console)."""
            outline_color = outline_color if outline_color is not None else self.game.config.COLOR_CONSOLE_BG
            base = font.render(text, True, color)
            if outline_px > 0:
                o = font.render(text, True, outline_color)
                x, y = pos
                for dx, dy in ((-outline_px, 0), (outline_px, 0), (0, -outline_px), (0, outline_px)):
                    surface.blit(o, (x + dx, y + dy))
            surface.blit(base, pos)

        margin = 18
        gap = 18

        # --- Top: world map (image + nodes) ---
        map_h = int(h * 0.62)
        map_rect = pygame.Rect(margin, margin, w - 2 * margin, map_h - margin)
        # Split horizontally: sky (top) + ground map (bottom)
        # Sky can be smaller to emphasize the map.
        sky_h = max(1, int(map_rect.height * 0.36))
        sky_rect = pygame.Rect(map_rect.left, map_rect.top, map_rect.width, sky_h)
        ground_rect = pygame.Rect(map_rect.left, sky_rect.bottom, map_rect.width, map_rect.height - sky_h)
        # Click-to-move should use the ground map only.
        self._map_rect = ground_rect

        eff_radius = float(self._visible_radius)
        try:
            max_visible = int(self._visible_max)
        except Exception:
            max_visible = 3

        # While console is typing (game or player), hide map affordances.
        try:
            console_locked = bool(self.game.console.is_click_locked())
        except Exception:
            console_locked = False

        if not self._combat_active:
            ground_zoom = float(self._map_zoom) * 1.8
            try:
                eff_radius = float(self._map.radius_norm_for_rect(ground_rect, zoom=ground_zoom, margin_px=44))
            except Exception:
                eff_radius = float(self._visible_radius)
            if not bool(getattr(self, "_reveal_all_nodes", False)):
                eff_radius = min(float(self._visible_radius), float(eff_radius))
            else:
                eff_radius = 2.0
            if bool(getattr(self, "_reveal_all_nodes", False)):
                try:
                    max_visible = int(len(getattr(self._map, "nodes", []) or []))
                except Exception:
                    max_visible = 9999

            # Compute movement progress once (used for player lerp + sky scroll)
            try:
                now_ms = int(pygame.time.get_ticks())
            except Exception:
                now_ms = int(self._move_start_ms)
            move_p = 0.0
            if self._move_active:
                dur = max(1, int(self._move_duration_ms))
                move_p = max(0.0, min(1.0, (int(now_ms) - int(self._move_start_ms)) / float(dur)))

            # --- Sky (top half): tiled, wraps seamlessly ---
            try:
                if self._sky_rot is None:
                    if self._sky_base is None and os.path.exists(self._sky_path):
                        self._sky_base = pygame.image.load(self._sky_path).convert_alpha()
                    if self._sky_base is not None:
                        # Rotate 90° and scroll vertically (original idea).
                        try:
                            self._sky_rot = pygame.transform.rotate(self._sky_base, 90)
                        except Exception:
                            self._sky_rot = self._sky_base
            except Exception:
                self._sky_base = None
                self._sky_rot = None

            if self._sky_rot is not None and sky_rect.width > 0 and sky_rect.height > 0:
                # Scale by width (keep aspect), then tile vertically with wrapped offset.
                sw = int(sky_rect.width)
                tile = self._sky_scaled_by_width.get(sw)
                if tile is None:
                    try:
                        base = self._sky_rot
                        bw, bh = max(1, base.get_width()), max(1, base.get_height())
                        scale = sw / float(bw)
                        th = max(1, int(bh * scale))
                        tile = pygame.transform.smoothscale(base, (sw, th))
                    except Exception:
                        tile = self._sky_rot
                    self._sky_scaled_by_width[sw] = tile

                # Prepare sun/moon (scaled with sky width)
                def _load_celestial(path: str) -> pygame.Surface | None:
                    try:
                        if os.path.exists(path):
                            return pygame.image.load(path).convert_alpha()
                    except Exception:
                        return None
                    return None

                if self._sky_sun_base is None:
                    self._sky_sun_base = _load_celestial(self._sky_sun_path)
                if self._sky_moon_base is None:
                    self._sky_moon_base = _load_celestial(self._sky_moon_path)

                def _scaled_celestial(base: pygame.Surface | None, cache: dict[int, pygame.Surface]) -> pygame.Surface | None:
                    if base is None:
                        return None
                    cached = cache.get(sw)
                    if cached is not None:
                        return cached
                    try:
                        # Size relative to sky width, clamped.
                        target_w = int(max(24, min(220, sw * 0.12)))
                        bw = max(1, int(base.get_width()))
                        bh = max(1, int(base.get_height()))
                        scale = target_w / float(bw)
                        target_h = max(1, int(bh * scale))
                        cached = pygame.transform.smoothscale(base, (int(target_w), int(target_h)))
                    except Exception:
                        cached = base
                    cache[sw] = cached
                    return cached

                sun_sprite = _scaled_celestial(self._sky_sun_base, self._sky_sun_scaled_by_width)
                moon_sprite = _scaled_celestial(self._sky_moon_base, self._sky_moon_scaled_by_width)

                tile_h = max(1, int(tile.get_height()))
                try:
                    self._sky_cycle_px = int(tile_h)
                except Exception:
                    self._sky_cycle_px = 0

                # Full cycle over the movement duration.
                offset_y = int(self._sky_scroll_base_px)
                if self._move_active:
                    offset_y = int(self._sky_scroll_move_start_px) + int(move_p * tile_h)

                # Draw wrapped tiles (two blits are enough for vertical fill).
                try:
                    old_clip = surface.get_clip()
                    # Draw sky behind the whole map area (so it can show through curved ground edges).
                    surface.set_clip(map_rect)
                    oy = offset_y % tile_h
                    # Align so oy=0 shows the top of the image.
                    y = int(map_rect.top + oy - tile_h)

                    while y < map_rect.bottom:
                        surface.blit(tile, (map_rect.left, y))
                        y += tile_h

                    # Draw sun/moon on top of the sky only (not over the ground)
                    surface.set_clip(sky_rect)

                    def _draw_celestial(sprite: pygame.Surface, ax: float, ay_px: int) -> None:
                        cx = int(map_rect.left + (sw * float(ax)))
                        cy = int(map_rect.top + ((int(oy) + int(ay_px)) % int(tile_h)))
                        x = int(cx - sprite.get_width() // 2)
                        y2 = int(cy - sprite.get_height() // 2)
                        r = pygame.Rect(x, y2, sprite.get_width(), sprite.get_height())
                        if r.colliderect(sky_rect):
                            surface.blit(sprite, (x, y2))

                    # Compute Y anchors in pixels. Sun is kept inside the sky band; moon tends to start below it.
                    sun_ax, sun_ay = self._sky_sun_anchor_norm
                    moon_ax, moon_ay = self._sky_moon_anchor_norm
                    sun_y_px = int(max(0, min(tile_h - 1, tile_h * float(sun_ay))))
                    sun_y_px = int(min(sun_y_px, max(0, int(sky_rect.height * 0.70))))
                    moon_y_px = int(max(0, min(tile_h - 1, tile_h * float(moon_ay))))
                    moon_y_px = int(max(moon_y_px, int(sky_rect.height * 1.15)))
                    if moon_y_px >= tile_h:
                        moon_y_px = int(tile_h - 1)

                    if sun_sprite is not None:
                        _draw_celestial(sun_sprite, sun_ax, sun_y_px)
                    if moon_sprite is not None:
                        _draw_celestial(moon_sprite, moon_ax, moon_y_px)

                    surface.set_clip(old_clip)
                except Exception:
                    pass
            else:
                # Fallback: solid background if sky image isn't available.
                pygame.draw.rect(surface, self.game.config.COLOR_CONSOLE_BG, sky_rect)

            # --- Ground (bottom half): actual map + nodes ---
            player_world_pos = None
            camera_world_pos = None
            if self._move_active:
                try:
                    a = self._map.nodes[int(self._move_from_node)]
                    b = self._map.nodes[int(self._move_to_node)]
                    wx = float(a.x) + (float(b.x) - float(a.x)) * float(move_p)
                    wy = float(a.y) + (float(b.y) - float(a.y)) * float(move_p)
                    player_world_pos = (wx, wy)
                    camera_world_pos = (wx, wy)
                except Exception:
                    player_world_pos = None
                    camera_world_pos = None

            # Ground background only, but warped in full image-space (not only the visible rect).
            self._map.render(
                surface,
                ground_rect,
                zoom=ground_zoom,
                radius_norm=eff_radius,
                max_visible=max_visible,
                show_non_current_nodes=False,
                node_color=self.game.config.COLOR_SUCCESS,
                player_color=self.game.config.COLOR_TIME,
                color_text=self.game.config.COLOR_TEXT,
                color_dim=self.game.config.COLOR_TEXT_DIM,
                player_world_pos=None,
                camera_world_pos=camera_world_pos,
                draw_background=True,
                draw_nodes=False,
                background_warp="fisheye_topfade",
                draw_frame=False,
            )

            # Nodes/UI on top (unwarped, so interaction stays consistent).
            self._map.render(
                surface,
                ground_rect,
                zoom=ground_zoom,
                radius_norm=eff_radius,
                max_visible=max_visible,
                show_non_current_nodes=not console_locked,
                node_color=self.game.config.COLOR_SUCCESS,
                player_color=self.game.config.COLOR_TIME,
                color_text=self.game.config.COLOR_TEXT,
                color_dim=self.game.config.COLOR_TEXT_DIM,
                player_world_pos=player_world_pos,
                camera_world_pos=camera_world_pos,
                draw_background=False,
                draw_nodes=True,
                background_warp=None,
                draw_frame=False,
            )

            # --- Night overlay over the ground while traveling (semi-transparent black gradient) ---
            if self._move_active and ground_rect.width > 2 and ground_rect.height > 2:
                try:
                    # 0..1..0 over the travel, like a night passing by.
                    strength = float(math.sin(float(move_p) * math.pi))
                except Exception:
                    strength = float(move_p)
                strength = max(0.0, min(1.0, strength))

                max_alpha = 170
                key = (int(ground_rect.width), int(ground_rect.height), int(max_alpha))
                grad = self._night_grad_cache.get(key)
                if grad is None:
                    w2, h2 = int(ground_rect.width), int(ground_rect.height)
                    grad = pygame.Surface((w2, h2), pygame.SRCALPHA)
                    # Darkens more towards the bottom.
                    for yy in range(h2):
                        t = 0.0 if h2 <= 1 else (yy / float(h2 - 1))
                        a = int(max_alpha * (t ** 1.25))
                        if a <= 0:
                            continue
                        pygame.draw.line(grad, (0, 0, 0, a), (0, yy), (w2, yy))
                    self._night_grad_cache[key] = grad

                try:
                    old_clip = surface.get_clip()
                    surface.set_clip(ground_rect)
                    # Multiply per-pixel alpha by an overall strength.
                    overlay = grad.copy()
                    overlay.set_alpha(int(255 * strength))
                    surface.blit(overlay, ground_rect.topleft)
                    surface.set_clip(old_clip)
                except Exception:
                    pass

            # Frame around the whole (sky+ground) map area.
            draw_art_deco_frame(surface, map_rect, self.game.config.COLOR_TEXT_DIM, thickness=2)

            # Capture a snapshot for top-half transitions.
            try:
                self._last_map_snapshot = surface.subsurface(map_rect).copy()
            except Exception:
                self._last_map_snapshot = None
        else:
            # Combat scene rendered only inside map_rect.
            scene = pygame.Surface((map_rect.width, map_rect.height), pygame.SRCALPHA)
            scene.fill((*self.game.config.COLOR_CONSOLE_BG, 235))

            # Enemy name
            name_s = self._font_title.render(str(self._combat_enemy_name or "Inimigo"), True, self.game.config.COLOR_TEXT)
            scene.blit(name_s, (scene.get_width() // 2 - name_s.get_width() // 2, 26))

            # Enemy HP bar (no outline)
            bar_w = min(int(scene.get_width() * 0.62), 520)
            bar_h = 16
            bar = pygame.Rect(0, 0, bar_w, bar_h)
            bar.centerx = scene.get_width() // 2
            bar.top = 26 + name_s.get_height() + 12

            # Track (dim alpha fill)
            try:
                track = pygame.Surface((bar.width, bar.height), pygame.SRCALPHA)
                track.fill((*self.game.config.COLOR_TEXT_DIM, 70))
                scene.blit(track, bar.topleft)
            except Exception:
                pass

            mx = max(1, int(self._combat_enemy_max_hp))
            cur = max(0, min(int(self._combat_enemy_hp), mx))
            pct = cur / mx
            fill = bar.copy()
            fill.width = max(0, int(fill.width * pct))
            if fill.width > 0:
                pygame.draw.rect(scene, self.game.config.COLOR_DANGER, fill, border_radius=max(1, bar.height // 2))

            # Expose screen-space rect for floaters
            self._combat_enemy_bar_rect = pygame.Rect(map_rect.left + bar.left, map_rect.top + bar.top, bar.width, bar.height)

            # Front view placeholder box
            box = pygame.Rect(0, 0, min(420, int(scene.get_width() * 0.60)), min(260, int(scene.get_height() * 0.55)))
            box.center = (scene.get_width() // 2, int(scene.get_height() * 0.58))
            pygame.draw.rect(scene, self.game.config.COLOR_TEXT_DIM, box, width=2, border_radius=8)
            inner = box.inflate(-16, -16)
            pygame.draw.rect(scene, self.game.config.COLOR_BACKGROUND, inner, border_radius=8)

            hp_s = self._font_body.render(
                f"HP: {int(self._combat_enemy_hp)}/{int(self._combat_enemy_max_hp)}",
                True,
                self.game.config.COLOR_TEXT_DIM,
            )
            scene.blit(hp_s, (scene.get_width() // 2 - hp_s.get_width() // 2, box.bottom + 14))

            # Transition: fade map snapshot out, combat scene in.
            try:
                now = int(pygame.time.get_ticks())
            except Exception:
                now = self._combat_transition_start_ms + self._combat_transition_ms

            t = (now - int(self._combat_transition_start_ms)) / float(max(1, int(self._combat_transition_ms)))
            t = max(0.0, min(1.0, t))

            if self._combat_transition_from is not None and t < 1.0:
                old = self._combat_transition_from
                try:
                    old_scaled = pygame.transform.smoothscale(old, (map_rect.width, map_rect.height))
                except Exception:
                    old_scaled = old

                alpha_out = int(255 * (1.0 - t))
                alpha_in = int(255 * t)

                try:
                    tmp_old = old_scaled.copy()
                    tmp_old.set_alpha(alpha_out)
                    surface.blit(tmp_old, map_rect.topleft)
                except Exception:
                    pass

                try:
                    tmp_new = scene.copy()
                    tmp_new.set_alpha(alpha_in)
                    surface.blit(tmp_new, map_rect.topleft)
                except Exception:
                    surface.blit(scene, map_rect.topleft)
            else:
                surface.blit(scene, map_rect.topleft)

        # Red blinking alert around the environment/map area during extortion decisions.
        if self._extortion_active and self._extortion_blink_on():
            alert = map_rect.inflate(10, 10)
            pygame.draw.rect(surface, self.game.config.COLOR_DANGER, alert, 4)

        # --- Map overlays: event icons + hover titles ---
        # Hide overlays while the console is typing.
        if not console_locked:
            # Event icons: show an icon on nodes that have events (e.g. NPC).
            try:
                visible = self._map.visible_nodes(radius_norm=eff_radius, max_visible=max_visible)
            except Exception:
                visible = {int(getattr(self._map, "current_node_id", 0))}

            npc_icon_default = ICONS.get("talk")
            npc_icon_peregrino = ICONS.get("star") or npc_icon_default

            if npc_icon_default:
                old_clip = surface.get_clip()
                surface.set_clip(ground_rect)
                for node_id in visible:
                    if int(node_id) == int(getattr(self._map, "current_node_id", 0)):
                        continue
                    npc = self._npc_by_node.get(int(node_id))
                    if npc is None:
                        continue

                    role = str(getattr(npc, "role", "") or "").strip().lower()
                    icon_fn = npc_icon_peregrino if role == "peregrino" else npc_icon_default

                    x, y = self._map.get_node_screen_pos(int(node_id), ground_rect, zoom=ground_zoom, camera_world_pos=camera_world_pos)
                    icon_rect = pygame.Rect(0, 0, 18, 18)
                    icon_rect.center = (x, y)

                    # Small backing ring for readability
                    pygame.draw.circle(surface, self.game.config.COLOR_CONSOLE_BG, (x, y), 12, 0)
                    pygame.draw.circle(surface, self.game.config.COLOR_TIME, (x, y), 12, 2)
                    icon_fn(surface, icon_rect, self.game.config.COLOR_TEXT)

                surface.set_clip(old_clip)

            # Hover title: NPC role or "Lugar seguro".
            hovered_id: int | None = None
            try:
                hovered_id = self._map.pick_node_at_pos(
                    mouse_pos,
                    ground_rect,
                    zoom=ground_zoom,
                    radius_norm=eff_radius,
                    max_visible=max_visible,
                    max_pick_px=22,
                    camera_world_pos=camera_world_pos,
                )
            except Exception:
                hovered_id = None

            if hovered_id is not None:
                title = "Lugar seguro"
                npc = self._npc_by_node.get(int(hovered_id))
                if npc is not None and getattr(npc, "role", None):
                    title = str(npc.role).strip().title()

                # Tooltip box near mouse (clamped inside map)
                pad = 6
                tw, th = self._font_body.size(title)
                box = pygame.Rect(0, 0, tw + pad * 2, th + pad * 2)
                box.topleft = (mouse_pos[0] + 12, mouse_pos[1] + 10)
                if box.right > ground_rect.right:
                    box.right = ground_rect.right - 4
                if box.bottom > ground_rect.bottom:
                    box.bottom = ground_rect.bottom - 4
                if box.left < ground_rect.left:
                    box.left = ground_rect.left + 4
                if box.top < ground_rect.top:
                    box.top = ground_rect.top + 4

                panel = pygame.Surface((box.width, box.height), pygame.SRCALPHA)
                panel.fill((*self.game.config.COLOR_CONSOLE_BG, 210))
                surface.blit(panel, box.topleft)
                draw_art_deco_frame(surface, box, self.game.config.COLOR_TEXT_DIM, thickness=1)
                blit_text_outlined(
                    text=title,
                    font=self._font_body,
                    color=self.game.config.COLOR_TEXT,
                    pos=(box.left + pad, box.top + pad),
                )

        # --- Bottom: portraits + centered console ---
        bottom_y = map_rect.bottom + margin
        bottom_rect = pygame.Rect(margin, bottom_y, w - 2 * margin, h - bottom_y - margin)

        # Bottom bar reserved for buttons (must not cover the console)
        bar_h = 46
        bar_rect = pygame.Rect(bottom_rect.left, bottom_rect.bottom - bar_h, bottom_rect.width, bar_h)

        portrait_w = int(bottom_rect.width * 0.22)
        left_rect = pygame.Rect(bottom_rect.left, bottom_rect.top, portrait_w, bottom_rect.height)
        right_rect = pygame.Rect(bottom_rect.right - portrait_w, bottom_rect.top, portrait_w, bottom_rect.height)
        console_rect = pygame.Rect(
            left_rect.right + gap,
            bottom_rect.top,
            bottom_rect.width - 2 * portrait_w - 2 * gap,
            bottom_rect.height - bar_h - 10,
        )

        def draw_overlay_panel(r: pygame.Rect, alpha: int = 170) -> None:
            panel = pygame.Surface((r.width, r.height), pygame.SRCALPHA)
            panel.fill((*self.game.config.COLOR_CONSOLE_BG, alpha))
            surface.blit(panel, r.topleft)

        def draw_resource_bar(
            *,
            rect: pygame.Rect,
            value: int,
            maximum: int,
            bar_color: tuple[int, int, int],
            key: str,
        ) -> None:
            maximum = max(1, int(maximum))
            value = max(0, min(int(value), maximum))
            pct = value / maximum

            # Thick hover, thin otherwise. Hover is checked on a generous hitbox.
            hit = rect.inflate(0, 10)
            hovered = hit.collidepoint(mouse_pos)

            thin_h = 4
            thick_h = 16
            draw_h = thick_h if hovered else thin_h

            track = rect.copy()
            track.height = draw_h
            if not hovered:
                track.centery = rect.centery

            if track.width <= 0 or track.height <= 0:
                return

            radius = max(1, track.height // 2)

            # Track fill (no outline)
            try:
                track_s = pygame.Surface((track.width, track.height), pygame.SRCALPHA)
                track_s.fill((*self.game.config.COLOR_TEXT_DIM, 70))
                surface.blit(track_s, track.topleft)
            except Exception:
                pygame.draw.rect(surface, self.game.config.COLOR_TEXT_DIM, track, border_radius=radius)

            inner_full = track.inflate(-2, -2)
            inner = inner_full.copy()
            inner.width = max(0, int(inner.width * pct))
            if inner.width > 0 and inner.height > 0:
                pygame.draw.rect(surface, bar_color, inner, border_radius=max(1, inner.height // 2))

                # Ripple effect when the resource decreases: a small shimmer that moves left.
                rstate = self._bar_ripples.get(str(key))
                if rstate:
                    try:
                        now_ms = int(pygame.time.get_ticks())
                    except Exception:
                        now_ms = int(rstate.get("start_ms", 0))
                    dur = int(rstate.get("duration_ms", 520) or 520)
                    age = max(0, now_ms - int(rstate.get("start_ms", 0)))
                    if age <= dur:
                        p = age / float(max(1, dur))
                        # Visible wave that moves left while fading out.
                        base_alpha = int(170 * (1.0 - p))
                        phase = p * 10.0  # increasing phase => wave moves left

                        rip = pygame.Surface((inner.width, inner.height), pygame.SRCALPHA)
                        ww = max(1, rip.get_width())
                        hh = max(1, rip.get_height())
                        mid = hh / 2.0
                        amp = max(1.0, (hh / 2.5) * (1.0 - p))
                        wavelength = 16.0

                        step = 3
                        pts1: list[tuple[int, int]] = []
                        pts2: list[tuple[int, int]] = []
                        for x in range(0, ww, step):
                            y1 = mid + math.sin((x / wavelength) + phase) * amp
                            y2 = mid + math.sin((x / (wavelength * 0.85)) + (phase + 1.6)) * (amp * 0.55)
                            pts1.append((int(x), int(max(0, min(hh - 1, y1)))))
                            pts2.append((int(x), int(max(0, min(hh - 1, y2)))))

                        if len(pts1) >= 2:
                            pygame.draw.lines(rip, (255, 255, 255, int(base_alpha)), False, pts1, width=1)
                        if len(pts2) >= 2:
                            pygame.draw.lines(rip, (255, 255, 255, int(base_alpha * 0.65)), False, pts2, width=1)

                        surface.blit(rip, inner.topleft)
                    else:
                        self._bar_ripples.pop(str(key), None)

            if hovered:
                # Value inside bar during hover
                txt = f"{value}/{maximum}"
                tw, th = self._font_bar_value.size(txt)
                blit_text_outlined(
                    text=txt,
                    font=self._font_bar_value,
                    color=self.game.config.COLOR_TIME,
                    pos=(track.centerx - tw // 2, track.centery - th // 2),
                )

            # Track last drawn rects for floaters
            try:
                self._player_bar_rects[str(key)] = track.copy()
            except Exception:
                pass

        def stable_seed(text: str) -> int:
            # Avoid platform-specific kwargs; determinism is what we need here.
            h = hashlib.md5(text.encode("utf-8")).digest()
            return int.from_bytes(h[:4], "little", signed=False)

        def derived_blue() -> tuple[int, int, int]:
            # Blue-ish derived from COLOR_TIME without introducing a new theme primitive.
            r, g, b = self.game.config.COLOR_TIME
            return (max(0, min(255, int(r * 0.55))), max(0, min(255, int(g * 0.65))), max(0, min(255, int(b * 1.35))))

        def _dark_amber_bg() -> tuple[int, int, int]:
            # Derived from theme amber (COLOR_TEXT) to stay within design system.
            r, g, b = self.game.config.COLOR_TEXT
            return (max(0, min(255, int(r * 0.22))), max(0, min(255, int(g * 0.17))), max(0, min(255, int(b * 0.10))))

        def _ensure_portrait_placeholder() -> pygame.Surface | None:
            if self._portrait_placeholder_surf is not None:
                return self._portrait_placeholder_surf
            try:
                if os.path.exists(self._portrait_placeholder_path):
                    self._portrait_placeholder_surf = pygame.image.load(self._portrait_placeholder_path).convert_alpha()
            except Exception:
                self._portrait_placeholder_surf = None
            return self._portrait_placeholder_surf

        # --- Player portrait (left): placeholder portrait, amber panel, overlay text + HUD ---
        pygame.draw.rect(surface, _dark_amber_bg(), left_rect)
        draw_art_deco_frame(surface, left_rect, self.game.config.COLOR_TEXT_DIM, thickness=2)

        ph = _ensure_portrait_placeholder()
        if ph is not None:
            side = min(left_rect.width, left_rect.height)
            portrait_sq = pygame.Rect(0, 0, side, side)
            portrait_sq.center = left_rect.center
            scaled = pygame.transform.smoothscale(ph, (side, side))
            surface.blit(scaled, portrait_sq.topleft)

        # HUD overlay regions on top of portrait
        if self.game.character:
            side = min(left_rect.width, left_rect.height)
            portrait_sq = pygame.Rect(0, 0, side, side)
            portrait_sq.center = left_rect.center

            top_h = 88
            top_overlay = pygame.Rect(portrait_sq.left, portrait_sq.top, portrait_sq.width, top_h)
            draw_overlay_panel(top_overlay, alpha=190)

            # Name (avoid showing class label as the "name")
            raw_name = str(getattr(self.game.character, "name", "") or "").strip()
            class_value = ""
            try:
                class_value = str("").strip()
            except Exception:
                class_value = ""
            show_name = raw_name
            if raw_name and class_value and raw_name.lower() == class_value.lower():
                show_name = ""
            if show_name:
                blit_text_outlined(
                    text=show_name,
                    font=self._font_body,
                    color=self.game.config.COLOR_TEXT,
                    pos=(top_overlay.left + 10, top_overlay.top + 10),
                )

            # Bars (PV/PE/PF)
            pv_cur = int(getattr(self.game.character, "health", 0))
            pv_max = int(getattr(self.game.character, "max_health", 1))

            # Placeholder resources until systems exist.
            pe_max = 100
            pe_cur = 65
            pf_max = 100
            pf_cur = 80

            # Thin line bars. Hover makes one bar thick.
            # Requirement: align bars to the top of the portrait and flush-left.
            # Place them inside the top overlay, below the name line.
            bar_area = pygame.Rect(portrait_sq.left, top_overlay.top + 44, portrait_sq.width, 34)

            bars = [
                (pv_cur, pv_max, self.game.config.COLOR_DANGER),
                (pe_cur, pe_max, derived_blue()),
                (pf_cur, pf_max, self.game.config.COLOR_SUCCESS),
            ]

            yb = bar_area.top
            gap_y = 2
            hit_h = 10
            for cur, mx, colr in bars:
                # Base rect used for hit-testing and default centering.
                base = pygame.Rect(bar_area.left, yb, bar_area.width, hit_h)
                # Pass a rect whose y is where this bar starts; draw_resource_bar will pick height.
                k = "pv" if colr == self.game.config.COLOR_DANGER else ("pf" if colr == self.game.config.COLOR_SUCCESS else "pe")
                draw_resource_bar(rect=base, value=cur, maximum=mx, bar_color=colr, key=k)

                # Detect decreases to trigger ripple.
                try:
                    prev = int(self._last_resource_values.get(k, -1))
                except Exception:
                    prev = -1
                if prev >= 0 and int(cur) < prev:
                    try:
                        now_ms = int(pygame.time.get_ticks())
                    except Exception:
                        now_ms = 0
                    self._bar_ripples[str(k)] = {"start_ms": int(now_ms), "duration_ms": 520}
                self._last_resource_values[str(k)] = int(cur)

                # Reflow: if hovered, the function draws a thicker bar starting at base.top.
                # We approximate the consumed height based on hover state.
                consumed = 16 if base.inflate(0, 10).collidepoint(mouse_pos) else 4
                yb += consumed + gap_y

            # Enemy HP decrease ripple (top combat bar)
            if self._combat_active:
                try:
                    prev_e = int(self._last_resource_values.get("enemy_hp", -1))
                except Exception:
                    prev_e = -1
                if prev_e >= 0 and int(self._combat_enemy_hp) < prev_e:
                    try:
                        now_ms = int(pygame.time.get_ticks())
                    except Exception:
                        now_ms = 0
                    self._bar_ripples["enemy_hp"] = {"start_ms": int(now_ms), "duration_ms": 520}
                self._last_resource_values["enemy_hp"] = int(self._combat_enemy_hp)

            # Attribute icons column (with single-digit placeholder numbers)
            icon_w = 36
            icon_gap = 10
            # Requirement: align icons flush-left to the portrait.
            col = pygame.Rect(portrait_sq.left, portrait_sq.top + top_h, icon_w, portrait_sq.height - top_h)

            # Single-digit placeholders (you said nothing goes above 9)
            icons = [
                ("torso", "9"),
                ("brain", "8"),
                ("talk", "7"),
                ("star", "5"),
                ("clover", "3"),
            ]
            y = col.top
            for icon_key, num in icons:
                r = pygame.Rect(col.left, y, icon_w, icon_w)
                draw_overlay_panel(r, alpha=170)
                # Real icon library (Font Awesome glyphs via ui.attribute_icons)
                fn = ICONS.get(icon_key)
                if fn:
                    hovered_icon = r.collidepoint(mouse_pos)
                    icon_rect = r.inflate(-6, -6)
                    if hovered_icon:
                        icon_rect = r.inflate(8, 8)
                    fn(surface, icon_rect, self.game.config.COLOR_TEXT)

                    if hovered_icon:
                        num1 = (num or "0")[:1]
                        tw, th = self._font_icon_num.size(num1)
                        blit_text_outlined(
                            text=num1,
                            font=self._font_icon_num,
                            color=self.game.config.COLOR_TIME,
                            pos=(r.centerx - tw // 2, r.centery - th // 2),
                            outline_px=2,
                        )
                y += icon_w + icon_gap

        # --- Environment / NPC portrait (right): placeholder portrait + text overlay ---
        pygame.draw.rect(surface, _dark_amber_bg(), right_rect)
        draw_art_deco_frame(surface, right_rect, self.game.config.COLOR_TEXT_DIM, thickness=2)

        ph = _ensure_portrait_placeholder()
        if ph is not None:
            side = min(right_rect.width, right_rect.height)
            portrait_sq = pygame.Rect(0, 0, side, side)
            portrait_sq.center = right_rect.center
            scaled = pygame.transform.smoothscale(ph, (side, side))
            surface.blit(scaled, portrait_sq.topleft)

        node_id = int(getattr(self._map, "current_node_id", 0))
        node_name = "(desconhecido)"
        try:
            node_name = self._map.get_node_display_name(node_id)
        except Exception:
            node_name = "(desconhecido)"

        side = min(right_rect.width, right_rect.height)
        portrait_sq = pygame.Rect(0, 0, side, side)
        portrait_sq.center = right_rect.center
        top_h = 88
        top_overlay = pygame.Rect(portrait_sq.left, portrait_sq.top, portrait_sq.width, top_h)
        draw_overlay_panel(top_overlay, alpha=190)
        blit_text_outlined(text="AMBIENTE", font=self._font_body, color=self.game.config.COLOR_TEXT_DIM, pos=(top_overlay.left + 10, top_overlay.top + 10))
        blit_text_outlined(text=(node_name or "(desconhecido)"), font=self._font_body, color=self.game.config.COLOR_TEXT, pos=(top_overlay.left + 10, top_overlay.top + 44))

        # Center console
        pygame.draw.rect(surface, self.game.config.COLOR_CONSOLE_BG, console_rect)
        draw_art_deco_frame(surface, console_rect, self.game.config.COLOR_TEXT_DIM, thickness=2)
        self.game.console.render(surface, rect=console_rect, mouse_pos=self.game.get_mouse_pos())

        # Floating damage/heal counters (combat only)
        if self._combat_active and self._combat_floaters:
            try:
                now_ms = int(pygame.time.get_ticks())
            except Exception:
                now_ms = 0
            keep: list[dict] = []
            for f in self._combat_floaters:
                start = int(f.get("start_ms", 0))
                dur = int(f.get("duration_ms", 900) or 900)
                age = max(0, now_ms - start)
                if age > dur:
                    continue

                p = age / float(max(1, dur))
                alpha = int(255 * (1.0 - p))
                rise = int(f.get("rise_px", 38) or 38)
                x = int(f.get("x", 0))
                y0 = int(f.get("y", 0))
                y = int(y0 - (p * rise))

                txt = str(f.get("text", ""))
                col = tuple(f.get("color", self.game.config.COLOR_TEXT))
                surf_txt = self._font_bar_value.render(txt, True, col)
                try:
                    surf_txt.set_alpha(alpha)
                except Exception:
                    pass
                surface.blit(surf_txt, (x - surf_txt.get_width() // 2, y - surf_txt.get_height()))

                keep.append(f)
            self._combat_floaters = keep

        # --- Modal buttons row (bottom bar, not overlapping console) ---
        btn_labels = [
            ("status", "STATUS"),
            ("habilidade", "HABILIDADE"),
            ("diario", "DIÁRIO"),
            ("opcoes", "OPÇÕES"),
        ]

        pygame.draw.rect(surface, self.game.config.COLOR_CONSOLE_BG, bar_rect)
        draw_art_deco_frame(surface, bar_rect, self.game.config.COLOR_TEXT_DIM, thickness=2)

        btn_h = 32
        btn_gap = 10
        btn_y = bar_rect.centery - btn_h // 2
        total_w = 0
        btn_sizes: list[tuple[str, str, int]] = []
        for key, label in btn_labels:
            tw = self._font_body.size(label)[0]
            bw = max(110, tw + 24)
            btn_sizes.append((key, label, bw))
            total_w += bw
        total_w += btn_gap * (len(btn_sizes) - 1)

        start_x = bar_rect.centerx - total_w // 2
        self._modal_button_rects = {}
        x = start_x
        for key, label, bw in btn_sizes:
            rect = pygame.Rect(x, btn_y, bw, btn_h)
            self._modal_button_rects[key] = rect
            is_hover = rect.collidepoint(mouse_pos)

            fill = self.game.config.COLOR_CONSOLE_BG
            border = self.game.config.COLOR_ACCENT if (is_hover or self._modal == key) else self.game.config.COLOR_TEXT_DIM
            text_color = self.game.config.COLOR_TEXT

            pygame.draw.rect(surface, fill, rect)
            draw_art_deco_frame(surface, rect, border, thickness=2)

            tw, th = self._font_body.size(label)
            blit_text_outlined(
                text=label,
                font=self._font_body,
                color=text_color,
                pos=(rect.centerx - tw // 2, rect.centery - th // 2),
            )

            x += bw + btn_gap

        # --- Bottom-right date (under portraits, Windows-like corner) ---
        def format_ymd(total_days: int) -> str:
            total_days = max(0, int(total_days))
            year = (total_days // 365) + 1
            day_of_year = total_days % 365
            month = (day_of_year // 30) + 1
            day = (day_of_year % 30) + 1
            return f"Ano {year}  Mês {month}  Dia {day}"

        try:
            world_days = getattr(self.game.time_system, "total_days", 0)
            run_days = 0
            if self.game.character and hasattr(self.game.character, "personal_time"):
                run_days = getattr(self.game.character.personal_time, "days_lived_this_run", 0)

            line1_txt = format_ymd(world_days)
            line2_txt = format_ymd(run_days)
            f1 = self._font_clock_main or self._font_body
            f2 = self._font_clock_sub or self._font_bar_value or self._font_body
            line1 = f1.render(line1_txt, True, self.game.config.COLOR_TEXT)
            line2 = f2.render(line2_txt, True, self.game.config.COLOR_TEXT_DIM)

            pad_x = 10
            pad_y = 6
            bw = max(line1.get_width(), line2.get_width()) + pad_x * 2
            bh = (line1.get_height() + 2 + line2.get_height()) + pad_y * 2
            bx = bar_rect.right - bw - 10
            by = bar_rect.bottom - bh - 6
            if by < bar_rect.top + 2:
                by = bar_rect.top + 2

            x1 = bx + bw - pad_x - line1.get_width()
            y1 = by + pad_y
            x2 = bx + bw - pad_x - line2.get_width()
            y2 = y1 + line1.get_height() + 2

            back_rect = pygame.Rect(bx, by, bw, bh)
            back = pygame.Surface((back_rect.width, back_rect.height), pygame.SRCALPHA)
            back.fill((*self.game.config.COLOR_CONSOLE_BG, 200))
            surface.blit(back, back_rect.topleft)

            blit_text_outlined(text=line1_txt, font=f1, color=self.game.config.COLOR_TEXT, pos=(x1, y1))
            blit_text_outlined(text=line2_txt, font=f2, color=self.game.config.COLOR_TEXT_DIM, pos=(x2, y2))
        except Exception:
            pass

        # --- Modal overlay (simple centered panel) ---
        if self._modal is not None:
            mw = int(w * 0.62)
            mh = int(h * 0.62)
            modal_rect = pygame.Rect(w // 2 - mw // 2, h // 2 - mh // 2, mw, mh)
            self._modal_rect = modal_rect

            pygame.draw.rect(surface, self.game.config.COLOR_CONSOLE_BG, modal_rect)
            draw_art_deco_frame(surface, modal_rect, self.game.config.COLOR_TEXT_DIM, thickness=2)

            # Header
            title_map = {
                "status": "status",
                "habilidade": "habilidade",
                "diario": "diário",
                "opcoes": "opções",
            }
            title = title_map.get(self._modal, self._modal)
            blit_text_outlined(
                text=title,
                font=self._font_title,
                color=self.game.config.COLOR_TEXT,
                pos=(modal_rect.left + 18, modal_rect.top + 14),
            )

            # Close button
            close_size = 34
            close_rect = pygame.Rect(modal_rect.right - close_size - 12, modal_rect.top + 12, close_size, close_size)
            self._modal_close_rect = close_rect
            pygame.draw.rect(surface, self.game.config.COLOR_CONSOLE_BG, close_rect)
            draw_art_deco_frame(surface, close_rect, self.game.config.COLOR_TEXT_DIM, thickness=2)
            xw, xh = self._font_body.size("X")
            blit_text_outlined(
                text="X",
                font=self._font_body,
                color=self.game.config.COLOR_TEXT,
                pos=(close_rect.centerx - xw // 2, close_rect.centery - xh // 2),
            )

            # Body (placeholders, no extra systems)
            y0 = modal_rect.top + 70
            lines: list[str] = []
            if self._modal == "status":
                if self.game.character:
                    lines = [
                        f"Nome: {self.game.character.name}",
                        f"Classe: {getattr(getattr(self.game.character, 'char_class', None), 'value', '—')}",
                        f"Idade: {self.game.character.age}",
                        f"HP: {self.game.character.health}/{self.game.character.max_health}",
                    ]
                else:
                    lines = ["(sem personagem)"]
            elif self._modal == "habilidade":
                lines = ["(habilidades ainda não implementadas)"]
            elif self._modal == "diario":
                lines = ["(diário ainda não implementado)"]
            elif self._modal == "opcoes":
                lines = ["(opções ainda não implementadas)"]

            yy = y0
            for line in lines:
                blit_text_outlined(
                    text=line,
                    font=self._font_body,
                    color=self.game.config.COLOR_TEXT,
                    pos=(modal_rect.left + 18, yy),
                )
                yy += self._font_body.get_height() + 10

            hh = self._font_body.get_height()
            blit_text_outlined(
                text="ESC fecha",
                font=self._font_body,
                color=self.game.config.COLOR_TEXT_DIM,
                pos=(modal_rect.left + 18, modal_rect.bottom - hh - 18),
            )

    def get_current_node(self) -> int:
        return int(getattr(self._map, "current_node_id", 0))

    def set_current_node(self, node_id: int) -> None:
        try:
            node_id = int(node_id)
            if 0 <= node_id < len(self._map.nodes):
                self._map.current_node_id = node_id
                self._last_node = node_id
        except Exception:
            return
