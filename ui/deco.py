from __future__ import annotations

import pygame


def _scale_rgb(color: tuple[int, int, int] | tuple[int, int, int, int], factor: float) -> tuple[int, int, int]:
    r = int(max(0, min(255, (color[0] if len(color) > 0 else 0) * factor)))
    g = int(max(0, min(255, (color[1] if len(color) > 1 else 0) * factor)))
    b = int(max(0, min(255, (color[2] if len(color) > 2 else 0) * factor)))
    return (r, g, b)


def draw_art_deco_frame(
    surface: pygame.Surface,
    rect: pygame.Rect,
    color: tuple[int, int, int] | tuple[int, int, int, int],
    thickness: int = 2,
) -> None:
    """Draw a simple Art Deco-inspired frame using only the given theme color.

    Intentionally minimal: double-line border + corner accents + mid-edge ticks.
    """
    if rect.width <= 2 or rect.height <= 2:
        return

    t = max(1, int(thickness))
    pygame.draw.rect(surface, color, rect, t)

    inset = t + 2
    inner = rect.inflate(-2 * inset, -2 * inset)
    if inner.width > 2 and inner.height > 2:
        pygame.draw.rect(surface, color, inner, 1)

    # Accents
    step = max(8, min(rect.width, rect.height) // 10)
    step2 = max(6, step // 2)

    x0, y0 = rect.left, rect.top
    x1, y1 = rect.right - 1, rect.bottom - 1

    accent = _scale_rgb(color, 1.0)

    # Corner "steps"
    pygame.draw.line(surface, accent, (x0 + step2, y0 + t), (x0 + step, y0 + t), 1)
    pygame.draw.line(surface, accent, (x0 + t, y0 + step2), (x0 + t, y0 + step), 1)

    pygame.draw.line(surface, accent, (x1 - step, y0 + t), (x1 - step2, y0 + t), 1)
    pygame.draw.line(surface, accent, (x1 - t, y0 + step2), (x1 - t, y0 + step), 1)

    pygame.draw.line(surface, accent, (x0 + step2, y1 - t), (x0 + step, y1 - t), 1)
    pygame.draw.line(surface, accent, (x0 + t, y1 - step), (x0 + t, y1 - step2), 1)

    pygame.draw.line(surface, accent, (x1 - step, y1 - t), (x1 - step2, y1 - t), 1)
    pygame.draw.line(surface, accent, (x1 - t, y1 - step), (x1 - t, y1 - step2), 1)

    # Mid-edge ticks
    tick = max(8, step2)
    cx = rect.centerx
    cy = rect.centery
    pygame.draw.line(surface, accent, (cx - tick, y0 + t), (cx + tick, y0 + t), 1)
    pygame.draw.line(surface, accent, (cx - tick, y1 - t), (cx + tick, y1 - t), 1)
    pygame.draw.line(surface, accent, (x0 + t, cy - tick), (x0 + t, cy + tick), 1)
    pygame.draw.line(surface, accent, (x1 - t, cy - tick), (x1 - t, cy + tick), 1)
