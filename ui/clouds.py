from __future__ import annotations

import os
from dataclasses import dataclass

import pygame


def _trim_transparent_edges(surf: pygame.Surface, *, alpha_threshold: int = 1) -> pygame.Surface:
    try:
        mask = pygame.mask.from_surface(surf, threshold=int(alpha_threshold))
        rects = mask.get_bounding_rects()
        if not rects:
            return surf
        r = rects[0].unionall(rects[1:])
        if r.width <= 0 or r.height <= 0:
            return surf
        return surf.subsurface(r).copy()
    except Exception:
        return surf


@dataclass(frozen=True)
class CloudExtractOptions:
    alpha_threshold: int = 12
    min_area: int = 220
    padding: int = 2


def extract_cloud_sprites_grid(
    sheet: pygame.Surface,
    *,
    rows: int = 5,
    cols: int = 6,
    bleed: int = 14,
    options: CloudExtractOptions | None = None,
) -> list[pygame.Surface]:
    """Extract sprites by slicing a grid, then trimming transparency.

    This prevents accidental "mega-rect" extractions when faint alpha pixels connect
    multiple clouds across the sheet.
    """
    options = options or CloudExtractOptions()
    sw, sh = int(sheet.get_width()), int(sheet.get_height())
    if sw <= 2 or sh <= 2 or rows <= 0 or cols <= 0:
        return []

    cell_w = max(1, sw // int(cols))
    cell_h = max(1, sh // int(rows))
    pad = int(bleed)

    out: list[pygame.Surface] = []
    # De-dup key: (w,h,nonzero_alpha_count)
    seen: set[tuple[int, int, int]] = set()

    for ry in range(int(rows)):
        for cx in range(int(cols)):
            r = pygame.Rect(cx * cell_w, ry * cell_h, cell_w, cell_h)
            r.inflate_ip(pad * 2, pad * 2)
            r.clamp_ip(pygame.Rect(0, 0, sw, sh))
            if r.width <= 2 or r.height <= 2:
                continue

            try:
                spr = sheet.subsurface(r).copy()
            except Exception:
                continue

            spr = _trim_transparent_edges(spr, alpha_threshold=int(options.alpha_threshold))
            if spr.get_width() * spr.get_height() < int(options.min_area):
                continue

            try:
                m = pygame.mask.from_surface(spr, threshold=int(options.alpha_threshold))
                cnt = int(m.count())
            except Exception:
                cnt = int(spr.get_width() * spr.get_height())

            k = (int(spr.get_width()), int(spr.get_height()), int(cnt))
            if k in seen:
                continue
            seen.add(k)
            out.append(spr)

    return out


def extract_cloud_sprites(
    sheet: pygame.Surface,
    *,
    options: CloudExtractOptions | None = None,
) -> list[pygame.Surface]:
    """Extract cloud sprites from a transparent PNG spritesheet.

    Uses alpha connected-components via pygame.mask, which tolerates:
    - irregular sprite sizes
    - imperfect grid alignment
    - sprites not fitting exactly into rows/cols
    """
    options = options or CloudExtractOptions()

    try:
        mask = pygame.mask.from_surface(sheet, threshold=int(options.alpha_threshold))
        rects = mask.get_bounding_rects()
    except Exception:
        rects = []

    if not rects:
        return []

    # Sort top-to-bottom, left-to-right for stable palette ordering.
    rects = sorted(rects, key=lambda r: (r.top, r.left))

    out: list[pygame.Surface] = []
    sw, sh = int(sheet.get_width()), int(sheet.get_height())

    for r in rects:
        rr = pygame.Rect(r)
        if rr.width * rr.height < int(options.min_area):
            continue

        pad = int(options.padding)
        rr.inflate_ip(pad * 2, pad * 2)
        rr.clamp_ip(pygame.Rect(0, 0, sw, sh))
        if rr.width <= 1 or rr.height <= 1:
            continue

        try:
            spr = sheet.subsurface(rr).copy()
        except Exception:
            continue

        spr = _trim_transparent_edges(spr, alpha_threshold=int(options.alpha_threshold))
        if spr.get_width() <= 1 or spr.get_height() <= 1:
            continue

        out.append(spr)

    return out


def load_cloud_palette(path: str) -> list[pygame.Surface]:
    if not path:
        return []
    try:
        if not os.path.exists(path):
            return []
        sheet = pygame.image.load(path).convert_alpha()
    except Exception:
        return []

    opts = CloudExtractOptions()
    # Prefer the known layout (5x6) with bleed to tolerate slight misplacement.
    sprites = extract_cloud_sprites_grid(sheet, rows=5, cols=6, bleed=14, options=opts)
    if len(sprites) < 8:
        # Fallback to connected-components (still uses higher threshold).
        sprites = extract_cloud_sprites(sheet, options=opts)
    return sprites
