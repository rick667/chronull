"""
CHRONULL - Um RPG roguelike narrativo onde o tempo é o protagonista.
Desenvolvido com Python e Pygame.

"Tudo termina. Mas algumas coisas ecoam."
"""

import pygame
import sys
from core.game import Game
from core.config import Config


def main():
    """Ponto de entrada principal do Chronull."""
    # Inicializa Pygame
    pygame.init()
    pygame.mixer.init()
    
    # Carrega configurações
    config = Config()
    
    # Fullscreen (como design do jogo). A UI será escalada via resolução virtual.
    screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    pygame.display.set_caption("CHRONULL")
    
    # Inicializa e executa o jogo
    game = Game(screen, config)
    
    try:
        game.run()
    except KeyboardInterrupt:
        pass
    finally:
        pygame.quit()
        sys.exit()


if __name__ == "__main__":
    main()
