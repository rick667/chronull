"""
Sistema de Legado do Chronull.

Ao morrer:
- O jogador vê o impacto da run
- A reputação define o que fica
- Itens, ideias ou maldições podem persistir

Sem impacto suficiente:
- Nada permanece
"""

import json
import os
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Any
from datetime import datetime

from core.config import Config


@dataclass
class LegacyRecord:
    """Registro de um legado deixado por um personagem."""
    character_name: str
    character_class: str
    age_at_death: int
    days_survived: int
    run_number: int
    era: str
    
    # Impacto
    impact_score: int
    reputation: int
    
    # O que foi deixado
    items_left: List[str]
    knowledge_gained: List[str]
    curses_passed: List[str]
    
    # Metadados
    death_cause: str
    final_location: str
    timestamp: str
    
    # Texto memorial
    epitaph: str


class LegacySystem:
    """
    Sistema de legado.
    
    Algumas coisas ecoam além do fim.
    Mas apenas se o impacto for suficiente.
    """
    
    def __init__(self, config: Config):
        self.config = config
        self.legacy_path = config.LEGACY_PATH
        self.legacies: List[LegacyRecord] = []
        
        # Carrega legados existentes
        self._load_legacies()
    
    def _load_legacies(self):
        """Carrega legados salvos."""
        if not os.path.exists(self.legacy_path):
            os.makedirs(self.legacy_path, exist_ok=True)
            return
        
        legacy_file = os.path.join(self.legacy_path, "legacies.json")
        if os.path.exists(legacy_file):
            try:
                with open(legacy_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.legacies = [
                        LegacyRecord(**record) for record in data
                    ]
            except (json.JSONDecodeError, KeyError):
                self.legacies = []
    
    def _save_legacies(self):
        """Salva legados."""
        os.makedirs(self.legacy_path, exist_ok=True)
        legacy_file = os.path.join(self.legacy_path, "legacies.json")
        
        with open(legacy_file, 'w', encoding='utf-8') as f:
            data = [asdict(legacy) for legacy in self.legacies]
            json.dump(data, f, indent=2, ensure_ascii=False)
    
    def calculate_legacy(self, character, world) -> Dict[str, Any]:
        """
        Calcula o legado de um personagem.
        
        Impacto é calculado baseado em:
        - Tempo sobrevivido
        - Reputação construída
        - Locais descobertos
        - Inimigos derrotados
        - Escolhas feitas
        """
        # Coleta dados do personagem
        days_survived = character.personal_time.days_lived_this_run
        reputation = character.reputation
        
        # Calcula impacto
        impact = 0
        
        # Tempo sobrevivido (até 30 pontos)
        impact += min(30, days_survived // 30)
        
        # Reputação (até 40 pontos)
        impact += min(40, abs(reputation) // 2)
        
        # Locais visitados (até 20 pontos)
        visited_count = sum(
            1 for loc in world.locations.values() if loc.visited
        )
        impact += min(20, visited_count * 2)
        
        # Nível do personagem (até 10 pontos)
        impact += min(10, character.level)
        
        # Gera epitáfio
        epitaph = self._generate_epitaph(character, impact)
        
        return {
            "character_name": character.name,
            "character_class": character.char_class.value,
            "age_at_death": character.age,
            "days_survived": days_survived,
            "impact": impact,
            "reputation": reputation,
            "epitaph": epitaph,
            "items_left": self._get_inheritable_items(character),
            "knowledge_gained": self._get_knowledge(character),
            "curses_passed": self._get_curses(character),
        }
    
    def _generate_epitaph(self, character, impact: int) -> str:
        """Gera um epitáfio baseado na vida do personagem."""
        if impact < self.config.LIMIAR_LEGADO:
            return "Esquecido pelo tempo."
        elif impact < 50:
            return f"{character.name} existiu."
        elif impact < 75:
            return f"{character.name} será lembrado por alguns."
        else:
            return f"{character.name} deixou uma marca no mundo."
    
    def _get_inheritable_items(self, character) -> List[str]:
        """Retorna itens que podem ser herdados."""
        inheritable = []
        for item in character.equipment:
            if item and item.get("inheritable", False):
                inheritable.append(item["name"])
        return inheritable
    
    def _get_knowledge(self, character) -> List[str]:
        """Retorna conhecimentos adquiridos."""
        return character.knowledge.copy() if hasattr(character, 'knowledge') else []
    
    def _get_curses(self, character) -> List[str]:
        """Retorna maldições que podem passar."""
        return character.curses.copy() if hasattr(character, 'curses') else []
    
    def save_legacy(self, legacy_data: Dict[str, Any]):
        """Salva um legado."""
        record = LegacyRecord(
            character_name=legacy_data["character_name"],
            character_class=legacy_data["character_class"],
            age_at_death=legacy_data["age_at_death"],
            days_survived=legacy_data["days_survived"],
            run_number=legacy_data.get("run_number", len(self.legacies) + 1),
            era=legacy_data.get("era", "Desconhecida"),
            impact_score=legacy_data["impact"],
            reputation=legacy_data["reputation"],
            items_left=legacy_data["items_left"],
            knowledge_gained=legacy_data["knowledge_gained"],
            curses_passed=legacy_data["curses_passed"],
            death_cause=legacy_data.get("death_cause", "Tempo"),
            final_location=legacy_data.get("final_location", "Desconhecido"),
            timestamp=datetime.now().isoformat(),
            epitaph=legacy_data["epitaph"],
        )
        
        self.legacies.append(record)
        self._save_legacies()
    
    def get_available_inheritances(self) -> Dict[str, Any]:
        """
        Retorna heranças disponíveis para novos personagens.
        Baseado nos legados anteriores.
        """
        inheritances = {
            "items": [],
            "knowledge": [],
            "curses": [],
            "reputation_bonus": 0,
        }
        
        # Últimos 3 legados podem contribuir
        recent_legacies = self.legacies[-3:] if self.legacies else []
        
        for legacy in recent_legacies:
            # Itens (20% de chance cada)
            for item in legacy.items_left:
                if item not in inheritances["items"]:
                    inheritances["items"].append(item)
            
            # Conhecimento (acumula)
            for knowledge in legacy.knowledge_gained:
                if knowledge not in inheritances["knowledge"]:
                    inheritances["knowledge"].append(knowledge)
            
            # Maldições (sempre passam)
            for curse in legacy.curses_passed:
                if curse not in inheritances["curses"]:
                    inheritances["curses"].append(curse)
            
            # Bônus de reputação (legados famosos)
            if legacy.impact_score >= 75:
                inheritances["reputation_bonus"] += 5
        
        return inheritances
    
    def get_world_history(self) -> List[str]:
        """Retorna a história do mundo baseada nos legados."""
        if not self.legacies:
            return ["O mundo aguarda sua primeira marca."]
        
        history = []
        for legacy in self.legacies[-5:]:  # Últimos 5 legados
            history.append(
                f"Na {legacy.era}, {legacy.character_name} ({legacy.character_class}) "
                f"viveu {legacy.days_survived} dias. {legacy.epitaph}"
            )
        
        return history
    
    def get_total_runs(self) -> int:
        """Retorna o número total de runs."""
        return len(self.legacies)
    
    def get_highest_impact(self) -> Optional[LegacyRecord]:
        """Retorna o legado de maior impacto."""
        if not self.legacies:
            return None
        return max(self.legacies, key=lambda l: l.impact_score)
