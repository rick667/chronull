from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Tuple

import pygame


Color = Tuple[int, int, int]


@dataclass
class ClockCursorStyle:
    length: int = 22
    base_width: int = 6
    hub_radius: int = 5
    outline_width: int = 2


class ClockCursor:
    """A minimal clock-hand mouse cursor.

    The mouse position is the *tip* (click point). The hand extends downward.
    Rendered with an outline so it stays readable over the UI.
    """

    def __init__(self, *, color: Color, outline: Color, style: ClockCursorStyle | None = None):
        self.color = color
        self.outline = outline
        self.style = style or ClockCursorStyle()

        self._t = 0.0
        self._idle_time = 0.0
        self._last_pos: Tuple[int, int] | None = None

        # Default orientation: diagonal down-right (more readable than horizontal)
        self._default_angle = -math.pi / 4

        # Idle animation (ticking rotation)
        self._idle_angle = self._default_angle
        self._tick_accum = 0.0
        self.idle_delay = 4          # seconds before idle animation starts
        self.tick_interval = 0.7       # seconds between ticks
        self.tick_step_deg = 6.0        # degrees per tick (clock-like)

    def update(self, dt: float, pos: Tuple[int, int]) -> None:
        self._t += float(dt)
        x, y = int(pos[0]), int(pos[1])
        if self._last_pos is None:
            self._last_pos = (x, y)
            self._idle_time = 0.0
            return

        lx, ly = self._last_pos
        moved = abs(x - lx) + abs(y - ly)
        if moved >= 2:
            self._idle_time = 0.0
            self._last_pos = (x, y)

            # Reset idle animation state
            self._tick_accum = 0.0
            self._idle_angle = self._default_angle
        else:
            self._idle_time += float(dt)

            # Advance ticking only after idle delay.
            if self._idle_time >= self.idle_delay:
                self._tick_accum += float(dt)
                if self._tick_accum >= self.tick_interval:
                    steps = int(self._tick_accum // self.tick_interval)
                    self._tick_accum -= steps * self.tick_interval
                    self._idle_angle += math.radians(self.tick_step_deg) * steps
                    # keep bounded
                    self._idle_angle %= (2 * math.pi)

    def render(self, surface: pygame.Surface, pos: Tuple[int, int]) -> None:
        x, y = int(pos[0]), int(pos[1])
        s = self.style

        # Tip at (x, y), base below.
        half = max(2, s.base_width // 2)

        # Idle animation: after a longer pause, show a clock ring and rotate the cursor hand in ticks.
        idle = self._idle_time >= self.idle_delay
        if idle:
            # Ring must wrap the whole pointer (tip-to-base) for clarity.
            # Centered at the click point (tip), radius >= pointer length.
            ring_r = max(18, int(s.length * 1.10) + 8)
            ring_rect = pygame.Rect(x - ring_r, y - ring_r, ring_r * 2, ring_r * 2)

            # Ring (outline + inner)
            pygame.draw.circle(surface, self.outline, (x, y), ring_r, 2)
            pygame.draw.circle(surface, self.color, (x, y), max(1, ring_r - 1), 1)

            # Subtle arc accent (static) to imply dial
            pygame.draw.arc(surface, self.outline, ring_rect, 4.45, 5.35, 2)
            pygame.draw.arc(surface, self.color, ring_rect, 4.45, 5.35, 1)

        tip = (x, y)

        # Base points before rotation (pointing down)
        base_y = y + s.length
        bl0 = (x - half, base_y)
        br0 = (x + half, base_y)

        # When idle, rotate the cursor hand itself in ticking steps.
        ang = self._idle_angle if idle else self._default_angle
        ca = math.cos(ang)
        sa = math.sin(ang)

        def rot(p: Tuple[int, int]) -> Tuple[int, int]:
            px, py = p
            dx = px - x
            dy = py - y
            rx = int(x + dx * ca - dy * sa)
            ry = int(y + dx * sa + dy * ca)
            return (rx, ry)

        bl = rot(bl0)
        br = rot(br0)

        # Main pointer (keeps click point stable at tip)
        pygame.draw.polygon(surface, self.outline, (tip, bl, br))
        hub = rot((x, base_y))
        pygame.draw.circle(surface, self.outline, hub, s.hub_radius)

        inner_half = max(1, half - s.outline_width)
        inner_bl = rot((x - inner_half, base_y))
        inner_br = rot((x + inner_half, base_y))
        pygame.draw.polygon(surface, self.color, (tip, inner_bl, inner_br))
        pygame.draw.circle(surface, self.color, hub, max(2, s.hub_radius - s.outline_width))

        # Small counterweight notch (rotated)
        notch_a = rot((x, base_y + 2))
        notch_b = rot((x, base_y + 8))
        pygame.draw.line(surface, self.outline, notch_a, notch_b, 2)
        pygame.draw.line(surface, self.color, notch_a, notch_b, 1)
