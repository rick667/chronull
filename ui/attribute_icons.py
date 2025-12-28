from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Tuple

try:
    import fontawesomefree
except Exception:  # pragma: no cover
    fontawesomefree = None

import pygame


Color = Tuple[int, int, int]


@dataclass(frozen=True)
class _FontAwesome:
    ttf_path: str
    fonts_by_px: Dict[int, pygame.font.Font]
    glyph_cache: Dict[Tuple[str, int, Color], pygame.Surface]

    def font(self, px: int) -> pygame.font.Font:
        px = max(8, int(px))
        f = self.fonts_by_px.get(px)
        if f is None:
            if not pygame.font.get_init():
                pygame.font.init()
            f = pygame.font.Font(self.ttf_path, px)
            self.fonts_by_px[px] = f
        return f

    def glyph(self, codepoint: str, px: int, color: Color) -> pygame.Surface:
        key = (codepoint, px, color)
        surf = self.glyph_cache.get(key)
        if surf is None:
            surf = self.font(px).render(codepoint, True, color)
            self.glyph_cache[key] = surf
        return surf


_FA: _FontAwesome | None = None
_FA_TRIED: bool = False
_FA_WARNED: bool = False


def _warn_once(message: str) -> None:
    global _FA_WARNED
    if _FA_WARNED:
        return
    _FA_WARNED = True
    try:
        import sys

        print(message, file=sys.stderr)
    except Exception:
        pass


def _draw_fallback(surface: pygame.Surface, rect: pygame.Rect, color: Color, kind: str) -> None:
    # Minimal geometric fallbacks (keeps game running even without the TTF).
    if rect.width <= 0 or rect.height <= 0:
        return

    if kind == "torso":
        head_r = max(2, int(min(rect.width, rect.height) * 0.22))
        head_center = (rect.centerx, rect.top + head_r + 2)
        pygame.draw.circle(surface, color, head_center, head_r, 2)
        body = pygame.Rect(0, 0, int(rect.width * 0.58), int(rect.height * 0.48))
        body.centerx = rect.centerx
        body.top = head_center[1] + head_r + 4
        pygame.draw.rect(surface, color, body, 2, border_radius=max(1, body.width // 6))
        return

    if kind == "brain":
        inner = rect.inflate(-int(rect.width * 0.20), -int(rect.height * 0.20))
        pygame.draw.ellipse(surface, color, inner, 2)
        # Simple folds
        for i in (-1, 0, 1):
            x = inner.centerx + i * max(1, inner.width // 6)
            pygame.draw.line(surface, color, (x, inner.top + 4), (x, inner.bottom - 4), 1)
        return

    if kind == "talk":
        bubble = rect.inflate(-int(rect.width * 0.18), -int(rect.height * 0.30))
        bubble.top = rect.top + int(rect.height * 0.12)
        pygame.draw.rect(surface, color, bubble, 2, border_radius=max(2, bubble.height // 4))
        tail = [
            (bubble.left + int(bubble.width * 0.20), bubble.bottom),
            (bubble.left + int(bubble.width * 0.34), bubble.bottom),
            (bubble.left + int(bubble.width * 0.18), bubble.bottom + int(rect.height * 0.12)),
        ]
        pygame.draw.polygon(surface, color, tail, 2)
        return

    if kind == "star":
        # 5-point star outline
        cx, cy = rect.center
        r_outer = max(3, int(min(rect.width, rect.height) * 0.42))
        r_inner = max(2, int(r_outer * 0.45))
        pts = []
        import math

        for k in range(10):
            ang = -math.pi / 2 + k * (math.pi / 5)
            r = r_outer if (k % 2 == 0) else r_inner
            pts.append((int(cx + math.cos(ang) * r), int(cy + math.sin(ang) * r)))
        pygame.draw.polygon(surface, color, pts, 2)
        return

    # "clover" (leaf-ish)
    inner = rect.inflate(-int(rect.width * 0.28), -int(rect.height * 0.28))
    pygame.draw.ellipse(surface, color, inner, 2)
    pygame.draw.line(surface, color, (inner.centerx, inner.bottom), (inner.centerx, inner.bottom + int(rect.height * 0.12)), 2)


def _get_fa() -> _FontAwesome | None:
    global _FA
    global _FA_TRIED
    if _FA is None and not _FA_TRIED:
        _FA_TRIED = True
        import pathlib
        if fontawesomefree is None:
            _warn_once(
                "[chronull] fontawesomefree not installed; using fallback icons. "
                "Install with: python -m pip install -r requirements.txt"
            )
            return None

        try:
            pkg_dir = pathlib.Path(fontawesomefree.__file__).resolve().parent
        except Exception:
            _warn_once("[chronull] fontawesomefree import looks broken; using fallback icons.")
            return None

        # The wheel layout can vary by platform/pip source.
        candidates: list[pathlib.Path] = [
            pkg_dir / "static" / "fontawesomefree" / "webfonts" / "fa-solid-900.ttf",
        ]

        ttf: pathlib.Path | None = None
        for c in candidates:
            if c.exists():
                ttf = c
                break
        if ttf is None:
            try:
                for found in pkg_dir.rglob("fa-solid-900.ttf"):
                    if found.is_file():
                        ttf = found
                        break
            except Exception:
                ttf = None

        if ttf is None or not ttf.exists():
            import sys

            _warn_once(
                "[chronull] Font Awesome TTF (fa-solid-900.ttf) not found inside fontawesomefree; using fallback icons.\n"
                f"  searched under: {pkg_dir}\n"
                f"  python: {sys.executable}\n"
                "  tip: run with the venv interpreter where dependencies were installed (ex: C:\\v\\chronull\\Scripts\\python.exe main.py)"
            )
            return None

        _FA = _FontAwesome(str(ttf), fonts_by_px={}, glyph_cache={})
        return _FA

    return _FA


def _draw_fa(surface: pygame.Surface, rect: pygame.Rect, color: Color, codepoint: str) -> bool:
    fa = _get_fa()
    if fa is None:
        return False
    # Heuristic: choose size based on icon box height.
    px = int(rect.height * 0.82)
    glyph = fa.glyph(codepoint, px, color)
    surface.blit(glyph, (rect.centerx - glyph.get_width() // 2, rect.centery - glyph.get_height() // 2))
    return True


def _make_icon(kind: str, codepoint: str) -> Callable[[pygame.Surface, pygame.Rect, Color], None]:
    def _fn(surface: pygame.Surface, rect: pygame.Rect, color: Color) -> None:
        ok = _draw_fa(surface, rect, color, codepoint)
        if not ok:
            _draw_fallback(surface, rect, color, kind)

    return _fn


IconFn = Callable[[pygame.Surface, pygame.Rect, Color], None]


ICONS: dict[str, IconFn] = {
    # Font Awesome (Solid)
    # Reference: https://fontawesome.com/search?m=free&s=solid
    "torso": _make_icon("torso", "\uf007"),  # user
    "brain": _make_icon("brain", "\uf5dc"),  # brain
    "talk": _make_icon("talk", "\uf086"),  # comments
    "hand": _make_icon("clover", "\uf256"),  # hand-paper (closest simple "action" icon)
    "star": _make_icon("star", "\uf005"),  # star
    "clover": _make_icon("clover", "\uf06c"),  # leaf (closest free solid)
}
