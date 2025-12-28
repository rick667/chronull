from __future__ import annotations

import json
import os
from dataclasses import asdict
from typing import Any, Dict, Optional

from core.config import Config, CharacterClass


class SaveManager:
    """Minimal persistence for menu flow (continue/new game/intro seen).

    This is intentionally small: enough to support the requested UX.
    """

    def __init__(self, config: Config):
        self.config = config
        self._save_dir = config.SAVE_PATH
        self._profile_path = os.path.join(self._save_dir, "profile.json")
        self._save_path = os.path.join(self._save_dir, "save.json")

    def _ensure_dir(self) -> None:
        os.makedirs(self._save_dir, exist_ok=True)

    def load_profile(self) -> Dict[str, Any]:
        self._ensure_dir()
        if not os.path.exists(self._profile_path):
            return {"intro_seen": False}

        try:
            with open(self._profile_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return {"intro_seen": False}
            data.setdefault("intro_seen", False)
            return data
        except (OSError, json.JSONDecodeError):
            return {"intro_seen": False}

    def save_profile(self, profile: Dict[str, Any]) -> None:
        self._ensure_dir()
        with open(self._profile_path, "w", encoding="utf-8") as f:
            json.dump(profile, f, indent=2, ensure_ascii=False)

    def is_intro_seen(self) -> bool:
        return bool(self.load_profile().get("intro_seen", False))

    def mark_intro_seen(self) -> None:
        profile = self.load_profile()
        profile["intro_seen"] = True
        self.save_profile(profile)

    def save_exists(self) -> bool:
        return os.path.exists(self._save_path)

    def delete_save(self) -> None:
        if os.path.exists(self._save_path):
            try:
                os.remove(self._save_path)
            except OSError:
                # If it fails, we still can overwrite later.
                pass

    def save_game(self, data: Dict[str, Any]) -> None:
        self._ensure_dir()
        with open(self._save_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def load_game(self) -> Optional[Dict[str, Any]]:
        if not os.path.exists(self._save_path):
            return None
        try:
            with open(self._save_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except (OSError, json.JSONDecodeError):
            return None

    def save_character_snapshot(self, character: Any) -> None:
        """Persist just enough to support 'Continuar'."""
        payload = {
            "character": {
                "name": getattr(character, "name", "Viajante"),
                "class": getattr(getattr(character, "char_class", None), "name", None)
                or getattr(getattr(character, "char_class", None), "value", None),
                "background": getattr(character, "background_key", "errante"),
                "age": getattr(character, "age", None),
            },
            "run": getattr(character, "run_number", None),
        }
        self.save_game(payload)

    @staticmethod
    def parse_character_class(value: str) -> CharacterClass:
        # Accept either enum name (GUERREIRO) or value ("Guerreiro").
        if value in CharacterClass.__members__:
            return CharacterClass[value]
        for member in CharacterClass:
            if member.value == value:
                return member
        return CharacterClass.ERRANTE
