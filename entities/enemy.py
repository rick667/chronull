"""
Definição de inimigos do Chronull.

Inimigos são gerados proceduralmente.
Bosses surgem por pressão sistêmica, não por roteiro.
"""

import random
from dataclasses import dataclass
from typing import List, Dict, Optional
from enum import Enum, auto


class EnemyType(Enum):
    """Tipos de inimigo."""
    COMUM = auto()
    ELITE = auto()
    BOSS = auto()
    TEMPORAL = auto()  # Inimigos afetados pelo tempo


@dataclass
class EnemyTemplate:
    """Template para geração de inimigos."""
    name: str
    enemy_type: EnemyType
    base_health: int
    base_attack: int
    base_defense: int
    base_agility: int

    # Optional override (some enemies are "temporal" variants)
    enemy_type_alt: Optional[EnemyType] = None
    
    # Comportamento
    aggression: float = 0.5  # 0-1
    can_flee: bool = True
    can_negotiate: bool = False
    
    # Drops
    experience_reward: int = 10
    possible_drops: List[str] = None
    
    # Frases
    encounter_text: str = ""
    death_text: str = ""


# Templates de inimigos
ENEMY_TEMPLATES = {
    # Comuns
    "bandido": EnemyTemplate(
        name="Bandido das Estradas",
        enemy_type=EnemyType.COMUM,
        base_health=15,
        base_attack=8,
        base_defense=5,
        base_agility=10,
        can_negotiate=True,
        experience_reward=15,
        encounter_text="Uma figura encapuzada bloqueia seu caminho.",
        death_text="O bandido cai. Mais um esquecido pelo tempo.",
    ),
    "local": EnemyTemplate(
        name="Local Enfurecido",
        enemy_type=EnemyType.COMUM,
        base_health=14,
        base_attack=7,
        base_defense=6,
        base_agility=8,
        can_negotiate=False,
        experience_reward=8,
        encounter_text="Um local dá um passo à frente, disposto a brigar.",
        death_text="O local cai. O lugar não esquece.",
    ),
    "lobo": EnemyTemplate(
        name="Lobo Faminto",
        enemy_type=EnemyType.COMUM,
        base_health=12,
        base_attack=10,
        base_defense=3,
        base_agility=14,
        aggression=0.8,
        can_negotiate=False,
        experience_reward=10,
        encounter_text="Olhos brilham na escuridão.",
        death_text="A fera descansa.",
    ),
    "espectro": EnemyTemplate(
        name="Espectro Errante",
        enemy_type=EnemyType.COMUM,
        base_health=10,
        base_attack=12,
        base_defense=2,
        base_agility=8,
        enemy_type_alt=EnemyType.TEMPORAL,
        experience_reward=20,
        encounter_text="Uma forma translúcida flutua à sua frente.",
        death_text="O espectro se dissipa... por agora.",
    ),
    
    # Elites
    "cavaleiro_caido": EnemyTemplate(
        name="Cavaleiro Caído",
        enemy_type=EnemyType.ELITE,
        base_health=35,
        base_attack=14,
        base_defense=12,
        base_agility=8,
        can_flee=False,
        can_negotiate=True,
        experience_reward=50,
        encounter_text="Uma armadura enferrujada se move sozinha.",
        death_text="O cavaleiro finalmente descansa.",
    ),
    "besta_temporal": EnemyTemplate(
        name="Besta Temporal",
        enemy_type=EnemyType.ELITE,
        base_health=30,
        base_attack=16,
        base_defense=8,
        base_agility=12,
        aggression=0.9,
        experience_reward=60,
        encounter_text="O ar distorce. O tempo hesita.",
        death_text="A anomalia colapsa.",
    ),
    
    # Bosses
    "guardiao_crono": EnemyTemplate(
        name="Guardião do Crono",
        enemy_type=EnemyType.BOSS,
        base_health=100,
        base_attack=20,
        base_defense=15,
        base_agility=10,
        can_flee=False,
        aggression=0.7,
        experience_reward=200,
        encounter_text="O Guardião desperta. O tempo estremece.",
        death_text="O Guardião cai. Mas outros virão.",
    ),
    "eco_do_void": EnemyTemplate(
        name="Eco do Void",
        enemy_type=EnemyType.BOSS,
        base_health=80,
        base_attack=25,
        base_defense=10,
        base_agility=15,
        can_flee=False,
        experience_reward=250,
        encounter_text="O nada ganha forma.",
        death_text="O Eco silencia. O Void permanece.",
    ),
}


