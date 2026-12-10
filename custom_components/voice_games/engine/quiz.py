"""Quiz show: every player gets their own question each round."""

from __future__ import annotations

import random
from typing import Any

from .core import (
    SOUND_CORRECT,
    SOUND_FINALE,
    SOUND_QUESTION,
    SOUND_ROUND,
    SOUND_WRONG,
    Block,
    Game,
    Outcome,
    error,
    goodbye_block,
    highscore_block,
    similarity,
    standings,
    text_key,
)

CATEGORIES = [
    "history",
    "geography",
    "science",
    "nature and animals",
    "sports",
    "film and TV",
    "music",
    "food and drink",
    "technology and inventions",
    "art and literature",
    "language and words",
    "space",
    "everyday knowledge",
    "the human body",
    "world records",
    "famous buildings",
    "mythology",
    "board games and toys",
    "cities and countries",
    "weather and climate",
]
DIFFICULTIES = ("easy", "medium", "hard")
POINTS = {"easy": 1, "medium": 2, "hard": 3}
SIMILAR = 0.7
MIN_QUESTIONS_FOR_RECORD = 3


class QuizGame(Game):
    """Quiz show."""

    kind = "quiz"
    title = "quiz show"

    def __init__(
        self,
        rng: random.Random,
        nicknames: list[str],
        *,
        rounds: int = 3,
        topic: str | None = None,
        difficulty: str | None = None,
        answer_options: bool = True,
        recent_questions: list[frozenset[str]] | None = None,
        best: dict[str, Any] | None = None,
    ) -> None:
        """Init."""
        super().__init__(rng, nicknames)
        self.rounds = max(1, min(int(rounds), 10))
        self.topic = topic.strip() if topic and topic.strip() else None
        self.difficulty = difficulty if difficulty in DIFFICULTIES else None
        self.answer_options = answer_options
        self.recent = list(recent_questions or [])
        self.best = best
        self.asked: list[dict[str, Any]] = []
        self.question: dict[str, Any] | None = None
        self._categories: list[str] = []
        self._planned: dict[str, Any] = {"category": None, "difficulty": "medium"}

    # -- turn bookkeeping ----------------------------------------------------

    @property
    def points_vary(self) -> bool:
        """Points per question rise with the rounds."""
        return not self.difficulty and self.rounds > 1

    @property
    def total_questions(self) -> int:
        """Questions in the whole game."""
        return self.rounds * len(self.players)

    @property
    def question_index(self) -> int:
        """0-based index of the next question."""
        return len(self.asked)

    def _round_of(self, index: int) -> int:
        return index // len(self.players) + 1

    def _player_of(self, index: int):
        return self.players[index % len(self.players)]

    def _difficulty_of(self, round_number: int) -> str:
        if self.difficulty:
            return self.difficulty
        if self.rounds == 1:
            return "medium"
        position = (round_number - 1) / (self.rounds - 1)
        if position < 0.34:
            return "easy"
        if position < 0.67:
            return "medium"
        return "hard"

    def _next_category(self) -> str:
        if self.topic:
            return self.topic
        recent = self._categories[-4:]
        choice = self.rng.choice([c for c in CATEGORIES if c not in recent])
        self._categories.append(choice)
        return choice

    def expected_tool(self) -> str:
        """Tool the game is waiting for."""
        return {
            "await_players": "set_players",
            "await_question": "quiz_question",
            "await_answer": "quiz_answer",
        }.get(self.state, "")

    # -- blocks ------------------------------------------------------------

    def _round_block(self, round_number: int) -> Block:
        difficulty = self._difficulty_of(round_number)
        facts: dict[str, Any] = {"round": round_number, "rounds": self.rounds}
        if self.points_vary:
            facts["difficulty"] = difficulty
            facts["points_per_correct_answer"] = POINTS[difficulty]
        if round_number == self.rounds and self.rounds > 1:
            convey = "Announce the final round with some suspense."
        else:
            convey = f"Announce round {round_number} of {self.rounds}."
        if "points_per_correct_answer" in facts:
            convey += " Mention how many points a correct answer is worth now."
        return Block("round_start", convey, facts, sound=SOUND_ROUND)

    def _request_question(self, blocks: list[Block]) -> Outcome:
        index = self.question_index
        player = self._player_of(index)
        round_number = self._round_of(index)
        difficulty = self._difficulty_of(round_number)
        category = self._next_category()
        self._planned = {"category": category, "difficulty": difficulty}
        self.state = "await_question"
        options = (
            " Also give exactly 3 short answer options (one correct, two plausible "
            "wrong ones) in random order."
            if self.answer_options
            else " The players answer freely, so do not give answer options."
        )
        return self._defer(
            blocks,
            "quiz_question",
            f"Write question {index + 1} of {self.total_questions} for "
            f"{player.nickname}. Category: {category}. Difficulty: {difficulty}. "
            "It must have one clear, short, undisputed correct answer and must not "
            "repeat an earlier question of this game."
            + options
            + " If you know a short surprising fact about the answer, pass it as "
            "fun_fact.",
        )

    # -- moves -------------------------------------------------------------

    def _after_players(self, blocks: list[Block]) -> Outcome:
        rules = Block(
            "rules",
            "Explain the rules in one or two sentences: the number of rounds, that "
            "every player gets their own question each round and earns points for "
            "a correct answer, and that the player with the most points wins."
            + (
                " There are three answer options per question."
                if self.answer_options
                else ""
            ),
            {"rounds": self.rounds, "players": len(self.players)},
        )
        if len(self.players) == 1:
            rules.convey = (
                "Explain the rules in one or two sentences: the number of questions "
                "and that each correct answer earns points; the more the better."
                + (
                    " There are three answer options per question."
                    if self.answer_options
                    else ""
                )
            )
            rules.facts = {"questions": self.rounds}
        return self._request_question([*blocks, rules, self._round_block(1)])

    def quiz_question(
        self,
        question: str,
        correct_answer: str,
        options: list[str] | None = None,
        fun_fact: str | None = None,
    ) -> Outcome:
        """The host supplies the next question."""
        if self.state != "await_question":
            return self.wrong_state("quiz_question")
        question = (question or "").strip()
        correct_answer = (correct_answer or "").strip()
        if not question or not correct_answer:
            return error("question and correct_answer must not be empty.")
        key = text_key(question)
        for earlier in [*(q["key"] for q in self.asked), *self.recent]:
            if similarity(key, earlier) >= SIMILAR:
                return error(
                    "This question is too similar to one asked recently. "
                    "Write a different question.",
                    "quiz_question",
                )
        cleaned: list[str] = []
        if options:
            cleaned = [o.strip() for o in options if o and o.strip()]
            if (
                len({o.casefold() for o in cleaned}) != len(cleaned)
                or not 2 <= len(cleaned) <= 4
            ):
                return error(
                    "options must be 2 to 4 different answers.", "quiz_question"
                )
            if correct_answer.casefold() not in {o.casefold() for o in cleaned}:
                return error(
                    "correct_answer must be exactly one of the options.",
                    "quiz_question",
                )
        elif self.answer_options:
            return error(
                "This quiz uses answer options: pass exactly 3 options.",
                "quiz_question",
            )
        index = self.question_index
        player = self._player_of(index)
        planned = self._planned
        self.question = {
            "question": question,
            "correct_answer": correct_answer,
            "options": cleaned,
            "fun_fact": (fun_fact or "").strip() or None,
            "key": key,
            "player": player,
            "points": POINTS[planned["difficulty"]],
            **planned,
        }
        self.state = "await_answer"
        facts: dict[str, Any] = {
            "nickname": player.nickname,
            "question_number": index + 1,
            "of_total": self.total_questions,
            "question": question,
        }
        convey = (
            "Call the player by their nickname, then ask the question"
            + (" and read the answer options." if cleaned else ".")
            + " Do not reveal or hint at the answer."
        )
        if cleaned:
            facts["options"] = cleaned
        ask = Block("ask_question", convey, facts, sound=SOUND_QUESTION)
        return self._speak([ask], expects_reply=True, private=self.private_facts())

    def quiz_answer(self, player_answer: str, correct: bool) -> Outcome:
        """The host judged the player's answer."""
        if self.state != "await_answer" or self.question is None:
            return self.wrong_state("quiz_answer")
        q = self.question
        player = q["player"]
        if correct:
            player.score += q["points"]
            convey = "Tell the player the answer is right and celebrate briefly."
            if self.points_vary:
                convey += " Mention the points they earn."
        else:
            convey = (
                "Tell the player it is not right and say the correct answer. "
                "Stay light-hearted."
            )
        facts: dict[str, Any] = {
            "nickname": player.nickname,
            "player_answer": player_answer,
            "answer_was_correct": bool(correct),
            "correct_answer": q["correct_answer"],
        }
        if correct:
            facts["points_earned"] = q["points"]
        if q["fun_fact"]:
            facts["fun_fact"] = q["fun_fact"]
            convey += " Then add the fun fact in one short sentence."
        blocks = [
            Block(
                "reveal", convey, facts, sound=SOUND_CORRECT if correct else SOUND_WRONG
            )
        ]
        self.asked.append({**q, "correct": bool(correct)})
        self.question = None

        index = self.question_index
        if index >= self.total_questions:
            return self._finish(blocks)
        if index % len(self.players) == 0:
            finished_round = self._round_of(index - 1)
            if len(self.players) > 1:
                blocks.append(
                    Block(
                        "standings",
                        f"Give the standings after round {finished_round}, briefly.",
                        {"standings": standings(self.players)},
                    )
                )
            else:
                blocks.append(
                    Block(
                        "score",
                        "Tell the player their score so far.",
                        {"points": player.score},
                    )
                )
            blocks.append(self._round_block(self._round_of(index)))
        return self._request_question(blocks)

    def _finish(self, blocks: list[Block]) -> Outcome:
        self.state = "finished"
        record = None
        if len(self.players) == 1:
            player = self.players[0]
            maximum = sum(q["points"] for q in self.asked)
            percent = round(100 * player.score / maximum) if maximum else 0
            blocks.append(
                Block(
                    "result",
                    "Tell the player the final result and react to it: big praise "
                    "for a great score, friendly teasing for a weak one.",
                    {
                        "nickname": player.nickname,
                        "points": player.score,
                        "max_points": maximum,
                        "correct_answers": sum(q["correct"] for q in self.asked),
                        "questions": len(self.asked),
                    },
                    sound=SOUND_FINALE,
                )
            )
            if len(self.asked) >= MIN_QUESTIONS_FOR_RECORD and (
                self.best is None or percent > self.best.get("percent", -1)
            ):
                record = {
                    "percent": percent,
                    "points": player.score,
                    "max_points": maximum,
                }
                blocks.append(
                    highscore_block(
                        f"{player.score} of {maximum} points ({percent} percent)"
                    )
                )
        else:
            ranked = standings(self.players)
            top = ranked[0]["points"]
            winners = [r["nickname"] for r in ranked if r["points"] == top]
            blocks.append(
                Block(
                    "final_standings",
                    "Announce the final scores, from last place to first, building "
                    "suspense.",
                    {"standings": ranked},
                )
            )
            blocks.append(
                Block(
                    "winner",
                    "Crown the winner with a big cheer."
                    if len(winners) == 1
                    else "Announce a tie between the winners and celebrate all of them.",
                    {"winners": winners, "points": top},
                    sound=SOUND_FINALE,
                )
            )
        blocks.append(goodbye_block())
        return self._speak(blocks, expects_reply=False, finished=True, record=record)

    def private_facts(self) -> dict[str, Any] | None:
        """The correct answer of the open question."""
        if self.question:
            return {"correct_answer": self.question["correct_answer"]}
        return None

    def asked_keys(self) -> list[frozenset[str]]:
        """Word sets of the questions asked in this game."""
        return [q["key"] for q in self.asked]
