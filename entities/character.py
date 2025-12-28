"""
Sistema de Personagem do Chronull.

Cada personagem é único.
Todos carregam a Marca do Crono.
Nenhum personagem é eterno.
Alguns deixam marcas.
"""

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any

from core.config import Config, CharacterClass
from systems.time_system import PersonalTime


@dataclass
class Attribute:
    """Um atributo do personagem."""
    name: str
    base_value: int
    modifier: int = 0  # De equipamentos, efeitos, etc.
    age_modifier: int = 0  # Da idade
    
    @property
    def value(self) -> int:
        """Valor total do atributo."""
        return max(1, self.base_value + self.modifier + self.age_modifier)


@dataclass 
class Background:
    """Antecedente do personagem."""
    name: str
    description: str
    attribute_bonuses: Dict[str, int]
    starting_knowledge: List[str]
    dialogue_tags: List[str]  # Tags que desbloqueiam opções de diálogo


# Antecedentes disponíveis
BACKGROUNDS = {
    "nobre": Background(
        name="Nobre Decaído",
        description="Uma família que já foi grande. Agora, apenas memórias.",
        attribute_bonuses={"charisma": 2, "wisdom": 1},
        starting_knowledge=["história_nobres", "etiqueta"],
        dialogue_tags=["nobre", "educado"],
    ),
    "errante": Background(
        name="Errante das Estradas",
        description="Sem lar, sem raízes. Apenas o caminho.",
        attribute_bonuses={"agility": 2, "constitution": 1},
        starting_knowledge=["sobrevivência", "caminhos_secretos"],
        dialogue_tags=["viajante", "desconfiado"],
    ),
    "estudioso": Background(
        name="Estudioso do Tempo",
        description="Anos gastos em bibliotecas empoeiradas, buscando entender o inevitável.",
        attribute_bonuses={"wisdom": 3},
        starting_knowledge=["cronologia", "runas_antigas"],
        dialogue_tags=["erudito", "curioso"],
    ),
    "soldado": Background(
        name="Soldado Aposentado",
        description="Guerras terminam. Soldados, nem sempre.",
        attribute_bonuses={"strength": 2, "constitution": 1},
        starting_knowledge=["táticas", "armas"],
        dialogue_tags=["veterano", "direto"],
    ),
    "marcado": Background(
        name="Marcado pelo Crono",
        description="A Marca veio cedo. Cedo demais.",
        attribute_bonuses={"wisdom": 1, "agility": 1, "charisma": 1},
        starting_knowledge=["marca_crono"],
        dialogue_tags=["marcado", "fatalista"],
    ),
}


