from __future__ import annotations

import math
from dataclasses import dataclass

import pygame

from ui.deco import draw_art_deco_frame

from core.config import Config


@dataclass(frozen=True, slots=True)
class DiceOverlayPayload:
    die_sides: int
    total: int
    over_max: bool


class DiceOverlay:
    """Small animated check overlay rendered as a manometer (gauge).

    UX requirements (updated):
    - draw a manometer-like dial (no GIF)
    - numbers inside indicate min/max based on requested die (1..dN)
    - animate: slide in from the right, spin needle, then show result, then slide out
    - position: upper-half of the environment screen, bottom-right of that half
    - if final total > die max, do a flash effect
    - if multiple rolls happen, show multiple gauges stacked slightly above
    """

    def __init__(self, config: Config):
        self.config = config

        self._font: pygame.font.Font | None = None

        # Multiple active overlays (stacked)
        self._entries: list[_GaugeEntry] = []
        self._max_entries: int = 4

    def _ensure_font(self, px: int) -> pygame.font.Font:
        if self._font is None or self._font.get_height() != px:
            font_name = None
            for candidate in getattr(self.config, "FONT_MONO_PREFERRED", ()):
                if pygame.font.match_font(candidate):
                    font_name = candidate
                    break
            self._font = pygame.font.SysFont(font_name, px, bold=True)
        return self._font

    def request_roll(self, *, die_sides: int, total: int, over_max: bool) -> None:
        """Start the animation for a new roll (adds a new stacked gauge)."""
        payload = DiceOverlayPayload(die_sides=int(die_sides), total=int(total), over_max=bool(over_max))

        # Keep newest last; drop oldest if too many.
        if len(self._entries) >= self._max_entries:
            self._entries.pop(0)
        self._entries.append(_GaugeEntry(payload=payload))

    def is_active(self) -> bool:
        return bool(self._entries)

    def update(self, dt: float) -> None:
        if not self._entries:
            return

        dt = max(0.0, float(dt))
        alive: list[_GaugeEntry] = []
        for e in self._entries:
            e.update(dt)
            if not e.is_finished():
                alive.append(e)
        self._entries = alive

    def _compute_rect(self, surface: pygame.Surface) -> pygame.Rect:
        w, h = surface.get_size()
        half_h = h // 2

        # Smaller than previous version.
        size = int(min(w, half_h) * 0.16)
        size = max(86, min(150, size))

        margin = 16
        x = (w - margin - size)
        y = (half_h - margin - size)
        return pygame.Rect(x, y, size, size)

    def render(self, surface: pygame.Surface) -> None:
        if not self._entries:
            return

        base_rect = self._compute_rect(surface)
        gap = 10

        # Draw oldest first, newest last (on top)
        for idx, e in enumerate(self._entries):
            rect = base_rect.copy()
            rect.y -= idx * (rect.height + gap)

            # Slide-in/out from the right.
            slide_px = int(rect.width * 0.95)
            rect.x += int(slide_px * (1.0 - e.slide_visibility()))

            self._render_gauge(surface, rect, e)

    def _render_gauge(self, surface: pygame.Surface, rect: pygame.Rect, e: _GaugeEntry) -> None:
        payload = e.payload

        # Backing panel
        back = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
        back.fill((*self.config.COLOR_CONSOLE_BG, 190))
        surface.blit(back, rect.topleft)

        # Dial geometry
        cx, cy = rect.center
        r = rect.width // 2 - 10

        # Outer ring
        pygame.draw.circle(surface, self.config.COLOR_TEXT_DIM, (cx, cy), r, 2)
        pygame.draw.circle(surface, self.config.COLOR_CONSOLE_BG, (cx, cy), max(1, r - 7), 0)

        # Arc (gauge sweep)
        # Sweep from 210° (left-down) to -30° (right-down)
        start_ang = math.radians(210)
        end_ang = math.radians(-30)
        arc_rect = pygame.Rect(0, 0, (r - 2) * 2, (r - 2) * 2)
        arc_rect.center = (cx, cy)
        try:
            pygame.draw.arc(surface, self.config.COLOR_TEXT_DIM, arc_rect, start_ang, end_ang, 2)
        except Exception:
            pass

        # Tick marks (simple)
        ticks = 9
        for i in range(ticks + 1):
            t = i / ticks
            ang = _lerp_angle(start_ang, end_ang, t)
            x1 = int(cx + math.cos(ang) * (r - 4))
            y1 = int(cy + math.sin(ang) * (r - 4))
            x2 = int(cx + math.cos(ang) * (r - 12))
            y2 = int(cy + math.sin(ang) * (r - 12))
            pygame.draw.line(surface, self.config.COLOR_TEXT_DIM, (x1, y1), (x2, y2), 2)

        # Min/Max labels (inside)
        font = self._ensure_font(max(12, int(rect.width * 0.16)))
        min_txt = font.render("1", True, self.config.COLOR_TEXT_DIM)
        max_txt = font.render(str(int(payload.die_sides)), True, self.config.COLOR_TEXT_DIM)

        # Place near left and right bottom of the sweep
        lx = int(cx + math.cos(start_ang) * (r - 26)) - min_txt.get_width() // 2
        ly = int(cy + math.sin(start_ang) * (r - 26)) - min_txt.get_height() // 2
        rx = int(cx + math.cos(end_ang) * (r - 26)) - max_txt.get_width() // 2
        ry = int(cy + math.sin(end_ang) * (r - 26)) - max_txt.get_height() // 2
        surface.blit(min_txt, (lx, ly))
        surface.blit(max_txt, (rx, ry))

        # Needle
        needle_ang = e.needle_angle(start_ang, end_ang)
        nx = int(cx + math.cos(needle_ang) * (r - 16))
        ny = int(cy + math.sin(needle_ang) * (r - 16))
        pygame.draw.line(surface, self.config.COLOR_TEXT, (cx, cy), (nx, ny), 3)
        pygame.draw.circle(surface, self.config.COLOR_TEXT, (cx, cy), 4, 0)

        # Border
        draw_art_deco_frame(surface, rect, self.config.COLOR_TEXT_DIM, thickness=1)

        # Result number overlay while holding
        if e.phase == "hold":
            num_font = self._ensure_font(max(18, int(rect.width * 0.30)))
            txt = str(int(payload.total))
            base = num_font.render(txt, True, self.config.COLOR_TEXT)
            shadow = num_font.render(txt, True, self.config.COLOR_CONSOLE_BG)
            x = rect.centerx - base.get_width() // 2
            y = rect.centery - base.get_height() // 2
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                surface.blit(shadow, (x + dx, y + dy))
            surface.blit(base, (x, y))

        # Flash effect if best (final > die max)
        if e.phase == "hold" and payload.over_max:
            alpha = e.flash_alpha()
            if alpha > 0:
                flash = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
                flash.fill((*self.config.COLOR_SUCCESS, alpha))
                surface.blit(flash, rect.topleft)
                pygame.draw.rect(surface, self.config.COLOR_SUCCESS, rect, 3)


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, float(t)))
    return 1.0 - (1.0 - t) ** 3


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lerp_angle(a: float, b: float, t: float) -> float:
    # Simple lerp is fine for our small sweep.
    return _lerp(a, b, t)


