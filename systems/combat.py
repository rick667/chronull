"""
Sistema de Combate do Chronull.

Combate baseado em rolagens (d20).
Cada ação custa tempo.
A morte é sempre uma possibilidade.
"""

import random
from dataclasses import dataclass
from typing import Optional, List, Tuple
from enum import Enum, auto

from core.config import Config


class CombatAction(Enum):
    """Ações possíveis em combate."""
    ATACAR = auto()
    DEFENDER = auto()
    HABILIDADE = auto()
    FUGIR = auto()
    NEGOCIAR = auto()
    ESPERAR = auto()


class CombatResult(Enum):
    """Resultado de uma ação de combate."""
    SUCESSO = auto()
    FALHA = auto()
    CRITICO = auto()
    FALHA_CRITICA = auto()


@dataclass
class CombatRoll:
    """Resultado de uma rolagem de combate."""
    base_roll: int          # Valor do d20
    modifier: int           # Modificadores totais
    total: int              # Resultado final
    difficulty: int         # Dificuldade
    result: CombatResult    # Sucesso/Falha
    is_critical: bool       # Crítico?
    description: str        # Descrição narrativa


@dataclass
class Combatant:
    """Um participante do combate."""
    name: str
    health: int
    max_health: int
    
    # Atributos de combate
    attack: int
    defense: int
    agility: int
    
    # Estado
    is_player: bool = False
    is_alive: bool = True
    status_effects: List[str] = None
    
    def __post_init__(self):
        if self.status_effects is None:
            self.status_effects = []
    
    def take_damage(self, damage: int) -> int:
        """Recebe dano. Retorna dano real causado."""
        actual_damage = max(0, damage - (self.defense // 4))
        self.health -= actual_damage
        
        if self.health <= 0:
            self.health = 0
            self.is_alive = False
        
        return actual_damage
    
    def heal(self, amount: int) -> int:
        """Cura. Retorna quantidade real curada."""
        old_health = self.health
        self.health = min(self.max_health, self.health + amount)
        return self.health - old_health


class CombatSystem:
    """
    Sistema de combate baseado em d20.
    
    Cada ação em combate custa tempo.
    A vitória não é garantida.
    A fuga é sempre uma opção (mas tem custo).
    """
    
    def __init__(self, config: Config):
        self.config = config
        self.active = False
        
        # Participantes
        self.player: Optional[Combatant] = None
        self.enemies: List[Combatant] = []
        
        # Estado do combate
        self.turn: int = 0
        self.combat_log: List[str] = []
        self.time_spent: int = 0
    
    def start_combat(self, player_character, enemy_data: dict):
        """Inicia um combate."""
        self.active = True
        self.turn = 0
        self.combat_log = []
        self.time_spent = 0
        
        # Configura jogador
        self.player = Combatant(
            name=player_character.name,
            health=player_character.health,
            max_health=player_character.max_health,
            attack=player_character.get_attribute("strength"),
            defense=player_character.get_attribute("constitution"),
            agility=player_character.get_attribute("agility"),
            is_player=True,
        )
        
        # Configura inimigo
        enemy = Combatant(
            name=enemy_data.get("name", "Inimigo"),
            health=enemy_data.get("health", 20),
            max_health=enemy_data.get("health", 20),
            attack=enemy_data.get("attack", 10),
            defense=enemy_data.get("defense", 10),
            agility=enemy_data.get("agility", 10),
        )
        self.enemies = [enemy]
        
        self._log(f"Combate iniciado: {self.player.name} vs {enemy.name}")
    
    def roll_d20(self) -> int:
        """Rola um d20."""
        return random.randint(1, self.config.DADO_BASE)
    
    def make_roll(
        self, 
        modifier: int, 
        difficulty: int, 
        action_desc: str
    ) -> CombatRoll:
        """Faz uma rolagem de combate."""
        base_roll = self.roll_d20()
        total = base_roll + modifier
        
        # Determina resultado
        is_critical = base_roll == self.config.ACERTO_CRITICO
        is_critical_fail = base_roll == self.config.FALHA_CRITICA
        
        if is_critical_fail:
            result = CombatResult.FALHA_CRITICA
        elif is_critical:
            result = CombatResult.CRITICO
        elif total >= difficulty:
            result = CombatResult.SUCESSO
        else:
            result = CombatResult.FALHA
        
        # Gera descrição
        if result == CombatResult.CRITICO:
            desc = f"{action_desc}: CRÍTICO! ({base_roll}+{modifier}={total} vs {difficulty})"
        elif result == CombatResult.FALHA_CRITICA:
            desc = f"{action_desc}: FALHA CRÍTICA! ({base_roll})"
        elif result == CombatResult.SUCESSO:
            desc = f"{action_desc}: Sucesso ({base_roll}+{modifier}={total} vs {difficulty})"
        else:
            desc = f"{action_desc}: Falha ({base_roll}+{modifier}={total} vs {difficulty})"
        
        return CombatRoll(
            base_roll=base_roll,
            modifier=modifier,
            total=total,
            difficulty=difficulty,
            result=result,
            is_critical=is_critical or is_critical_fail,
            description=desc,
        )
    
    def player_action(self, action: CombatAction) -> Tuple[bool, str]:
        """
        Executa uma ação do jogador.
        Retorna (combate_continua, mensagem).
        """
        if not self.active or not self.player.is_alive:
            return False, "Combate encerrado."
        
        self.turn += 1
        self.time_spent += 1  # Cada turno = 1 dia de desgaste
        
        result_message = ""
        
        if action == CombatAction.ATACAR:
            result_message = self._player_attack()
        elif action == CombatAction.DEFENDER:
            result_message = self._player_defend()
        elif action == CombatAction.FUGIR:
            return self._player_flee()
        elif action == CombatAction.NEGOCIAR:
            return self._player_negotiate()
        else:
            result_message = "Você espera..."
        
        # Verifica se inimigos foram derrotados
        if all(not e.is_alive for e in self.enemies):
            self._log("Vitória!")
            return False, "Você venceu o combate."
        
        # Turno dos inimigos
        enemy_result = self._enemy_turn()
        result_message += "\n" + enemy_result
        
        # Verifica se jogador morreu
        if not self.player.is_alive:
            self._log("Derrota.")
            return False, "Você foi derrotado."
        
        return True, result_message
    
    def _player_attack(self) -> str:
        """Jogador ataca."""
        target = next((e for e in self.enemies if e.is_alive), None)
        if not target:
            return "Não há alvos."
        
        # Rolagem de ataque
        roll = self.make_roll(
            modifier=self.player.attack,
            difficulty=self.config.DIFICULDADE_MEDIA + target.defense // 2,
            action_desc=f"{self.player.name} ataca {target.name}"
        )
        
        self._log(roll.description)
        
        if roll.result in [CombatResult.SUCESSO, CombatResult.CRITICO]:
            # Calcula dano
            base_damage = self.player.attack // 2 + random.randint(1, 6)
            
            if roll.result == CombatResult.CRITICO:
                base_damage *= 2
            
            actual_damage = target.take_damage(base_damage)
            msg = f"{roll.description}\nDano causado: {actual_damage}"
            
            if not target.is_alive:
                msg += f"\n{target.name} foi derrotado!"
            
            return msg
        elif roll.result == CombatResult.FALHA_CRITICA:
            # Auto-dano em falha crítica
            self_damage = random.randint(1, 4)
            self.player.take_damage(self_damage)
            return f"{roll.description}\nVocê se machuca! (-{self_damage} HP)"
        else:
            return roll.description
    
    def _player_defend(self) -> str:
        """Jogador defende."""
        self.player.status_effects.append("defendendo")
        return f"{self.player.name} assume postura defensiva."
    
    def _player_flee(self) -> Tuple[bool, str]:
        """Jogador tenta fugir."""
        roll = self.make_roll(
            modifier=self.player.agility,
            difficulty=self.config.DIFICULDADE_MEDIA,
            action_desc="Tentativa de fuga"
        )
        
        self._log(roll.description)
        
        if roll.result in [CombatResult.SUCESSO, CombatResult.CRITICO]:
            self.active = False
            return False, "Você conseguiu fugir! (Mas o tempo não espera...)"
        else:
            # Fuga falha, inimigos atacam com vantagem
            self._log("Fuga falhou!")
            enemy_result = self._enemy_turn(advantage=True)
            return True, f"Fuga falhou!\n{enemy_result}"
    
    def _player_negotiate(self) -> Tuple[bool, str]:
        """Jogador tenta negociar."""
        # Dificuldade baseada no inimigo
        roll = self.make_roll(
            modifier=self.player.agility,  # Usaria carisma se implementado
            difficulty=self.config.DIFICULDADE_DIFICIL,
            action_desc="Tentativa de negociação"
        )
        
        self._log(roll.description)
        
        if roll.result == CombatResult.CRITICO:
            self.active = False
            return False, "Negociação excepcional! O inimigo se torna neutro."
        elif roll.result == CombatResult.SUCESSO:
            self.active = False
            return False, "Você convenceu o inimigo a recuar."
        else:
            self._log("Negociação falhou.")
            enemy_result = self._enemy_turn()
            return True, f"Suas palavras não surtem efeito.\n{enemy_result}"
    
    def _enemy_turn(self, advantage: bool = False) -> str:
        """Turno dos inimigos."""
        messages = []
        
        for enemy in self.enemies:
            if not enemy.is_alive:
                continue
            
            # Inimigo sempre ataca
            difficulty = self.config.DIFICULDADE_MEDIA + self.player.defense // 2
            
            # Jogador defendendo aumenta dificuldade
            if "defendendo" in self.player.status_effects:
                difficulty += 5
            
            # Vantagem do inimigo diminui dificuldade
            if advantage:
                difficulty -= 5
            
            roll = self.make_roll(
                modifier=enemy.attack,
                difficulty=difficulty,
                action_desc=f"{enemy.name} ataca"
            )
            
            self._log(roll.description)
            
            if roll.result in [CombatResult.SUCESSO, CombatResult.CRITICO]:
                base_damage = enemy.attack // 2 + random.randint(1, 6)
                
                if roll.result == CombatResult.CRITICO:
                    base_damage *= 2
                
                actual_damage = self.player.take_damage(base_damage)
                messages.append(f"{roll.description}\nVocê recebe {actual_damage} de dano.")
            else:
                messages.append(roll.description)
        
        # Limpa status de defesa
        if "defendendo" in self.player.status_effects:
            self.player.status_effects.remove("defendendo")
        
        return "\n".join(messages)
    
    def _log(self, message: str):
        """Adiciona mensagem ao log de combate."""
        self.combat_log.append(f"[Turno {self.turn}] {message}")
    
    def get_time_cost(self) -> int:
        """Retorna o custo em tempo do combate."""
        return self.time_spent
    
    def get_combat_state(self) -> dict:
        """Retorna o estado atual do combate."""
        return {
            "active": self.active,
            "turn": self.turn,
            "player": {
                "name": self.player.name if self.player else "",
                "health": self.player.health if self.player else 0,
                "max_health": self.player.max_health if self.player else 0,
                "alive": self.player.is_alive if self.player else False,
            },
            "enemies": [
                {
                    "name": e.name,
                    "health": e.health,
                    "max_health": e.max_health,
                    "alive": e.is_alive,
                }
                for e in self.enemies
            ],
            "log": self.combat_log[-5:],  # Últimas 5 entradas
        }
