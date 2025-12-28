"""
Sistema de Mundo do Chronull.

O mundo é um grafo de localizações.
Parcialmente fixo, majoritariamente procedural.
O tempo molda o mundo.
"""

import random
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Set
from enum import Enum, auto

from core.config import Config, Era


class LocationType(Enum):
    """Tipos de localização no mapa."""
    CIDADE = auto()
    RUINAS = auto()
    FLORESTA = auto()
    MONTANHA = auto()
    PLANICIE = auto()
    PANTANO = auto()
    DESERTO = auto()
    TEMPLO = auto()
    FORTALEZA = auto()
    MISTERIO = auto()


class EncounterType(Enum):
    """Tipos de encontro possíveis."""
    COMBATE = auto()
    DIALOGO = auto()
    EVENTO = auto()
    COMERCIO = auto()
    DESCANSO = auto()
    BOSS = auto()
    VAZIO = auto()


@dataclass
class Location:
    """Uma localização no mundo."""
    id: str
    name: str
    location_type: LocationType
    description: str
    connections: List[str] = field(default_factory=list)
    
    # Estado
    visited: bool = False
    times_visited: int = 0
    discovered: bool = False
    
    # Encontros disponíveis
    possible_encounters: List[EncounterType] = field(default_factory=list)
    
    # Modificadores
    danger_level: int = 1  # 1-10
    time_cost: int = 1     # Dias para chegar
    
    # Efeitos da era
    era_effects: Dict[Era, str] = field(default_factory=dict)


@dataclass
class WorldState:
    """Estado global do mundo."""
    locations_destroyed: Set[str] = field(default_factory=set)
    factions_reputation: Dict[str, int] = field(default_factory=dict)
    global_events: List[str] = field(default_factory=list)
    boss_spawned: Set[str] = field(default_factory=set)


