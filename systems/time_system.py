"""
Sistema de Tempo do Chronull.

O TEMPO É O PROTAGONISTA.
- Avança sempre
- Nunca pausa
- Nunca retrocede
- Nunca pode ser controlado

O tempo:
- molda o mundo
- define eras
- cria ameaças
- apaga tudo no fim
"""

from dataclasses import dataclass
from typing import List, Callable
from core.config import Config, Era


@dataclass
class TimeEvent:
    """Um evento temporal que será disparado."""
    trigger_day: int
    callback: Callable
    description: str
    triggered: bool = False


class TimeSystem:
    """
    Sistema central de tempo.
    
    O tempo é entidade, sistema e antagonista.
    Ele não para. Ele não perdoa.
    """
    
    def __init__(self, config: Config):
        self.config = config
        
        # Tempo global (persiste entre runs)
        self.total_days = 0
        self.total_years = 0
        
        # Era atual
        self.current_era = Era.AURORA
        self.era_day = 0
        
        # Eventos agendados
        self.events: List[TimeEvent] = []
        
        # Callbacks de observadores
        self.observers: List[Callable[[int], None]] = []
        
        # Configuração de eras
        self.era_durations = {
            Era.AURORA: 1000,
            Era.ASCENSAO: 800,
            Era.CONFLITO: 600,
            Era.DECLINIO: 400,
            Era.CREPUSCULO: 200,
            Era.VOID: float('inf'),  # O vazio é eterno
        }
    
    def advance(self, days: int = 1):
        """
        Avança o tempo.
        Toda ação tem custo.
        """
        for _ in range(days):
            self._tick()
    
    def _tick(self):
        """Um dia passa. O mundo muda."""
        self.total_days += 1
        self.era_day += 1
        
        # Atualiza anos
        if self.total_days % 365 == 0:
            self.total_years += 1
        
        # Verifica mudança de era
        self._check_era_transition()
        
        # Dispara eventos temporais
        self._process_events()
        
        # Notifica observadores
        for observer in self.observers:
            observer(self.total_days)
    
    def _check_era_transition(self):
        """Verifica se é hora de mudar de era."""
        era_duration = self.era_durations.get(self.current_era, float('inf'))
        
        if self.era_day >= era_duration:
            self._advance_era()
    
    def _advance_era(self):
        """O mundo envelhece. Uma nova era começa."""
        era_order = list(Era)
        current_index = era_order.index(self.current_era)
        
        if current_index < len(era_order) - 1:
            self.current_era = era_order[current_index + 1]
            self.era_day = 0
    
    def _process_events(self):
        """Processa eventos temporais agendados."""
        for event in self.events:
            if not event.triggered and self.total_days >= event.trigger_day:
                event.callback()
                event.triggered = True
        
        # Remove eventos já disparados
        self.events = [e for e in self.events if not e.triggered]
    
    def schedule_event(self, days_from_now: int, callback: Callable, description: str):
        """Agenda um evento para o futuro."""
        event = TimeEvent(
            trigger_day=self.total_days + days_from_now,
            callback=callback,
            description=description
        )
        self.events.append(event)
    
    def add_observer(self, callback: Callable[[int], None]):
        """Adiciona um observador do tempo."""
        self.observers.append(callback)
    
    def remove_observer(self, callback: Callable[[int], None]):
        """Remove um observador."""
        if callback in self.observers:
            self.observers.remove(callback)
    
    def new_run(self):
        """
        Uma nova run começa.
        O tempo global continua.
        O personagem muda. O tempo não.
        """
        # Avança alguns dias entre runs (o mundo não para)
        self.advance(30)  # Um mês passa entre personagens
    
    def get_era_progress(self) -> float:
        """Retorna o progresso da era atual (0.0 a 1.0)."""
        duration = self.era_durations.get(self.current_era, 1)
        if duration == float('inf'):
            return 1.0
        return self.era_day / duration
    
    def get_world_age_string(self) -> str:
        """Retorna uma string descrevendo a idade do mundo."""
        years = self.total_days // 365
        return f"Ano {years} da {self.current_era.value}"
    
    def get_time_pressure(self) -> float:
        """
        Calcula a pressão temporal do mundo.
        Quanto mais avançada a era, maior a pressão.
        Isso influencia spawn de bosses e dificuldade.
        """
        era_weights = {
            Era.AURORA: 0.2,
            Era.ASCENSAO: 0.4,
            Era.CONFLITO: 0.6,
            Era.DECLINIO: 0.8,
            Era.CREPUSCULO: 0.95,
            Era.VOID: 1.0,
        }
        base_pressure = era_weights.get(self.current_era, 0.5)
        era_progress = self.get_era_progress()
        
        return base_pressure + (era_progress * 0.1)


class PersonalTime:
    """
    Tempo pessoal de um personagem.
    
    Cada personagem tem seu próprio relógio.
    Ele envelhece. Ele decai. Ele morre.
    """
    
    def __init__(self, initial_age_years: int, config: Config):
        self.config = config
        self.age_days = initial_age_years * 365
        self.days_lived_this_run = 0
    
    @property
    def age_years(self) -> int:
        """Idade em anos."""
        return self.age_days // 365
    
    @property
    def is_declining(self) -> bool:
        """Depois dos 30, o tempo cobra."""
        return self.age_years >= self.config.IDADE_DECLINIO
    
    @property
    def is_old(self) -> bool:
        """Velhice traz penalidades severas."""
        return self.age_years >= self.config.IDADE_VELHICE
    
    @property
    def is_ancient(self) -> bool:
        """Poucos chegam aqui."""
        return self.age_years >= self.config.IDADE_MAXIMA
    
    def age(self, days: int = 1):
        """O tempo passa para o personagem."""
        self.age_days += days
        self.days_lived_this_run += days
    
    def get_age_modifier(self) -> dict:
        """
        Retorna modificadores baseados na idade.
        Juventude tem vantagens.
        Maturidade tem pico.
        Velhice tem sabedoria mas o corpo falha.
        """
        age = self.age_years
        
        if age < 20:
            # Jovem demais - inexperiente
            return {
                "strength": 0,
                "wisdom": -2,
                "agility": 1,
                "charisma": 0,
            }
        elif age < 30:
            # Auge - equilíbrio
            return {
                "strength": 1,
                "wisdom": 0,
                "agility": 1,
                "charisma": 1,
            }
        elif age < 40:
            # Início do declínio
            return {
                "strength": 0,
                "wisdom": 1,
                "agility": 0,
                "charisma": 1,
            }
        elif age < 50:
            # Declínio
            return {
                "strength": -1,
                "wisdom": 2,
                "agility": -1,
                "charisma": 0,
            }
        elif age < 60:
            # Velhice
            return {
                "strength": -2,
                "wisdom": 3,
                "agility": -2,
                "charisma": -1,
            }
        else:
            # Anciã
            return {
                "strength": -3,
                "wisdom": 4,
                "agility": -3,
                "charisma": -2,
            }
    
    def get_death_chance(self) -> float:
        """
        Chance de morte natural por dia.
        Aumenta drasticamente com a idade.
        """
        age = self.age_years
        
        if age < self.config.IDADE_DECLINIO:
            return 0.0
        elif age < self.config.IDADE_VELHICE:
            return 0.001 * (age - self.config.IDADE_DECLINIO)
        elif age < self.config.IDADE_MAXIMA:
            return 0.01 * (age - self.config.IDADE_VELHICE + 1)
        else:
            return 0.1  # 10% ao dia após idade máxima
