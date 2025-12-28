from __future__ import annotations

import os
import random
from dataclasses import dataclass
from typing import Optional, Tuple

import pygame


Color = Tuple[int, int, int]


@dataclass(frozen=True)
class PortraitSpec:
    size: int = 160
    margin: int = 10


def _clamp8(x: int) -> int:
    return 0 if x < 0 else 255 if x > 255 else int(x)


def _clamp_coord(x: int, max_exclusive: int) -> int:
    if x < 0:
        return 0
    if x >= max_exclusive:
        return max_exclusive - 1
    return int(x)


def _tint(color: Color, mul: float) -> Color:
    r, g, b = color
    return (_clamp8(int(r * mul)), _clamp8(int(g * mul)), _clamp8(int(b * mul)))


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge0 == edge1:
        return 0.0
    t = (x - edge0) / (edge1 - edge0)
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    return t * t * (3.0 - 2.0 * t)


_BAYER_4X4 = (
    (0, 8, 2, 10),
    (12, 4, 14, 6),
    (3, 11, 1, 9),
    (15, 7, 13, 5),
)


def _luma(r: int, g: int, b: int) -> float:
    # Perceptual-ish luma.
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0


def _list_image_files(dir_path: str) -> list[str]:
    try:
        if not os.path.isdir(dir_path):
            return []
        files: list[str] = []
        for name in os.listdir(dir_path):
            low = name.lower()
            if low.endswith((".png", ".jpg", ".jpeg")):
                files.append(os.path.join(dir_path, name))
        files.sort()
        return files
    except Exception:
        return []


def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def portrait_path(save_root: str, portrait_id: str) -> str:
    return os.path.join(save_root, "portraits", f"{portrait_id}.png")


