"""Word chain: every word starts with the last letter of the previous one.

One player plays against the host, taking turns. With several players the
host referees: players take turns, a mistake knocks a player out, the last
one standing wins. Whether a word is a real word (and fits the category) is
judged by the host; the engine checks the letter rule and repetitions.
"""

from __future__ import annotations

import random
from typing import Any

from .core import (
    SOUND_ACCEPT,
    SOUND_FINALE,
    SOUND_WRONG,
    Block,
    Game,
    Outcome,
    Player,
    clean_word,
    error,
    goodbye_block,
    highscore_block,
    letter_key,
)

REASONS = {
    "wrong_letter": "it does not start with the required letter",
    "already_used": "it was already used in this chain",
    "not_valid": "it is not a valid word",
    "not_in_category": "it does not fit the category",
    "no_word": "no word was given",
}


class WordChainGame(Game):
    """Word chain."""

    kind = "word_chain"
    title = "word chain"

    def __init__(
        self,
        rng: random.Random,
        nicknames: list[str],
        *,
        category: str | None = None,
        best: dict[str, Any] | None = None,
    ) -> None:
        """Init."""
        super().__init__(rng, nicknames)
        self.category = category.strip() if category and category.strip() else None
        self.best = best
        self.chain: list[dict[str, Any]] = []
        self.used: set[str] = set()

    @property
    def single(self) -> bool:
        """One player against the host."""
        return len(self.players) == 1

    @property
    def letter(self) -> str:
        """Letter the next word has to start with."""
        return letter_key(self.chain[-1]["word"])[-1].upper() if self.chain else ""

    def expected_tool(self) -> str:
        """Tool the game is waiting for."""
        return {
            "await_players": "set_players",
            "await_opening": "word_chain_turn",
            "await_player": "word_chain_turn",
            "await_assistant": "word_chain_turn",
        }.get(self.state, "")

    def _category_hint(self) -> str:
        return f" It must fit the category: {self.category}." if self.category else ""

    def _check(self, word: str) -> str | None:
        """Return a reason key when the word breaks the letter or repeat rule."""
        key = letter_key(word)
        if not key:
            return "no_word"
        if self.chain and key[0] != self.letter.lower():
            return "wrong_letter"
        if key in self.used:
            return "already_used"
        return None

    def _commit(self, word: str, by: Player | None) -> None:
        self.chain.append({"word": word, "by": by.nickname if by else "host"})
        self.used.add(letter_key(word))
        if by:
            by.score += 1

    def _next_turn_block(self, player: Player) -> Block:
        return Block(
            "next_turn",
            "Tell the player it is their turn and which letter their word has to "
            "start with.",
            {"nickname": player.nickname, "letter": self.letter},
        )

    def _request_host_word(self, blocks: list[Block], problem: str = "") -> Outcome:
        self.state = "await_assistant" if self.chain else "await_opening"
        if self.chain:
            what = (
                f"Your word must start with the letter {self.letter} and must not be "
                "used yet."
            )
        else:
            what = "Pick the opening word of the chain."
        return self._defer(
            blocks,
            "word_chain_turn",
            f"{problem}Call word_chain_turn with only assistant_word. {what}"
            f"{self._category_hint()} Prefer a word that is not too easy to "
            "continue, but fair.",
            private={"used_words": [c["word"] for c in self.chain]},
        )

    # -- moves -------------------------------------------------------------

    def _after_players(self, blocks: list[Block]) -> Outcome:
        if self.single:
            convey = (
                "Explain the rules briefly: you and the player take turns; each new "
                "word must start with the last letter of the previous word; no word "
                "may be used twice; a mistake ends the game, and the score is how "
                "many words the player found."
            )
        else:
            convey = (
                "Explain the rules briefly: the players take turns in their order; "
                "each new word must start with the last letter of the previous "
                "word; no word may be used twice; whoever makes a mistake is out; "
                "the last one standing wins. You start with the first word."
            )
        facts: dict[str, Any] = {}
        if self.category:
            facts["category"] = self.category
            convey += " All words must fit the category."
        return self._request_host_word([*blocks, Block("rules", convey, facts)])

    def word_chain_turn(
        self,
        player_word: str | None = None,
        valid_word: bool | None = None,
        assistant_word: str | None = None,
        reason: str | None = None,
    ) -> Outcome:
        """A move: the player's word and/or the host's word."""
        if self.state in ("await_opening", "await_assistant"):
            if not assistant_word:
                return error(
                    "It is your turn as host: pass assistant_word.", "word_chain_turn"
                )
            return self._host_word(clean_word(assistant_word))
        if self.state != "await_player":
            return self.wrong_state("word_chain_turn")
        if player_word is None or valid_word is None:
            return error(
                "Pass player_word (what the player said) and valid_word (your "
                "judgement whether it is a real word that fits the category).",
                "word_chain_turn",
            )
        return self._player_word(
            clean_word(player_word), bool(valid_word), reason, assistant_word
        )

    def _host_word(self, word: str) -> Outcome:
        problem = self._check(word)
        if problem:
            return self._request_host_word(
                [], f"Your word '{word}' is not allowed: {REASONS[problem]}. "
            )
        opening = not self.chain
        self._commit(word, None)
        player = self.current
        self.state = "await_player"
        if opening:
            block = Block(
                "host_opening_word",
                "Say your opening word clearly.",
                {"word": word},
            )
        else:
            block = Block("host_word", "Say your word clearly.", {"word": word})
        return self._speak(
            [block, self._next_turn_block(player)],
            expects_reply=True,
            private={"used_words": [c["word"] for c in self.chain]},
        )

    def _player_word(
        self, word: str, valid: bool, reason: str | None, host_word: str | None
    ) -> Outcome:
        player = self.current
        problem = self._check(word)
        if problem is None and not valid:
            problem = (
                "not_in_category"
                if reason == "not_in_category" and self.category
                else "not_valid"
            )
        if problem:
            return self._player_failed(player, word, problem)
        self._commit(word, player)
        accept = Block(
            "accept_word",
            "Accept the player's word with a very short praise.",
            {"nickname": player.nickname, "word": word},
            sound=SOUND_ACCEPT,
        )
        if not self.single:
            self._advance()
            return self._speak(
                [accept, self._next_turn_block(self.current)],
                expects_reply=True,
                private={"used_words": [c["word"] for c in self.chain]},
            )
        if host_word:
            cleaned = clean_word(host_word)
            if self._check(cleaned) is None:
                self.pending.append(accept)
                return self._host_word(cleaned)
            return self._request_host_word(
                [accept],
                f"Your word '{cleaned}' is not allowed: {REASONS[self._check(cleaned)]}. ",
            )
        return self._request_host_word([accept])

    def _player_failed(self, player: Player, word: str, problem: str) -> Outcome:
        fail = Block(
            "word_rejected",
            "Tell the player their word does not count and why. Keep it kind.",
            {
                "nickname": player.nickname,
                "word": word,
                "reason": REASONS[problem],
                "required_letter": self.letter,
            },
            sound=SOUND_WRONG,
        )
        if self.single:
            self.state = "finished"
            words = player.score
            blocks = [
                fail,
                Block(
                    "result",
                    "Tell the final result: how long the chain got and how many words "
                    "the player found. React to it.",
                    {"chain_length": len(self.chain), "player_words": words},
                    sound=SOUND_FINALE,
                ),
            ]
            record = None
            if words > 0 and (self.best is None or words > self.best.get("words", 0)):
                record = {"words": words}
                blocks.append(highscore_block(f"{words} words in a row"))
            blocks.append(goodbye_block())
            return self._speak(
                blocks, expects_reply=False, finished=True, record=record
            )

        player.active = False
        blocks = [
            fail,
            Block(
                "player_out", "Say the player is out.", {"nickname": player.nickname}
            ),
        ]
        active = self.active_players
        if len(active) == 1:
            self.state = "finished"
            blocks.append(
                Block(
                    "winner",
                    "Crown the last player standing as the winner with a big cheer.",
                    {"winner": active[0].nickname, "chain_length": len(self.chain)},
                    sound=SOUND_FINALE,
                )
            )
            blocks.append(goodbye_block())
            return self._speak(blocks, expects_reply=False, finished=True)
        # The next player continues from the same letter; removing the player
        # from the active list already moved the turn to the next one.
        self.turn %= len(active)
        blocks.append(self._next_turn_block(self.current))
        return self._speak(blocks, expects_reply=True)

    def private_facts(self) -> dict[str, Any] | None:
        """Words used so far."""
        return {"used_words": [c["word"] for c in self.chain]} if self.chain else None