class Character:
    """
    Um personagem jogável em Chronull.
    
    O personagem evolui de três formas:
    - Experiência (habilidades e atributos)
    - Equipamentos (slots limitados)
    - Idade (ganho e perda de atributos)
    
    Depois dos 30, o tempo cobra.
    """
    
    def __init__(
        self, 
        name: str,
        char_class: CharacterClass,
        background: str,
        initial_age: int,
        config: Config,
        attribute_points: Dict[str, int] = None,
    ):
        self.config = config
        self.name = name
        self.char_class = char_class
        self.background_key = background
        self.background = BACKGROUNDS.get(background, BACKGROUNDS["errante"])
        
        # Sistema de tempo pessoal
        self.personal_time = PersonalTime(initial_age, config)
        
        # Atributos base
        self._init_attributes(attribute_points)

        # Progressão
        self.level = 1
        self.experience = 0
        self.exp_to_next_level = 100
        
        # Recursos
        self.max_health = self._calculate_max_health()
        self.health = self.max_health
        
        # Equipamentos (slots limitados)
        self.equipment: List[Optional[Dict]] = [None] * config.SLOTS_EQUIPAMENTO
        
        # Conhecimento e maldições (para legado)
        self.knowledge: List[str] = self.background.starting_knowledge.copy()
        self.curses: List[str] = []
        
        # Reputação
        self.reputation = 0
        
        # Estado
        self._dead = False
        self.death_cause: Optional[str] = None

        # Retrato (gerado por seed determinístico; persistido no save)
        self.portrait_id: Optional[str] = None
        self.portrait_seed: Optional[int] = None
        self.portrait_path: Optional[str] = None
    
    def _init_attributes(self, point_allocation: Dict[str, int] = None):
        """Inicializa atributos do personagem."""
        # Atributos base
        base = self.config.ATRIBUTO_BASE
        
        self.attributes = {
            "strength": Attribute("Força", base),
            "constitution": Attribute("Constituição", base),
            "agility": Attribute("Agilidade", base),
            "wisdom": Attribute("Sabedoria", base),
            "charisma": Attribute("Carisma", base),
        }
        
        # Aplica pontos distribuídos
        if point_allocation:
            for attr_name, points in point_allocation.items():
                if attr_name in self.attributes:
                    self.attributes[attr_name].base_value += points
        
        # Aplica bônus de classe
        class_bonuses = self._get_class_bonuses()
        for attr_name, bonus in class_bonuses.items():
            if attr_name in self.attributes:
                self.attributes[attr_name].base_value += bonus
        
        # Aplica bônus de antecedente
        for attr_name, bonus in self.background.attribute_bonuses.items():
            if attr_name in self.attributes:
                self.attributes[attr_name].base_value += bonus
        
        # Aplica modificadores de idade inicial
        self._update_age_modifiers()
    
    def _get_class_bonuses(self) -> Dict[str, int]:
        """Retorna bônus de atributos baseado na classe."""
        bonuses = {
            CharacterClass.GUERREIRO: {
                "strength": 2,
                "constitution": 1,
            },
            CharacterClass.ERUDITO: {
                "wisdom": 2,
                "charisma": 1,
            },
            CharacterClass.DIPLOMATA: {
                "charisma": 2,
                "wisdom": 1,
            },
            CharacterClass.ERRANTE: {
                "agility": 2,
                "constitution": 1,
            },
        }
        return bonuses.get(self.char_class, {})
    
    def _calculate_max_health(self) -> int:
        """Calcula HP máximo."""
        con_value = self.get_attribute("constitution")
        base_hp = 20 + (con_value - 10) * 2
        return max(10, base_hp + self.level * 5)
    
    def _update_age_modifiers(self):
        """Atualiza modificadores de idade."""
        age_mods = self.personal_time.get_age_modifier()
        
        attr_mapping = {
            "strength": "strength",
            "wisdom": "wisdom",
            "agility": "agility",
            "charisma": "charisma",
        }
        
        for age_attr, char_attr in attr_mapping.items():
            if char_attr in self.attributes and age_attr in age_mods:
                self.attributes[char_attr].age_modifier = age_mods[age_attr]
    
    def get_attribute(self, name: str) -> int:
        """Retorna o valor de um atributo."""
        if name in self.attributes:
            return self.attributes[name].value
        return self.config.ATRIBUTO_BASE
    
    @property
    def age(self) -> int:
        """Idade atual em anos."""
        return self.personal_time.age_years
    
    def age_days(self, days: int = 1):
        """
        O tempo passa.
        O personagem envelhece.
        O corpo muda.
        """
        old_age = self.age
        self.personal_time.age(days)
        new_age = self.age
        
        # Verifica mudança de faixa etária
        if new_age != old_age:
            self._update_age_modifiers()
            
            # Recalcula HP máximo (pode diminuir com idade)
            old_max = self.max_health
            self.max_health = self._calculate_max_health()
            
            if self.max_health < old_max:
                # HP atual não pode exceder novo máximo
                self.health = min(self.health, self.max_health)
        
        # Verifica morte natural
        death_chance = self.personal_time.get_death_chance()
        if death_chance > 0 and random.random() < death_chance:
            self._die("velhice")
    
    def take_damage(self, damage: int) -> int:
        """Recebe dano. Retorna dano real."""
        actual = min(self.health, damage)
        self.health -= actual
        
        if self.health <= 0:
            self._die("combate")
        
        return actual
    
    def heal(self, amount: int) -> int:
        """Cura o personagem. Retorna quantidade curada."""
        old_health = self.health
        self.health = min(self.max_health, self.health + amount)
        return self.health - old_health
    
    def _die(self, cause: str):
        """O personagem morre."""
        self._dead = True
        self.death_cause = cause
    
    def is_dead(self) -> bool:
        """Verifica se o personagem está morto."""
        return self._dead or self.health <= 0
    
    def gain_experience(self, amount: int):
        """Ganha experiência."""
        self.experience += amount
        
        # Verifica level up
        while self.experience >= self.exp_to_next_level:
            self._level_up()
    
    def _level_up(self):
        """Sobe de nível."""
        self.experience -= self.exp_to_next_level
        self.level += 1
        self.exp_to_next_level = int(self.exp_to_next_level * 1.5)
        
        # Aumenta HP
        old_max = self.max_health
        self.max_health = self._calculate_max_health()
        self.health += (self.max_health - old_max)
    
    def equip_item(self, slot: int, item: Dict) -> Optional[Dict]:
        """
        Equipa um item.
        Retorna item anterior (se houver).
        """
        if slot < 0 or slot >= self.config.SLOTS_EQUIPAMENTO:
            return None
        
        old_item = self.equipment[slot]
        self.equipment[slot] = item
        
        # Remove modificadores do item antigo
        if old_item:
            self._remove_item_modifiers(old_item)
        
        # Aplica modificadores do novo item
        if item:
            self._apply_item_modifiers(item)
        
        return old_item
    
    def _apply_item_modifiers(self, item: Dict):
        """Aplica modificadores de um item."""
        modifiers = item.get("modifiers", {})
        for attr_name, mod in modifiers.items():
            if attr_name in self.attributes:
                self.attributes[attr_name].modifier += mod
    
    def _remove_item_modifiers(self, item: Dict):
        """Remove modificadores de um item."""
        modifiers = item.get("modifiers", {})
        for attr_name, mod in modifiers.items():
            if attr_name in self.attributes:
                self.attributes[attr_name].modifier -= mod
    
    def learn_knowledge(self, knowledge: str):
        """Aprende um novo conhecimento."""
        if knowledge not in self.knowledge:
            self.knowledge.append(knowledge)
    
    def acquire_curse(self, curse: str):
        """Adquire uma maldição."""
        if curse not in self.curses:
            self.curses.append(curse)
    
    def change_reputation(self, amount: int):
        """Muda a reputação."""
        self.reputation = max(
            self.config.REPUTACAO_MIN,
            min(self.config.REPUTACAO_MAX, self.reputation + amount)
        )
    
    def has_dialogue_tag(self, tag: str) -> bool:
        """Verifica se tem uma tag de diálogo."""
        return tag in self.background.dialogue_tags
    
    def get_status_summary(self) -> Dict[str, Any]:
        """Retorna resumo do status."""
        return {
            "name": self.name,
            "class": self.char_class.value,
            "level": self.level,
            "age": self.age,
            "health": f"{self.health}/{self.max_health}",
            "reputation": self.reputation,
            "attributes": {
                name: attr.value 
                for name, attr in self.attributes.items()
            },
            "is_declining": self.personal_time.is_declining,
            "is_old": self.personal_time.is_old,
        }


class CharacterFactory:
    """Fábrica para criar personagens."""
    
    @staticmethod
    def create_random(config: Config) -> Character:
        """Cria um personagem aleatório."""
        names = [
            "Kael", "Lyra", "Theron", "Mira", "Draven",
            "Sera", "Aldric", "Nyx", "Corvus", "Zara"
        ]
        
        return Character(
            name=random.choice(names),
            char_class=random.choice(list(CharacterClass)),
            background=random.choice(list(BACKGROUNDS.keys())),
            initial_age=random.randint(
                config.IDADE_INICIAL_MIN,
                config.IDADE_INICIAL_MAX
            ),
            config=config,
        )
    
    @staticmethod
    def create_custom(
        name: str,
        char_class: CharacterClass,
        background: str,
        age: int,
        attributes: Dict[str, int],
        config: Config
    ) -> Character:
        """Cria um personagem customizado."""
        return Character(
            name=name,
            char_class=char_class,
            background=background,
            initial_age=age,
            config=config,
            attribute_points=attributes,
        )
