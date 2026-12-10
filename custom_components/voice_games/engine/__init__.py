"""Game engine of Voice Games (no Home Assistant imports)."""

from __future__ import annotations

from .core import SOUND_MENU, STATUS_SPEAK, Block, Game, Outcome
from .nicknames import nicknames_for
from .quiz import QuizGame
from .who_am_i import WhoAmIGame
from .word_chain import WordChainGame

GAMES: dict[str, type[Game]] = {
    QuizGame.kind: QuizGame,
    WordChainGame.kind: WordChainGame,
    WhoAmIGame.kind: WhoAmIGame,
}

GAME_PITCHES = {
    QuizGame.kind: "quiz show: every player gets their own questions, points, a winner",
    WordChainGame.kind: "word chain: each word starts with the last letter of the one before",
    WhoAmIGame.kind: "who am I: guess what the host is thinking of with yes/no questions",
}


def menu() -> Outcome:
    """Offer the games when someone just wants to play something."""
    return Outcome(
        STATUS_SPEAK,
        [
            Block(
                "offer_games",
                "Greet briefly and offer the games, one short phrase each.",
                {"games": [GAME_PITCHES[k] for k in GAMES]},
                sound=SOUND_MENU,
            ),
            Block("ask_game", "Ask which game they want to play."),
        ],
        expects_reply=True,
    )


__all__ = ["GAMES", "GAME_PITCHES", "Game", "Outcome", "menu", "nicknames_for"]