class World:
    """
    O mundo de Chronull.
    
    Um grafo de localizações que evolui com o tempo.
    Encontros nunca se repetem da mesma forma.
    """
    
    def __init__(self, config: Config):
        self.config = config
        self.locations: Dict[str, Location] = {}
        self.state = WorldState()
        self.current_location_id: Optional[str] = None
        
        # Localizações fixas (âncoras do mundo)
        self._create_fixed_locations()
        
        # Localizações procedurais
        self._generate_procedural_locations()
        
        # Conecta o grafo
        self._connect_locations()
    
    def _create_fixed_locations(self):
        """Cria localizações que sempre existem."""
        # Cidade inicial
        self.locations["cidade_inicio"] = Location(
            id="cidade_inicio",
            name="Primeiro Refúgio",
            location_type=LocationType.CIDADE,
            description="Uma cidade antiga, construída antes do primeiro calendário.",
            possible_encounters=[
                EncounterType.DIALOGO,
                EncounterType.COMERCIO,
                EncounterType.DESCANSO,
            ],
            danger_level=1,
            time_cost=0,
            discovered=True,
            era_effects={
                Era.AURORA: "A cidade floresce sob o sol nascente.",
                Era.DECLINIO: "Muros rachados, ruas vazias.",
                Era.VOID: "Apenas ruínas permanecem.",
            }
        )
        
        # Templo do Crono
        self.locations["templo_crono"] = Location(
            id="templo_crono",
            name="Templo do Crono",
            location_type=LocationType.TEMPLO,
            description="Onde o tempo foi primeiro medido. Onde talvez possa ser compreendido.",
            possible_encounters=[
                EncounterType.EVENTO,
                EncounterType.DIALOGO,
                EncounterType.BOSS,
            ],
            danger_level=8,
            time_cost=5,
            era_effects={
                Era.AURORA: "Os sinos ainda tocam.",
                Era.CREPUSCULO: "O silêncio é absoluto.",
                Era.VOID: "O tempo aqui... hesita.",
            }
        )
        
        # Fim do Mundo
        self.locations["fim_do_mundo"] = Location(
            id="fim_do_mundo",
            name="O Fim do Mundo",
            location_type=LocationType.MISTERIO,
            description="Onde tudo termina. Onde tudo começa.",
            possible_encounters=[
                EncounterType.BOSS,
                EncounterType.EVENTO,
            ],
            danger_level=10,
            time_cost=10,
            discovered=False,
            era_effects={
                Era.AURORA: "Não deveria existir ainda.",
                Era.VOID: "Finalmente visível.",
            }
        )
    
    def _generate_procedural_locations(self):
        """Gera localizações procedurais."""
        location_templates = [
            (LocationType.FLORESTA, ["Bosque", "Floresta", "Mata"], 
             [EncounterType.COMBATE, EncounterType.EVENTO]),
            (LocationType.RUINAS, ["Ruínas", "Escombros", "Vestígios"],
             [EncounterType.COMBATE, EncounterType.EVENTO, EncounterType.COMERCIO]),
            (LocationType.MONTANHA, ["Monte", "Pico", "Serra"],
             [EncounterType.COMBATE, EncounterType.DESCANSO]),
            (LocationType.PLANICIE, ["Planície", "Campo", "Pradaria"],
             [EncounterType.DIALOGO, EncounterType.COMBATE]),
            (LocationType.PANTANO, ["Pântano", "Brejo", "Charco"],
             [EncounterType.COMBATE, EncounterType.EVENTO]),
        ]
        
        adjectives = [
            "Esquecido", "Antigo", "Sombrio", "Silencioso",
            "Abandonado", "Perdido", "Eterno", "Temporal"
        ]
        
        # Gera 10-15 localizações procedurais
        num_locations = random.randint(10, 15)
        
        for i in range(num_locations):
            loc_type, base_names, encounters = random.choice(location_templates)
            base_name = random.choice(base_names)
            adj = random.choice(adjectives)
            
            loc_id = f"proc_{i}"
            self.locations[loc_id] = Location(
                id=loc_id,
                name=f"{base_name} {adj}",
                location_type=loc_type,
                description=f"Um lugar marcado pelo tempo.",
                possible_encounters=encounters.copy(),
                danger_level=random.randint(2, 7),
                time_cost=random.randint(1, 4),
            )
    
    def _connect_locations(self):
        """Conecta as localizações em um grafo navegável."""
        location_ids = list(self.locations.keys())
        
        for loc_id in location_ids:
            location = self.locations[loc_id]
            
            # Cada local tem 2-4 conexões
            num_connections = random.randint(
                self.config.CONEXOES_MIN,
                self.config.CONEXOES_MAX
            )
            
            # Escolhe conexões aleatórias
            possible_connections = [
                lid for lid in location_ids 
                if lid != loc_id and lid not in location.connections
            ]
            
            connections_to_add = min(num_connections, len(possible_connections))
            new_connections = random.sample(possible_connections, connections_to_add)
            
            for conn_id in new_connections:
                # Conexão bidirecional
                location.connections.append(conn_id)
                self.locations[conn_id].connections.append(loc_id)
        
        # Garante que cidade inicial está conectada
        if not self.locations["cidade_inicio"].connections:
            other = random.choice([
                lid for lid in location_ids if lid != "cidade_inicio"
            ])
            self.locations["cidade_inicio"].connections.append(other)
            self.locations[other].connections.append("cidade_inicio")
    
    def prepare_for_run(self, run_number: int):
        """Prepara o mundo para uma nova run."""
        # Reseta visitação
        for location in self.locations.values():
            location.visited = False
        
        # Regenera algumas localizações procedurais
        if run_number > 1:
            self._regenerate_some_locations()
        
        # Define localização inicial
        self.current_location_id = "cidade_inicio"
        self.locations["cidade_inicio"].visited = True
        self.locations["cidade_inicio"].times_visited += 1
    
    def _regenerate_some_locations(self):
        """Regenera algumas localizações para variedade."""
        procedural_ids = [lid for lid in self.locations if lid.startswith("proc_")]
        
        # Regenera 30% das localizações procedurais
        to_regenerate = random.sample(
            procedural_ids, 
            len(procedural_ids) // 3
        )
        
        for loc_id in to_regenerate:
            old_connections = self.locations[loc_id].connections.copy()
            
            # Remove das conexões dos outros
            for conn_id in old_connections:
                if loc_id in self.locations[conn_id].connections:
                    self.locations[conn_id].connections.remove(loc_id)
            
            # Regenera
            del self.locations[loc_id]
        
        # Gera novas
        self._generate_procedural_locations()
        self._connect_locations()
    
    def advance_time(self, days: int):
        """O mundo reage à passagem do tempo."""
        # Eventos aleatórios do mundo
        if random.random() < 0.01 * days:
            self._world_event()
    
    def _world_event(self):
        """Um evento global acontece."""
        events = [
            "Uma estrela cai no horizonte.",
            "O vento traz sussurros do passado.",
            "Algo muda, imperceptivelmente.",
        ]
        self.state.global_events.append(random.choice(events))
    
    def get_current_location(self) -> Optional[Location]:
        """Retorna a localização atual."""
        if self.current_location_id:
            return self.locations.get(self.current_location_id)
        return None
    
    def get_available_destinations(self) -> List[Location]:
        """Retorna localizações acessíveis da posição atual."""
        current = self.get_current_location()
        if not current:
            return []
        
        return [
            self.locations[conn_id]
            for conn_id in current.connections
            if conn_id in self.locations
        ]
    
    def travel_to(self, destination_id: str) -> int:
        """
        Viaja para uma localização.
        Retorna o custo em dias.
        """
        if destination_id not in self.locations:
            return 0
        
        destination = self.locations[destination_id]
        
        # Verifica se é acessível
        current = self.get_current_location()
        if current and destination_id not in current.connections:
            return 0
        
        # Atualiza estado
        self.current_location_id = destination_id
        destination.visited = True
        destination.times_visited += 1
        destination.discovered = True
        
        # Descobre localizações conectadas
        for conn_id in destination.connections:
            self.locations[conn_id].discovered = True
        
        return destination.time_cost
    
    def generate_encounter(self) -> Optional[EncounterType]:
        """Gera um encontro na localização atual."""
        current = self.get_current_location()
        if not current or not current.possible_encounters:
            return EncounterType.VAZIO
        
        # Pondera por perigo e visitação
        weights = []
        for encounter in current.possible_encounters:
            weight = 1.0
            
            # Combate mais provável em lugares perigosos
            if encounter == EncounterType.COMBATE:
                weight *= current.danger_level / 5
            
            # Boss só em lugares de alto perigo, visitados múltiplas vezes
            if encounter == EncounterType.BOSS:
                if current.times_visited < 3 or current.danger_level < 7:
                    weight = 0
            
            weights.append(weight)
        
        # Normaliza pesos
        total = sum(weights)
        if total == 0:
            return EncounterType.VAZIO
        
        weights = [w / total for w in weights]
        
        # Escolhe encontro
        return random.choices(current.possible_encounters, weights=weights)[0]