class PortraitGenerator:
    """Deterministic portrait generator (engineering aesthetic, not manual art).

    Design goals:
    - Monochrome silhouette language (same universe)
    - Layered composition (silhouette + core + ruptures)
    - Coherence rules to avoid unreadable or "funny" outcomes
    - Light CRT + noise post-processing

    Notes:
    - Uses pygame surfaces only (no extra deps).
    - Determinism is guaranteed by the provided `seed`.
    """

    def __init__(self, base_color: Color, bg_color: Color):
        self.base_color = base_color
        self.bg_color = bg_color

    def generate(self, seed: int, spec: PortraitSpec = PortraitSpec()) -> pygame.Surface:
        rng = random.Random(int(seed) & 0xFFFFFFFF)

        size = int(spec.size)
        margin = int(spec.margin)

        out = pygame.Surface((size, size), pygame.SRCALPHA)
        out.fill((*self.bg_color, 255))

        # Prefer asset-based portraits when available (real bust photos),
        # to get the "real human" silhouette feel like the reference.
        asset_dir = os.path.join("assets", "portraits")
        assets = _list_image_files(asset_dir)
        if assets:
            try:
                base_path = assets[rng.randrange(0, len(assets))]
                base = pygame.image.load(base_path).convert()
                self._render_from_photo(out, base, rng)
                self._apply_vignette(out)
                return out
            except Exception:
                # Fall back to procedural if loading fails.
                pass

        # --- Build silhouette mask (white RGB, alpha defines shape) ---
        mask = pygame.Surface((size, size), pygame.SRCALPHA)
        mask.fill((0, 0, 0, 0))

        # Human-readable proportions (strict ranges).
        head_r = rng.randint(int(size * 0.17), int(size * 0.19))
        head_cx = size // 2 + rng.randint(-3, 3)
        head_cy = int(size * 0.30) + rng.randint(-3, 3)

        neck_w = rng.randint(int(size * 0.10), int(size * 0.13))
        neck_h = rng.randint(int(size * 0.06), int(size * 0.08))

        shoulder_w = rng.randint(int(size * 0.64), int(size * 0.72))
        shoulder_h = rng.randint(int(size * 0.12), int(size * 0.16))
        shoulder_y = int(size * 0.46) + rng.randint(-2, 2)

        torso_top_y = shoulder_y + int(shoulder_h * 0.35)
        torso_bottom_y = int(size * 0.92)
        torso_top_w = rng.randint(int(shoulder_w * 0.82), int(shoulder_w * 0.90))
        torso_bottom_w = rng.randint(int(shoulder_w * 0.55), int(shoulder_w * 0.65))

        # Silhouette type: limited, always "serious".
        kind = rng.choice(["hood", "collar", "plain"])

        # Head
        pygame.draw.ellipse(
            mask,
            (255, 255, 255, 255),
            pygame.Rect(head_cx - head_r, head_cy - head_r, head_r * 2, head_r * 2),
        )

        # Neck
        neck_rect = pygame.Rect(
            head_cx - neck_w // 2,
            head_cy + head_r - 1,
            neck_w,
            neck_h,
        )
        pygame.draw.rect(mask, (255, 255, 255, 255), neck_rect)

        # Shoulders (rounded)
        shoulders_rect = pygame.Rect(
            size // 2 - shoulder_w // 2,
            shoulder_y,
            shoulder_w,
            shoulder_h,
        )
        pygame.draw.ellipse(mask, (255, 255, 255, 255), shoulders_rect)

        # Torso (trapezoid)
        torso = [
            (head_cx - torso_top_w // 2, torso_top_y),
            (head_cx + torso_top_w // 2, torso_top_y),
            (head_cx + torso_bottom_w // 2, torso_bottom_y),
            (head_cx - torso_bottom_w // 2, torso_bottom_y),
        ]
        pygame.draw.polygon(mask, (255, 255, 255, 255), torso)

        if kind == "hood":
            # Hood outline around head/upper torso, without hollowing the face.
            hood_w = int(head_r * 2.75)
            hood_h = int(head_r * 3.10)
            hood_rect = pygame.Rect(head_cx - hood_w // 2, head_cy - int(head_r * 1.55), hood_w, hood_h)
            pygame.draw.ellipse(mask, (255, 255, 255, 255), hood_rect)
        elif kind == "collar":
            # Raised collar wedges that still keep the neck readable.
            sx = shoulders_rect.left
            sw = shoulders_rect.width
            sy = shoulders_rect.top
            left = [(sx + int(sw * 0.08), sy + 6), (head_cx - 6, sy + 6), (head_cx - 34, sy - 22)]
            right = [(head_cx + 6, sy + 6), (sx + int(sw * 0.92), sy + 6), (head_cx + 34, sy - 22)]
            pygame.draw.polygon(mask, (255, 255, 255, 255), left)
            pygame.draw.polygon(mask, (255, 255, 255, 255), right)

        # --- Ruptures (controlled) ---
        rupture = rng.choice(["none", "scan_cut", "missing_corner", "crack"])  # limited set

        if rupture == "scan_cut":
            # Remove a few horizontal strips.
            strip_count = rng.randint(2, 4)
            for _ in range(strip_count):
                y = rng.randint(int(size * 0.18), int(size * 0.86))
                h = rng.randint(2, 4)
                x0 = rng.randint(margin, margin + 10)
                x1 = rng.randint(int(size * 0.60), size - margin)
                pygame.draw.rect(mask, (0, 0, 0, 0), pygame.Rect(x0, y, x1 - x0, h))

        elif rupture == "missing_corner":
            # Bite a corner out of the silhouette.
            corner = rng.choice(["tl", "tr", "bl", "br"])
            w = rng.randint(int(size * 0.14), int(size * 0.20))
            h = rng.randint(int(size * 0.12), int(size * 0.18))
            if corner == "tl":
                rect = pygame.Rect(margin, margin, w, h)
            elif corner == "tr":
                rect = pygame.Rect(size - margin - w, margin, w, h)
            elif corner == "bl":
                rect = pygame.Rect(margin, size - margin - h, w, h)
            else:
                rect = pygame.Rect(size - margin - w, size - margin - h, w, h)
            pygame.draw.rect(mask, (0, 0, 0, 0), rect)

        elif rupture == "crack":
            # Thin cracks: do not destroy legibility.
            line_count = rng.randint(2, 4)
            for _ in range(line_count):
                x1 = rng.randint(margin, size - margin)
                y1 = rng.randint(int(size * 0.20), int(size * 0.86))
                x2 = _clamp_coord(x1 + rng.randint(-40, 40), size)
                y2 = _clamp_coord(y1 + rng.randint(-40, 40), size)
                pygame.draw.line(mask, (0, 0, 0, 0), (x1, y1), (x2, y2), width=2)

        # --- Render (dithered face-like silhouette) ---
        self._render_dithered(out, mask, rng, head_cx=head_cx, head_cy=head_cy, head_r=head_r)

        # --- Post-processing ---
        # CRT + noise are applied as an animated full-screen overlay.
        # Keep only a subtle vignette per portrait.
        self._apply_vignette(out)

        return out

    def _render_from_photo(self, out: pygame.Surface, base: pygame.Surface, rng: random.Random) -> None:
        """Turn a real bust photo into a monochrome dithered portrait.

        Pipeline:
        - scale+crop to square
        - grayscale + contrast
        - ordered dithering into (bg_color, base_color)
        - deterministic "scan" damage (cuts/scratches)
        """

        size = out.get_width()
        w, h = base.get_size()
        if w <= 0 or h <= 0:
            return

        # --- Scale to fill, then center-crop.
        scale = max(size / w, size / h)
        tw = max(1, int(w * scale))
        th = max(1, int(h * scale))
        scaled = pygame.transform.smoothscale(base, (tw, th))

        # Deterministic framing jitter (small).
        max_jx = max(0, int(size * 0.05))
        max_jy = max(0, int(size * 0.06))
        jx = rng.randint(-max_jx, max_jx)
        jy = rng.randint(-max_jy, max_jy)

        src_x = max(0, (tw - size) // 2 + jx)
        src_y = max(0, (th - size) // 2 + jy)
        src = pygame.Rect(src_x, src_y, size, size)
        if src.right > tw:
            src.left = max(0, tw - size)
        if src.bottom > th:
            src.top = max(0, th - size)

        crop = pygame.Surface((size, size))
        crop.blit(scaled, (0, 0), src)

        # --- Dither to monochrome with deterministic threshold.
        ink_rgb = _tint(self.base_color, 1.12)
        bg_rgb = self.bg_color
        ink_mapped = out.map_rgb(ink_rgb)
        bg_mapped = out.map_rgb(bg_rgb)

        # Contrast/brightness tuned to avoid "washed" faces.
        contrast = rng.uniform(1.15, 1.45)
        brightness = rng.uniform(-0.08, 0.06)
        threshold = rng.uniform(0.48, 0.58)

        # Damage controls (kept coherent, non-funny).
        rupture = rng.choice(["none", "scan_cut", "scan_cut", "scratch"])  # bias to scan_cut
        cut_rows: set[int] = set()
        if rupture == "scan_cut":
            for _ in range(rng.randint(2, 4)):
                y = rng.randint(int(size * 0.18), int(size * 0.90))
                for dy in range(rng.randint(2, 4)):
                    cut_rows.add(y + dy)

        scratch_salt = rng.randrange(0, 4096)

        out.lock()
        crop.lock()
        pxo = pygame.PixelArray(out)
        pxc = pygame.PixelArray(crop)
        try:
            for y in range(size):
                by = y & 3
                for x in range(size):
                    if y in cut_rows:
                        pxo[x, y] = bg_mapped
                        continue

                    c = crop.unmap_rgb(pxc[x, y])
                    lum = _luma(c.r, c.g, c.b)

                    # Contrast around mid-gray.
                    lum = (lum - 0.5) * contrast + 0.5 + brightness
                    lum = max(0.0, min(1.0, lum))

                    # Ordered dithering: darker pixels become ink.
                    t = (_BAYER_4X4[by][x & 3] + 0.5) / 16.0
                    # Make threshold vary slightly with dither threshold.
                    ink_on = lum < (threshold + (t - 0.5) * 0.18)

                    if ink_on:
                        pxo[x, y] = ink_mapped
                    else:
                        pxo[x, y] = bg_mapped

                    # Deterministic scratches (diagonal) on top.
                    if rupture == "scratch":
                        scratch = ((x * 5 + y * 7 + scratch_salt) & 63)
                        if scratch == 0:
                            pxo[x, y] = bg_mapped
        finally:
            del pxo
            del pxc
            out.unlock()
            crop.unlock()

    def _apply_vignette(self, surf: pygame.Surface) -> None:
        w, h = surf.get_size()
        vignette = pygame.Surface((w, h), pygame.SRCALPHA)
        vignette.fill((0, 0, 0, 0))

        # Simple edge darkening (kept subtle).
        steps = 10
        for i in range(steps):
            a = int(10 + i * 6)
            rect = pygame.Rect(i, i, w - 2 * i, h - 2 * i)
            pygame.draw.rect(vignette, (0, 0, 0, a), rect, width=2)

        surf.blit(vignette, (0, 0))

    def _render_dithered(
        self,
        out: pygame.Surface,
        mask: pygame.Surface,
        rng: random.Random,
        *,
        head_cx: int,
        head_cy: int,
        head_r: int,
    ) -> None:
        """Render silhouette with deterministic lighting + ordered dithering.

        Target style: readable human figure with face-like shading (reference-like).
        """

        w, h = out.get_size()
        bg = (*self.bg_color, 255)

        # Ink color: slightly brighter than UI text to stand out on console bg.
        ink_rgb = _tint(self.base_color, 1.10)
        ink = (*ink_rgb, 255)

        # Some seeds look better with a slightly higher contrast.
        contrast = rng.uniform(1.05, 1.20)
        bias = rng.uniform(-0.04, 0.05)

        # Lighting direction (kept near top-left, like the reference).
        lx = rng.uniform(-0.85, -0.55)
        ly = rng.uniform(-0.55, -0.20)

        # Precompute a few face features (always subtle; never cartoonish).
        eye_y = head_cy - int(head_r * 0.10)
        eye_dx = int(head_r * 0.42)
        eye_rx = int(head_r * 0.22)
        eye_ry = int(head_r * 0.12)

        nose_x = head_cx - int(head_r * 0.06)
        nose_y0 = head_cy - int(head_r * 0.05)
        nose_y1 = head_cy + int(head_r * 0.55)

        mouth_y = head_cy + int(head_r * 0.58)
        mouth_w = int(head_r * 0.55)

        # Robust silhouette membership check.
        pmask = pygame.mask.from_surface(mask)

        # Deterministic scratch salt (avoid per-pixel RNG calls).
        scratch_salt = rng.randrange(0, 2048)

        # Use PixelArray for speed.
        out.lock()
        px = pygame.PixelArray(out)

        try:
            ink_mapped = out.map_rgb(ink_rgb)
            bg_mapped = out.map_rgb(self.bg_color)

            for y in range(h):
                by = y & 3
                for x in range(w):
                    # Inside silhouette?
                    if not pmask.get_at((x, y)):
                        continue

                    # --- Head shading via ellipsoid normal approximation ---
                    dx = (x - head_cx) / max(1.0, float(head_r))
                    dy = (y - head_cy) / max(1.0, float(head_r))
                    r2 = dx * dx + dy * dy

                    # Default shading for body: slightly darker than head.
                    shade = 0.62

                    if r2 <= 1.15:
                        # On/near the head: approximate a sphere normal.
                        # z > 0 for inside the sphere.
                        z = 1.0 - min(1.0, r2)
                        # Normal points outward.
                        nx = dx
                        ny = dy
                        nz = z
                        # Lambert
                        dot = -(nx * lx + ny * ly) + nz * 0.20
                        dot = max(0.0, min(1.0, dot))
                        shade = 0.18 + (1.0 - dot) * 0.78

                        # Slight jaw darkening.
                        shade += _smoothstep(0.15, 0.75, dy) * 0.10

                        # Eye sockets (dark blobs)
                        for sign in (-1, 1):
                            ex = head_cx + sign * eye_dx
                            edx = (x - ex) / max(1.0, float(eye_rx))
                            edy = (y - eye_y) / max(1.0, float(eye_ry))
                            if edx * edx + edy * edy <= 1.0:
                                shade += 0.35

                        # Nose ridge highlight/shadow
                        if abs(x - nose_x) <= 2 and nose_y0 <= y <= nose_y1:
                            shade -= 0.10
                        if abs(x - (nose_x + 4)) <= 2 and nose_y0 <= y <= nose_y1:
                            shade += 0.12

                        # Mouth shadow
                        if abs(y - mouth_y) <= 1 and abs(x - head_cx) <= mouth_w // 2:
                            shade += 0.22

                    # --- Add controlled "document damage" texture ---
                    # Diagonal scratch banding (like the reference).
                    scratch = ((x * 3 + y * 5 + scratch_salt) & 31)
                    if scratch == 0:
                        shade += 0.22

                    # Convert shade to ink coverage (0..1): higher means more ink.
                    # Clamp, apply contrast.
                    shade = max(0.0, min(1.0, shade * contrast + bias))
                    coverage = max(0.0, min(1.0, shade))

                    # Ordered dithering threshold.
                    t = (_BAYER_4X4[y & 3][x & 3] + 0.5) / 16.0
                    if coverage >= t:
                        px[x, y] = ink_mapped
                    else:
                        px[x, y] = bg_mapped
        finally:
            del px
            out.unlock()


def ensure_portrait_png(
    *,
    seed: int,
    portrait_id: str,
    save_root: str,
    base_color: Color,
    bg_color: Color,
    size: int = 160,
) -> str:
    """Ensure a portrait PNG exists on disk and return its path."""

    portraits_dir = os.path.join(save_root, "portraits")
    _ensure_dir(portraits_dir)

    out_path = portrait_path(save_root, portrait_id)
    if os.path.exists(out_path):
        return out_path

    gen = PortraitGenerator(base_color=base_color, bg_color=bg_color)
    surf = gen.generate(seed=seed, spec=PortraitSpec(size=int(size)))

    # Save as PNG.
    try:
        pygame.image.save(surf, out_path)
    except Exception:
        # If saving fails (rare), still return the intended path.
        return out_path

    return out_path
