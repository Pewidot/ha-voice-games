"""Who am I: the host thinks of something, the players ask yes/no questions."""

from __future__ import annotations

import random
from typing import Any

from .core import (
    SOUND_FINALE,
    SOUND_QUESTION,
    SOUND_WRONG,
    Block,
    Game,
    Outcome,
    error,
    goodbye_block,
    highscore_block,
)

ANSWERS = {
    "yes": "yes",
    "no": "no",
    "partly": "partly / it depends",
    "unknown": "you cannot answer that with yes or no (ask for a yes/no question)",
}
DEFAULT_CATEGORY = "a famous person, an animal or a thing"
REMINDERS = {10, 5, 3, 1}


class WhoAmIGame(Game):
    """Who am I."""

    kind = "who_am_i"
    title = "who am I"

    def __init__(
        self,
        rng: random.Random,
        nicknames: list[str],
        *,
        category: str | None = None,
        max_questions: int = 20,
        best: dict[str, Any] | None = None,
    ) -> None:
        """Init."""
        super().__init__(rng, nicknames)
        self.category = (
            category.strip() if category and category.strip() else DEFAULT_CATEGORY
        )
        self.max_questions = max(3, min(int(max_questions), 50))
        self.best = best
        self.secret: str | None = None
        self.used = 0
        self.log: list[dict[str, Any]] = []

    @property
    def remaining(self) -> int:
        """Questions left."""
        return self.max_questions - self.used

    def expected_tool(self) -> str:
        """Tool the game is waiting for."""
        return {
            "await_players": "set_players",
            "await_secret": "who_am_i_secret",
            "await_move": "who_am_i_question or who_am_i_guess",
        }.get(self.state, "")

    def _after_players(self, blocks: list[Block]) -> Outcome:
        if len(self.players) == 1:
            convey = (
                "Explain the rules briefly: you think of something from the "
                "category, the player asks yes/no questions and may guess at any "
                "time; every question and every guess counts; the fewer needed, "
                "the better."
            )
        else:
            convey = (
                "Explain the rules briefly: you think of something from the "
                "category, the players take turns asking one yes/no question or "
                "making one guess; every question and guess counts; whoever "
                "guesses it wins."
            )
        rules = Block(
            "rules",
            convey,
            {"category": self.category, "max_questions": self.max_questions},
        )
        self.state = "await_secret"
        return self._defer(
            [*blocks, rules],
            "who_am_i_secret",
            f"Secretly pick one specific answer from the category '{self.category}' "
            "that the players have a fair chance to guess, and pass it as secret. "
            "Never say it until the game reveals it.",
        )

    def who_am_i_secret(self, secret: str) -> Outcome:
        """The host picked the secret."""
        if self.state != "await_secret":
            return self.wrong_state("who_am_i_secret")
        secret = (secret or "").strip()
        if not secret:
            return error("secret must not be empty.", "who_am_i_secret")
        self.secret = secret
        self.state = "await_move"
        ready = Block(
            "ready",
            "Say you have picked something (never reveal it) and invite the player "
            "to ask the first question.",
            {"nickname": self.current.nickname},
            sound=SOUND_QUESTION,
        )
        return self._speak([ready], expects_reply=True, private=self.private_facts())

    def _continue(self, blocks: list[Block]) -> Outcome:
        if self.remaining <= 0:
            self.state = "finished"
            blocks.append(
                Block(
                    "reveal",
                    "Nobody guessed it. Reveal the answer with a little drama.",
                    {"answer": self.secret},
                    sound=SOUND_WRONG,
                )
            )
            blocks.append(goodbye_block())
            return self._speak(blocks, expects_reply=False, finished=True)
        if self.remaining in REMINDERS:
            blocks.append(
                Block(
                    "questions_left",
                    "Mention how many questions are left.",
                    {"questions_left": self.remaining},
                )
            )
        self._advance()
        blocks.append(
            Block(
                "next_turn",
                "Invite the player to ask the next question or to guess."
                if len(self.players) > 1
                else "Invite the player to ask on or to guess.",
                {"nickname": self.current.nickname},
            )
        )
        return self._speak(blocks, expects_reply=True, private=self.private_facts())

    def who_am_i_question(self, question: str, answer: str) -> Outcome:
        """A yes/no question, answered truthfully by the host."""
        if self.state != "await_move":
            return self.wrong_state("who_am_i_question")
        if answer not in ANSWERS:
            return error(
                f"answer must be one of {sorted(ANSWERS)}.", "who_am_i_question"
            )
        player = self.current
        counted = answer != "unknown"
        if counted:
            self.used += 1
        self.log.append({"question": question, "answer": answer, "by": player.nickname})
        blocks = [
            Block(
                "answer",
                "Answer the question with exactly this answer, maybe with a tiny "
                "playful remark, but give no extra hints.",
                {
                    "nickname": player.nickname,
                    "question": question,
                    "answer": ANSWERS[answer],
                },
            )
        ]
        if not counted:
            blocks[0].convey = (
                "Explain that this cannot be answered with yes or no and ask the same "
                "player for a yes/no question. It does not count."
            )
            return self._speak(blocks, expects_reply=True, private=self.private_facts())
        return self._continue(blocks)

    def who_am_i_guess(self, guess: str, correct: bool) -> Outcome:
        """A guess, judged by the host."""
        if self.state != "await_move":
            return self.wrong_state("who_am_i_guess")
        player = self.current
        self.used += 1
        self.log.append(
            {"guess": guess, "correct": bool(correct), "by": player.nickname}
        )
        if not correct:
            blocks = [
                Block(
                    "wrong_guess",
                    "Tell the player that is not it. Keep the mood up.",
                    {"nickname": player.nickname, "guess": guess},
                    sound=SOUND_WRONG,
                )
            ]
            return self._continue(blocks)
        self.state = "finished"
        player.score += 1
        blocks = [
            Block(
                "correct_guess",
                "Celebrate: the player guessed it. Reveal the answer and how many "
                "questions it took.",
                {
                    "nickname": player.nickname,
                    "answer": self.secret,
                    "questions_used": self.used,
                },
                sound=SOUND_FINALE,
            )
        ]
        record = None
        if len(self.players) == 1 and (
            self.best is None or self.used < self.best.get("questions", 10**6)
        ):
            record = {"questions": self.used}
            blocks.append(highscore_block(f"guessed after only {self.used} questions"))
        blocks.append(goodbye_block())
        return self._speak(blocks, expects_reply=False, finished=True, record=record)

    def private_facts(self) -> dict[str, Any] | None:
        """The secret and what was asked so far."""
        if self.secret is None:
            return None
        return {
            "secret": self.secret,
            "questions_used": self.used,
            "asked_so_far": self.log[-12:],
        }