class _GaugeEntry:
    def __init__(self, *, payload: DiceOverlayPayload):
        self.payload = payload

        # Timeline (seconds)
        self._t: float = 0.0
        self._enter: float = 0.22
        self._roll: float = 0.85
        self._hold: float = 1.05
        self._exit: float = 0.22

        self.phase: str = "enter"  # enter|roll|hold|exit

        # Needle spin params
        self._spin_rate: float = 10.0 * math.tau  # rad/sec
        self._spin_phase: float = 0.0

        # Flash
        self._flash_t: float = 0.0
        self._flash_dur: float = 0.85

    def update(self, dt: float) -> None:
        dt = max(0.0, float(dt))
        self._t += dt

        if self.phase == "enter":
            if self._t >= self._enter:
                self.phase = "roll"
                self._t = 0.0

        elif self.phase == "roll":
            self._spin_phase += dt * self._spin_rate
            if self._t >= self._roll:
                self.phase = "hold"
                self._t = 0.0
                self._flash_t = 0.0

        elif self.phase == "hold":
            if self.payload.over_max:
                self._flash_t += dt
            if self._t >= self._hold:
                self.phase = "exit"
                self._t = 0.0

        elif self.phase == "exit":
            if self._t >= self._exit:
                # finished
                return

    def is_finished(self) -> bool:
        return self.phase == "exit" and self._t >= self._exit

    def slide_visibility(self) -> float:
        """0..1 visibility factor (1 == fully on screen)."""
        if self.phase == "enter":
            return _ease_out_cubic(self._t / max(0.0001, self._enter))
        if self.phase == "exit":
            return 1.0 - _ease_out_cubic(self._t / max(0.0001, self._exit))
        return 1.0

    def _target_fraction(self) -> float:
        sides = max(1, int(self.payload.die_sides))
        v = int(self.payload.total)
        # Clamp to dial range; the 'over_max' effect handles the overflow cue.
        v = max(1, min(sides, v))
        if sides <= 1:
            return 1.0
        return (v - 1) / (sides - 1)

    def needle_angle(self, start_ang: float, end_ang: float) -> float:
        if self.phase in ("enter", "roll"):
            # Spin around center during roll
            base = _lerp_angle(start_ang, end_ang, 0.5)
            return base + self._spin_phase

        # Hold/exit: settle to the target angle
        frac = self._target_fraction()
        target = _lerp_angle(start_ang, end_ang, frac)

        if self.phase == "hold":
            # Ease in quickly at the start of hold
            t = min(1.0, self._t / 0.22)
            settle = _ease_out_cubic(t)
            # Blend from the last spin angle to target
            prev = _lerp_angle(start_ang, end_ang, 0.5) + self._spin_phase
            return _lerp(prev, target, settle)

        return target

    def flash_alpha(self) -> int:
        if not self.payload.over_max:
            return 0
        t = min(1.0, self._flash_t / max(0.0001, self._flash_dur))
        pulse = 0.5 + 0.5 * math.sin((1.0 - t) * 18.0)
        return int(30 + 140 * pulse)
