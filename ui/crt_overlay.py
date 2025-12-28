from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Tuple

import pygame


Color = Tuple[int, int, int]


@dataclass
class CRTOverlayConfig:
    # Resolution scale for noise generation (lower = faster, chunkier)
    noise_scale: int = 4
    # Overall alpha strength (keep subtle)
    strength: int = 32
    # Scanline spacing in pixels
    scanline_step: int = 3


class CRTOverlay:
    """Animated CRT + noise overlay applied to the entire game frame."""

    def __init__(self, *, accent_color: Color, cfg: CRTOverlayConfig | None = None):
        self.accent_color = accent_color
        self.cfg = cfg or CRTOverlayConfig()
        self._t = 0.0
        self._frame = 0

        self._noise_cache_size = (-1, -1)
        self._noise_surface: pygame.Surface | None = None

    def update(self, dt: float) -> None:
        self._t += float(dt)
        self._frame += 1

    def render(self, surface: pygame.Surface) -> None:
        w, h = surface.get_size()
        if w <= 0 or h <= 0:
            return

        # --- Scanlines (animated vertical drift) ---
        drift = int(self._t * 30) % max(1, self.cfg.scanline_step)
        line_alpha = max(10, min(32, self.cfg.strength))

        line = pygame.Surface((w, 1), pygame.SRCALPHA)
        line.fill((0, 0, 0, line_alpha))
        for y in range(drift, h, self.cfg.scanline_step):
            surface.blit(line, (0, y))

        # --- Noise (animated) ---
        nw = max(1, w // max(1, self.cfg.noise_scale))
        nh = max(1, h // max(1, self.cfg.noise_scale))

        if (nw, nh) != self._noise_cache_size or self._noise_surface is None:
            self._noise_cache_size = (nw, nh)
            self._noise_surface = pygame.Surface((nw, nh), pygame.SRCALPHA)

        rng = random.Random((self._frame * 1103515245 + 12345) & 0xFFFFFFFF)

        # Fill noise surface with sparse pixels for performance.
        self._noise_surface.fill((0, 0, 0, 0))
        dots = int((nw * nh) * 0.10)

        # Use accent tint only (same universe), very low alpha.
        base_r, base_g, base_b = self.accent_color
        a1 = max(6, min(18, self.cfg.strength // 2))
        a2 = max(6, min(16, self.cfg.strength // 2))
        c1 = (base_r, base_g, base_b, a1)
        c2 = (base_r, base_g, base_b, a2)

        for i in range(dots):
            x = rng.randrange(0, nw)
            y = rng.randrange(0, nh)
            self._noise_surface.set_at((x, y), c1 if (i & 1) == 0 else c2)

        scaled = pygame.transform.scale(self._noise_surface, (w, h))
        surface.blit(scaled, (0, 0))

        # --- Subtle flicker (global) ---
        flick = int(6 + 6 * (0.5 + 0.5 * (rng.random() - 0.5)))
        flick = max(0, min(16, flick))
        if flick:
            tint = pygame.Surface((w, h), pygame.SRCALPHA)
            tint.fill((0, 0, 0, flick))
            surface.blit(tint, (0, 0))