class Enemy:
    """Instância de um inimigo."""
    
    def __init__(self, template: EnemyTemplate, level_modifier: float = 1.0):
        self.template = template
        self.name = template.name
        self.enemy_type = template.enemy_type_alt or template.enemy_type
        
        # Stats escalados
        self.max_health = int(template.base_health * level_modifier)
        self.health = self.max_health
        self.attack = int(template.base_attack * level_modifier)
        self.defense = int(template.base_defense * level_modifier)
        self.agility = int(template.base_agility * level_modifier)
        
        # Comportamento
        self.aggression = template.aggression
        self.can_flee = template.can_flee
        self.can_negotiate = template.can_negotiate
        
        # Recompensas
        self.experience_reward = int(template.experience_reward * level_modifier)
        
        # Estado
        self.is_alive = True
        self.status_effects: List[str] = []
    
    def take_damage(self, damage: int) -> int:
        """Recebe dano."""
        actual = max(1, damage - self.defense // 4)
        self.health -= actual
        
        if self.health <= 0:
            self.health = 0
            self.is_alive = False
        
        return actual
    
    def get_combat_data(self) -> Dict:
        """Retorna dados para o sistema de combate."""
        return {
            "name": self.name,
            "health": self.health,
            "attack": self.attack,
            "defense": self.defense,
            "agility": self.agility,
        }


class EnemyFactory:
    """Fábrica para criar inimigos."""
    
    @staticmethod
    def create_by_template(template_key: str, level_mod: float = 1.0) -> Optional[Enemy]:
        """Cria inimigo por template."""
        template = ENEMY_TEMPLATES.get(template_key)
        if template:
            return Enemy(template, level_mod)
        return None
    
    @staticmethod
    def create_random(
        danger_level: int, 
        time_pressure: float,
        allow_boss: bool = False
    ) -> Enemy:
        """Cria um inimigo aleatório baseado no contexto."""
        # Filtra templates válidos
        valid_templates = []
        
        for key, template in ENEMY_TEMPLATES.items():
            # Comuns sempre disponíveis
            if template.enemy_type == EnemyType.COMUM:
                valid_templates.append(key)
            
            # Elites em áreas perigosas
            elif template.enemy_type == EnemyType.ELITE and danger_level >= 5:
                valid_templates.append(key)
            
            # Bosses só com permissão e pressão alta
            elif template.enemy_type == EnemyType.BOSS:
                if allow_boss and time_pressure >= 0.7:
                    valid_templates.append(key)
        
        if not valid_templates:
            valid_templates = ["bandido"]  # Fallback
        
        template_key = random.choice(valid_templates)
        
        # Level modifier baseado em danger + time pressure
        level_mod = 0.8 + (danger_level / 10) + (time_pressure * 0.5)
        
        return EnemyFactory.create_by_template(template_key, level_mod)
    
    @staticmethod
    def create_boss_for_era(era_name: str) -> Enemy:
        """Cria um boss específico para a era."""
        # Bosses específicos por era
        era_bosses = {
            "aurora": "guardiao_crono",
            "void": "eco_do_void",
        }
        
        boss_key = era_bosses.get(era_name.lower(), "guardiao_crono")
        
        return EnemyFactory.create_by_template(boss_key, 1.5)
