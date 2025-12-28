from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, Optional

import pygame

from core.config import Config
from ui.attribute_icons import ICONS


@dataclass
class ConsoleLine:
    text: str
    color: tuple[int, int, int] | None = None
    revealed: int = 0

    def is_complete(self) -> bool:
        return self.revealed >= len(self.text)


class Console:
    """A small always-on narrative console rendered on top of the game."""

    def __init__(self, config: Config):
        self.config = config
        self._lines: Deque[ConsoleLine] = deque(maxlen=200)
        self._font: Optional[pygame.font.Font] = None
        self._font_size = 18
        self._padding = 10
        self._height = 170

        # Player interaction mode (speak/do/think)
        self._player_mode: str = "say"  # one of: say, do, think
        self._last_console_rect: pygame.Rect | None = None
        self._mode_button_rects: dict[str, pygame.Rect] = {}

        # Typewriter effect
        self._chars_per_sec: float = 70.0
        self._type_accum: float = 0.0

        # Input mode (used for NPC dialogue)
        self._input_active: bool = False
        self._input_text: str = ""
        self._input_prompt: str = "> "
        self._on_submit: Callable[[str], None] | None = None

        # Input history + navigation (while input is active)
        self._input_history: Deque[str] = deque(maxlen=50)
        self._history_index: int = -1
        self._history_saved_current: str = ""

        # Autocomplete
        self._autocomplete_max: int = 12

        # Optional large action button (e.g., combat)
        self._action_button_label: str | None = None
        self._action_button_enabled: bool = True
        self._action_button_rect: pygame.Rect | None = None
        self._on_action_button: Callable[[], None] | None = None

    def get_height(self) -> int:
        return int(self._height)

    def set_action_button(self, *, label: str, on_click: Callable[[], None] | None, enabled: bool = True) -> None:
        self._action_button_label = str(label or "").strip() or None
        self._on_action_button = on_click
        self._action_button_enabled = bool(enabled)

    def clear_action_button(self) -> None:
        self._action_button_label = None
        self._on_action_button = None
        self._action_button_rect = None
        self._action_button_enabled = True

    def get_player_mode(self) -> str:
        return str(self._player_mode or "say")

    def set_player_mode(self, mode: str) -> None:
        m = str(mode or "say").strip().lower()
        if m in ("say", "speak", "fala"):
            self._player_mode = "say"
        elif m in ("do", "faz", "acao", "ação", "action"):
            self._player_mode = "do"
        elif m in ("think", "pensa", "pensar"):
            self._player_mode = "think"
        else:
            self._player_mode = "say"

    def _mode_label(self) -> str:
        mode = self.get_player_mode()
        if mode == "do":
            return "Você faz"
        if mode == "think":
            return "Você pensa"
        return "Você fala"

    def _mode_color(self) -> tuple[int, int, int]:
        mode = self.get_player_mode()
        if mode == "do":
            return self.config.COLOR_DANGER
        if mode == "think":
            return self.config.COLOR_TIME
        return self.config.COLOR_TEXT

    def _blend(self, a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
        tt = float(max(0.0, min(1.0, t)))
        return (
            int(a[0] * (1.0 - tt) + b[0] * tt),
            int(a[1] * (1.0 - tt) + b[1] * tt),
            int(a[2] * (1.0 - tt) + b[2] * tt),
        )

    def _compute_mode_buttons(self, console_rect: pygame.Rect, *, line_height: int) -> dict[str, pygame.Rect]:
        # Buttons sit on the bottom-left, stacked vertically.
        size = 22
        gap = 6
        x0 = console_rect.left + self._padding
        y_bottom = console_rect.bottom - self._padding - size
        return {
            "say": pygame.Rect(x0, y_bottom - 2 * (size + gap), size, size),
            "do": pygame.Rect(x0, y_bottom - 1 * (size + gap), size, size),
            "think": pygame.Rect(x0, y_bottom, size, size),
        }

    def _draw_speech_icon(self, surface: pygame.Surface, rect: pygame.Rect, color: tuple[int, int, int]) -> None:
        pad = 5
        bubble = pygame.Rect(rect.left + pad, rect.top + pad, rect.width - 2 * pad, rect.height - 2 * pad)
        bubble.height = max(6, bubble.height - 4)
        pygame.draw.rect(surface, color, bubble, width=2, border_radius=4)
        # Tail
        tail = [
            (bubble.left + 6, bubble.bottom),
            (bubble.left + 12, bubble.bottom),
            (bubble.left + 8, bubble.bottom + 5),
        ]
        pygame.draw.polygon(surface, color, tail, width=2)

    def _draw_hand_icon(self, surface: pygame.Surface, rect: pygame.Rect, color: tuple[int, int, int]) -> None:
        # Minimalist hand: palm + 3 fingers.
        cx, cy = rect.center
        palm = pygame.Rect(0, 0, rect.width - 12, rect.height - 12)
        palm.center = (cx, cy + 2)
        pygame.draw.rect(surface, color, palm, width=2, border_radius=3)
        fx = palm.left + 2
        for i in range(3):
            finger = pygame.Rect(fx + i * 6, palm.top - 6, 4, 8)
            pygame.draw.rect(surface, color, finger, width=2, border_radius=2)

    def _draw_head_icon(self, surface: pygame.Surface, rect: pygame.Rect, color: tuple[int, int, int]) -> None:
        # Minimalist head: circle + neck.
        cx, cy = rect.center
        pygame.draw.circle(surface, color, (cx, cy - 2), max(5, rect.width // 4), width=2)
        neck = pygame.Rect(0, 0, 8, 8)
        neck.center = (cx, cy + 7)
        pygame.draw.rect(surface, color, neck, width=2, border_radius=2)

    def _buttons_reserved_width(self) -> int:
        rects = list((self._mode_button_rects or {}).values())
        if not rects:
            return 0
        left = min(r.left for r in rects)
        right = max(r.right for r in rects)
        return int(max(0, (right - left) + 10))

    def _ensure_font(self) -> pygame.font.Font:
        if self._font is None:
            # Prefer monospace fonts to resemble a CRT terminal.
            font_name = None
            try:
                for candidate in getattr(self.config, "FONT_MONO_PREFERRED", ()):
                    if pygame.font.match_font(candidate):
                        font_name = candidate
                        break
            except Exception:
                font_name = None
            self._font = pygame.font.SysFont(font_name, self._font_size)
        return self._font

    def _sanitize_text(self, text: str) -> str:
        # Remove null bytes and most control characters that render as "unknown" glyphs.
        s = str(text or "")
        if "\x00" in s:
            s = s.replace("\x00", "")
        # Normalize newlines; keep \n for wrapping.
        s = s.replace("\r\n", "\n").replace("\r", "\n")
        # Remove other control chars except \n and \t.
        out_chars: list[str] = []
        for ch in s:
            o = ord(ch)
            if ch in ("\n", "\t"):
                out_chars.append(ch)
            elif o < 32:
                continue
            else:
                out_chars.append(ch)
        return "".join(out_chars)

    def add_line(self, text: str, *, color: tuple[int, int, int] | None = None) -> None:
        clean = self._sanitize_text(text)
        line = ConsoleLine(text=clean, color=color)
        # Empty lines appear instantly.
        if not clean:
            line.revealed = 0
        self._lines.append(line)

    def is_input_active(self) -> bool:
        return bool(self._input_active)

    def is_text_animating(self) -> bool:
        """True when any printed console line is still being revealed."""
        for ln in self._lines:
            if not ln.is_complete():
                return True
        return False

    def skip_typewriter(self) -> bool:
        """Instantly reveal any currently-typing lines.

        Returns True if anything was revealed.
        """
        changed = False
        for ln in self._lines:
            if not ln.is_complete():
                ln.revealed = len(ln.text)
                changed = True
        if changed:
            self._type_accum = 0.0
        return changed

    def cycle_player_mode(self, direction: int) -> None:
        """Cycle mode in the order: say -> do -> think."""
        order = ["say", "do", "think"]
        try:
            idx = order.index(self.get_player_mode())
        except Exception:
            idx = 0
        step = 1 if int(direction) >= 0 else -1
        self._player_mode = order[(idx + step) % len(order)]

    def get_input_intent(self) -> str:
        """Return an intent identifier for the current input.

        Used to drive autocomplete suggestions.
        """
        txt = (self._input_text or "")
        if txt.lstrip().startswith("/"):
            return "command"
        mode = self.get_player_mode().strip().lower()
        if mode in ("do", "think", "say"):
            return mode
        return "say"

    def _autocomplete_items(self, intent: str) -> list[str]:
        # Minimal, offline-friendly suggestions (no extra dependencies).
        intent = str(intent or "").strip().lower()
        if intent == "command":
            return [
                "/ajuda",
                "/visao",
                "/dado d20",
                "/dado d6",
                "/dado d10",
            ]
        if intent == "do":
            return [
                "viajar",
                "explorar",
                "inspecionar",
                "descansar",
                "procurar sucata",
                "atacar",
            ]
        if intent == "think":
            return [
                "onde estou",
                "o que fazer agora",
                "quais ações posso tomar aqui",
                "o que é este lugar",
                "/ajuda",
            ]
        # say
        return [
            "olá",
            "quem é você",
            "o que você sabe",
            "preciso de ajuda",
            "onde estou",
        ]

    def get_autocomplete_suggestion(self) -> str | None:
        """Return the best full suggestion for the current input, if any."""
        raw = (self._input_text or "")
        low = raw.strip().lower()
        intent = self.get_input_intent()
        items = self._autocomplete_items(intent)

        if not items:
            return None

        # Prefer prefix matches.
        if low:
            for s in items:
                sl = s.lower()
                if sl.startswith(low) and sl != low:
                    return s
            return None

        # Empty input: suggest the first item.
        return items[0]

    def apply_autocomplete(self) -> bool:
        sug = self.get_autocomplete_suggestion()
        if not sug:
            return False
        self._input_text = str(sug)
        return True

    def _history_reset(self) -> None:
        self._history_index = -1
        self._history_saved_current = ""

    def _history_prev(self) -> bool:
        if not self._input_history:
            return False
        if self._history_index < 0:
            self._history_saved_current = self._input_text
            self._history_index = len(self._input_history) - 1
        else:
            self._history_index = max(0, self._history_index - 1)
        try:
            self._input_text = list(self._input_history)[self._history_index]
        except Exception:
            return False
        return True

    def _history_next(self) -> bool:
        if not self._input_history:
            return False
        if self._history_index < 0:
            return False
        self._history_index += 1
        if self._history_index >= len(self._input_history):
            self._history_reset()
            self._input_text = self._history_saved_current
            return True
        try:
            self._input_text = list(self._input_history)[self._history_index]
        except Exception:
            return False
        return True

    def is_click_locked(self) -> bool:
        """True when the game should ignore click interactions.

        Requirement: while text is being typed (by game or player), do not allow clicking.
        """
        return self.is_input_active() or self.is_text_animating()

    def start_input(self, *, on_submit: Callable[[str], None], prompt: str = "> ") -> None:
        self._input_active = True
        self._input_text = ""
        self._input_prompt = str(prompt or "> ")
        self._on_submit = on_submit
        self._history_reset()
        try:
            pygame.key.start_text_input()
        except Exception:
            pass

    def stop_input(self) -> None:
        self._input_active = False
        self._input_text = ""
        self._on_submit = None
        self._history_reset()
        try:
            pygame.key.stop_text_input()
        except Exception:
            pass

    def handle_event(self, event: pygame.event.Event) -> bool:
        """Handle typing while input mode is active.

        Returns True if the event was consumed.
        """
        # Mode buttons are clickable even while input is active.
        if event.type == pygame.MOUSEBUTTONDOWN and getattr(event, "button", None) == 1:
            pos = getattr(event, "pos", None)
            if isinstance(pos, (tuple, list)) and len(pos) >= 2:
                # Large action button (e.g. combat)
                abr = self._action_button_rect
                if abr is not None and abr.collidepoint(int(pos[0]), int(pos[1])):
                    if self._action_button_enabled and self._on_action_button is not None:
                        try:
                            self._on_action_button()
                        except Exception:
                            pass
                    return True

                for mode, r in (self._mode_button_rects or {}).items():
                    if r.collidepoint(int(pos[0]), int(pos[1])):
                        self.set_player_mode(mode)
                        return True

        if not self._input_active:
            return False

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.stop_input()
                return True

            if event.key == pygame.K_BACKSPACE:
                self._input_text = self._input_text[:-1]
                return True

            if event.key == pygame.K_UP:
                self._history_prev()
                return True

            if event.key == pygame.K_DOWN:
                self._history_next()
                return True

            if event.key == pygame.K_TAB:
                self.apply_autocomplete()
                return True

            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                text = self._input_text.strip()
                cb = self._on_submit

                if text:
                    # Store in history (dedupe consecutive equals).
                    try:
                        if not self._input_history or self._input_history[-1] != text:
                            self._input_history.append(text)
                    except Exception:
                        pass

                self.stop_input()
                if cb is not None:
                    cb(text)
                return True
            # Do not append event.unicode here.
            # On some platforms pygame emits both KEYDOWN(unicode) and TEXTINPUT,
            # which results in duplicated characters like "oollaa".
            return True

        if event.type == pygame.TEXTINPUT:
            txt = getattr(event, "text", "")
            if isinstance(txt, str) and txt:
                if len(self._input_text) < 120:
                    self._input_text += txt
                return True

        return False

    def clear(self) -> None:
        self._lines.clear()

    def _advance_typewriter(self, dt: float) -> None:
        if dt <= 0:
            return
        if not self._lines:
            return

        self._type_accum += float(dt) * float(self._chars_per_sec)
        budget = int(self._type_accum)
        if budget <= 0:
            return
        self._type_accum -= float(budget)

        # Reveal characters sequentially (oldest unfinished line first).
        while budget > 0:
            target: ConsoleLine | None = None
            for ln in self._lines:
                if not ln.is_complete():
                    target = ln
                    break
            if target is None:
                break

            remaining = len(target.text) - target.revealed
            if remaining <= 0:
                target.revealed = len(target.text)
                continue

            step = min(budget, remaining)
            target.revealed += step
            budget -= step

    def update(self, dt: float) -> None:
        self._advance_typewriter(dt)

    def render(
        self,
        surface: pygame.Surface,
        rect: Optional[pygame.Rect] = None,
        mouse_pos: tuple[int, int] | None = None,
    ) -> None:
        font = self._ensure_font()
        width, height = surface.get_size()

        if rect is None:
            console_rect = pygame.Rect(0, height - self._height, width, self._height)
        else:
            console_rect = rect

        pygame.draw.rect(surface, self.config.COLOR_CONSOLE_BG, console_rect)
        self._last_console_rect = console_rect

        line_height = font.get_linesize()

        # Compute mode button rectangles once per frame.
        self._mode_button_rects = self._compute_mode_buttons(console_rect, line_height=line_height)

        # Compute action button rect once per frame.
        self._action_button_rect = None
        if self._action_button_label:
            btn_h = max(34, line_height + 12)
            btn_w = min(260, max(160, console_rect.width // 4))
            bx = console_rect.right - self._padding - btn_w
            by = console_rect.bottom - self._padding - btn_h
            self._action_button_rect = pygame.Rect(bx, by, btn_w, btn_h)
        reserved_for_input = 1 if self._input_active else 0
        max_rows = max(1, (self._height - 2 * self._padding) // line_height)
        max_rows = max(1, max_rows - reserved_for_input)
        max_text_w = max(0, console_rect.width - 2 * self._padding)

        def split_long_word(word: str) -> list[str]:
            if not word:
                return [""]
            parts: list[str] = []
            i = 0
            while i < len(word):
                # Find largest prefix that fits
                lo, hi = 1, len(word) - i + 1
                best = 1
                while lo < hi:
                    mid = (lo + hi) // 2
                    candidate = word[i : i + mid]
                    if font.size(candidate)[0] <= max_text_w:
                        best = mid
                        lo = mid + 1
                    else:
                        hi = mid
                parts.append(word[i : i + best])
                i += best
            return parts

        def wrap_text(text: str) -> list[str]:
            text = self._sanitize_text(text)
            if not text:
                return [""]
            # Keep explicit line breaks
            paragraphs = text.split("\n")
            out: list[str] = []
            for p in paragraphs:
                if not p:
                    out.append("")
                    continue
                words = p.replace("\t", " ").split(" ")
                line = ""
                for w in words:
                    if w == "":
                        continue
                    candidate = w if not line else f"{line} {w}"
                    if font.size(candidate)[0] <= max_text_w:
                        line = candidate
                        continue

                    if line:
                        out.append(line)
                        line = ""

                    if font.size(w)[0] <= max_text_w:
                        line = w
                    else:
                        # Hard-break very long words
                        chunks = split_long_word(w)
                        out.extend(chunks[:-1])
                        line = chunks[-1]
                out.append(line)
            return out

        # Build all visible rows (with typing applied).
        rows: list[tuple[str, tuple[int, int, int]]] = []
        for ln in self._lines:
            raw = ln.text[: max(0, min(len(ln.text), int(ln.revealed)))]
            color = ln.color
            if color is None:
                color = self.config.COLOR_TEXT if raw.strip() else self.config.COLOR_TEXT_DIM
            for r in wrap_text(raw):
                rows.append((r, color))

        visible_rows = rows[-max_rows:]
        y = console_rect.top + self._padding
        for text_row, color in visible_rows:
            text_surf = font.render(text_row, True, color)
            surface.blit(text_surf, (console_rect.left + self._padding, y))
            y += line_height

        if self._input_active:
            # Input line at the bottom
            prompt = self._input_prompt
            mode_label = self._mode_label()
            mode_color = self._mode_color()
            # Light mode tint behind the input row.
            bg = self._blend(self.config.COLOR_CONSOLE_BG, mode_color, 0.10 if self.get_player_mode() != "say" else 0.06)
            input_row_rect = pygame.Rect(
                console_rect.left,
                console_rect.bottom - self._padding - line_height - 4,
                console_rect.width,
                line_height + 6,
            )
            pygame.draw.rect(surface, bg, input_row_rect)
            # Blinking caret to indicate input is available.
            caret_on = False
            try:
                caret_on = (pygame.time.get_ticks() // 500) % 2 == 0
            except Exception:
                caret_on = True
            caret = "|" if caret_on else ""
            # Shift input to the right so it doesn't overlap mode buttons.
            buttons_w = self._buttons_reserved_width()

            base = f"[{mode_label}] {prompt}{self._input_text}"
            base = self._sanitize_text(base).replace("\n", " ")

            # Autocomplete ghost (only when it fits without trimming).
            sug = self.get_autocomplete_suggestion()
            suffix = ""
            if sug:
                try:
                    low = (self._input_text or "").strip().lower()
                    if low and sug.lower().startswith(low) and sug.strip() != (self._input_text or "").strip():
                        suffix = sug.strip()[len((self._input_text or "").strip()) :]
                except Exception:
                    suffix = ""

            x0 = console_rect.left + self._padding + buttons_w
            y0 = console_rect.bottom - self._padding - line_height

            # If the full visual line would overflow, fall back to the old "trim-left" behavior.
            full_preview = f"{base}{caret}"
            if suffix:
                full_preview = f"{base}{suffix}{caret}"
            if font.size(full_preview)[0] > max_text_w:
                line = f"{base}{caret}"
                while line and font.size(line)[0] > max_text_w:
                    line = line[1:]
                text_surf = font.render(line, True, mode_color)
                surface.blit(text_surf, (x0, y0))
            else:
                base_surf = font.render(f"{base}", True, mode_color)
                surface.blit(base_surf, (x0, y0))
                x = x0 + base_surf.get_width()
                if suffix:
                    sug_color = self.config.COLOR_TEXT_DIM
                    suf_surf = font.render(suffix, True, sug_color)
                    surface.blit(suf_surf, (x, y0))
                    x += suf_surf.get_width()
                caret_surf = font.render(caret, True, mode_color)
                surface.blit(caret_surf, (x0 + base_surf.get_width(), y0))

        # Action button (drawn above the background; independent of input).
        if self._action_button_rect and self._action_button_label:
            r = self._action_button_rect
            base = self.config.COLOR_TEXT if self._action_button_enabled else self.config.COLOR_TEXT_DIM
            fill = self._blend(self.config.COLOR_CONSOLE_BG, base, 0.10 if self._action_button_enabled else 0.05)
            pygame.draw.rect(surface, fill, r, border_radius=6)
            pygame.draw.rect(surface, base, r, width=2, border_radius=6)
            lab = self._sanitize_text(self._action_button_label).replace("\n", " ")
            t = font.render(lab, True, base)
            surface.blit(t, (r.centerx - t.get_width() // 2, r.centery - t.get_height() // 2))

        # Mode buttons + hover tooltip
        if mouse_pos is None:
            try:
                mouse_pos = pygame.mouse.get_pos()
            except Exception:
                mouse_pos = None

        if self._mode_button_rects:
            selected = self.get_player_mode()
            hover_text = ""
            hover_mode: str | None = None
            if mouse_pos is not None:
                for mode, r in self._mode_button_rects.items():
                    if r.collidepoint(int(mouse_pos[0]), int(mouse_pos[1])):
                        hover_mode = mode
                        break

            for mode, r in self._mode_button_rects.items():
                base = self.config.COLOR_TEXT_DIM if not self._input_active else self.config.COLOR_TEXT
                icon_color = base
                if mode == selected:
                    icon_color = self._mode_color()
                # Button frame
                pygame.draw.rect(surface, self._blend(self.config.COLOR_CONSOLE_BG, icon_color, 0.08), r)
                pygame.draw.rect(surface, icon_color, r, width=2, border_radius=4)
                # Icon
                if mode == "say":
                    ICONS.get("talk", self._draw_speech_icon)(surface, r, icon_color)
                elif mode == "do":
                    ICONS.get("hand", self._draw_hand_icon)(surface, r, icon_color)
                else:
                    ICONS.get("brain", self._draw_head_icon)(surface, r, icon_color)

            if hover_mode:
                if hover_mode == "say":
                    hover_text = "Você fala"
                elif hover_mode == "do":
                    hover_text = "Você faz"
                else:
                    hover_text = "Você pensa"

            if hover_text:
                tip_surf = font.render(hover_text, True, self.config.COLOR_TEXT)
                tip_w, tip_h = tip_surf.get_size()
                anchor = self._mode_button_rects.get(hover_mode or "say")
                if anchor:
                    tip_rect = pygame.Rect(anchor.left, anchor.top - tip_h - 8, tip_w + 10, tip_h + 6)
                    pygame.draw.rect(surface, self.config.COLOR_CONSOLE_BG, tip_rect)
                    pygame.draw.rect(surface, self.config.COLOR_TEXT_DIM, tip_rect, width=1)
                    surface.blit(tip_surf, (tip_rect.left + 5, tip_rect.top + 3))
