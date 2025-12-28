from __future__ import annotations

from typing import Protocol
import pygame


class Screen(Protocol):
    """Minimal screen interface expected by `core.game.Game`."""

    def handle_event(self, event: pygame.event.Event) -> None: ...

    def update(self, dt: float) -> None: ...

    def render(self, surface: pygame.Surface) -> None: ...

    def on_enter(self) -> None: ...

    def on_exit(self) -> None: ...
