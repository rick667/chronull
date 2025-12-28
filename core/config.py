"""
Configurações globais do Chronull.
Todas as constantes e parâmetros do jogo.
"""

from dataclasses import dataclass
from enum import Enum, auto


class GameState(Enum):
    """Estados possíveis do jogo."""
    MENU = auto()
    OPTIONS = auto()
    INTRO = auto()
    CHARACTER_CREATION = auto()
    ANTECEDENTS = auto()
    EXPLORING = auto()
    COMBAT = auto()
    DIALOGUE = auto()
    EVENT = auto()
    CITY = auto()
    DEATH = auto()
    LEGACY = auto()
    CREDITS = auto()


class CharacterClass(Enum):
    """Classes de personagem - definem abordagem."""
    GUERREIRO = "Guerreiro"      # Físico - Força e resistência
    ERUDITO = "Erudito"          # Mental - Conhecimento e sabedoria
    DIPLOMATA = "Diplomata"      # Social - Carisma e influência
    ERRANTE = "Errante"          # Híbrido - Adaptabilidade


class Era(Enum):
    """Eras do mundo - o tempo molda tudo."""
    AURORA = "Era da Aurora"
    ASCENSAO = "Era da Ascensão"
    CONFLITO = "Era do Conflito"
    DECLINIO = "Era do Declínio"
    CREPUSCULO = "Era do Crepúsculo"
    VOID = "Era do Vazio"


@dataclass
class Config:
    """Configurações do jogo."""
    
    # === TELA ===
    SCREEN_WIDTH: int = 1280
    SCREEN_HEIGHT: int = 720
    FPS: int = 60
    
    # === CORES (tema escuro, minimalista) ===
    COLOR_BACKGROUND: tuple = (15, 15, 20)
    # Texto principal em "âmbar" (terminal/CRT)
    COLOR_TEXT: tuple = (180, 140, 100)
    COLOR_TEXT_DIM: tuple = (120, 120, 120)
    COLOR_ACCENT: tuple = (180, 140, 100)      # Dourado envelhecido
    COLOR_DANGER: tuple = (180, 80, 80)        # Vermelho desbotado
    COLOR_SUCCESS: tuple = (80, 140, 80)       # Verde musgo
    COLOR_TIME: tuple = (100, 80, 140)         # Roxo temporal
    COLOR_CONSOLE_BG: tuple = (10, 10, 15)

    # === FONTE (estilo terminal/CRT) ===
    # Pygame usa fontes instaladas no sistema. Mantemos uma lista de fallback.
    FONT_MONO_PREFERRED: tuple = ("Cascadia Mono", "Consolas", "Courier New")
    
    # === TEMPO (o protagonista) ===
    TEMPO_POR_TURNO: int = 1          # Dias por turno base
    IDADE_INICIAL_MIN: int = 16       # Idade mínima inicial
    IDADE_INICIAL_MAX: int = 25       # Idade máxima inicial
    IDADE_DECLINIO: int = 30          # Quando o tempo começa a cobrar
    IDADE_VELHICE: int = 50           # Penalidades severas
    IDADE_MAXIMA: int = 80            # Raramente alcançada
    
    # === ATRIBUTOS ===
    ATRIBUTO_MIN: int = 1
    ATRIBUTO_MAX: int = 20
    ATRIBUTO_BASE: int = 10
    PONTOS_INICIAIS: int = 6
    
    # === COMBATE (d20) ===
    DADO_BASE: int = 20
    DIFICULDADE_FACIL: int = 5
    DIFICULDADE_MEDIA: int = 10
    DIFICULDADE_DIFICIL: int = 15
    DIFICULDADE_EXTREMA: int = 20
    ACERTO_CRITICO: int = 20
    FALHA_CRITICA: int = 1
    
    # === EQUIPAMENTOS ===
    SLOTS_EQUIPAMENTO: int = 3        # Slots limitados
    
    # === MAPA ===
    MAPA_LARGURA: int = 20
    MAPA_ALTURA: int = 15
    CONEXOES_MIN: int = 2
    CONEXOES_MAX: int = 4
    
    # === REPUTAÇÃO ===
    REPUTACAO_MIN: int = -100
    REPUTACAO_MAX: int = 100
    LIMIAR_LEGADO: int = 25           # Mínimo para deixar legado
    
    # === PERSISTÊNCIA ===
    SAVE_PATH: str = "saves/"
    LEGACY_PATH: str = "legacy/"


# Constantes de texto do console (narrativa)
CONSOLE_TEXTS = {
    "welcome": [
        "O tempo não para.",
        "O tempo não volta.",
        "O tempo não perdoa.",
        "",
        "Bem-vindo ao CHRONULL.",
    ],
    "death": [
        "Seu tempo acabou.",
        "Como todos antes de você.",
        "Como todos depois de você.",
    ],
    "legacy_none": [
        "Nada permanece.",
        "Você foi esquecido.",
    ],
    "legacy_exists": [
        "Algo ecoa.",
        "Alguém lembra.",
    ],
}
