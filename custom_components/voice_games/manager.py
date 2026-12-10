"""Runs the games: one session per voice satellite, records and sounds."""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.llm import LLMContext
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_QUIZ_ROUNDS,
    CONF_WHO_AM_I_QUESTIONS,
    DEFAULT_QUIZ_ROUNDS,
    DEFAULT_WHO_AM_I_QUESTIONS,
    RECENT_QUESTIONS,
    SESSION_TIMEOUT,
    STORAGE_KEY,
    STORAGE_VERSION,
    TOOL_PREFIX,
)
from .engine import GAMES, Game, Outcome, menu, nicknames_for
from .engine.core import error
from .engine.quiz import QuizGame
from .engine.who_am_i import WhoAmIGame
from .engine.word_chain import WordChainGame
from .sound import SoundPlayer

_LOGGER = logging.getLogger(__name__)

NO_GAME = (
    "No game is running on this device. Start one with "
    f"{TOOL_PREFIX}start_game (without a game to offer the games)."
)


@dataclass
class Session:
    """A running game on one device."""

    game: Game
    device_id: str | None
    touched: float


class VoiceGamesManager:
    """Owns the sessions, the records and the sound player."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Init."""
        self.hass = hass
        self.entry = entry
        self.sound = SoundPlayer(hass, entry.options)
        self.sessions: dict[str, Session] = {}
        self.rng = random.Random()
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._data: dict[str, Any] = {"records": {}, "recent_questions": []}
        self._unsub_cleanup: Any = None

    async def async_load(self) -> None:
        """Load records and start the idle cleanup."""
        if stored := await self._store.async_load():
            self._data.update(stored)
        self._unsub_cleanup = async_track_time_interval(
            self.hass, self._async_cleanup, timedelta(minutes=2)
        )

    async def async_shutdown(self) -> None:
        """Stop sessions and music."""
        if self._unsub_cleanup:
            self._unsub_cleanup()
        self.sessions.clear()
        await self.sound.async_shutdown()

    async def _async_cleanup(self, _now: Any = None) -> None:
        now = time.monotonic()
        for key, session in list(self.sessions.items()):
            if now - session.touched > SESSION_TIMEOUT:
                self.sessions.pop(key, None)
                await self.sound.async_stop_music(key)

    @property
    def records(self) -> dict[str, Any]:
        """All-time records per game."""
        return self._data["records"]

    @staticmethod
    def session_key(llm_context: LLMContext) -> str:
        """One game per voice satellite; chats without a device share one."""
        return llm_context.device_id or "default"

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(lambda: self._data, 5)

    def _recent_question_keys(self) -> list[frozenset[str]]:
        return [frozenset(words) for words in self._data["recent_questions"]]

    def _remember_questions(self, game: QuizGame) -> None:
        recent = self._data["recent_questions"]
        recent.extend(sorted(key) for key in game.asked_keys())
        del recent[:-RECENT_QUESTIONS]
        self._save()

    def _new_game(self, kind: str, args: dict[str, Any], language: str | None) -> Game:
        nicknames = nicknames_for(language or self.hass.config.language)
        best = self.records.get(kind)
        options = self.entry.options
        if kind == QuizGame.kind:
            return QuizGame(
                self.rng,
                nicknames,
                rounds=args.get("rounds")
                or options.get(CONF_QUIZ_ROUNDS, DEFAULT_QUIZ_ROUNDS),
                topic=args.get("topic"),
                difficulty=args.get("difficulty"),
                answer_options=args.get("answer_options", True),
                recent_questions=self._recent_question_keys(),
                best=best,
            )
        if kind == WordChainGame.kind:
            return WordChainGame(
                self.rng, nicknames, category=args.get("category"), best=best
            )
        return WhoAmIGame(
            self.rng,
            nicknames,
            category=args.get("category"),
            max_questions=options.get(
                CONF_WHO_AM_I_QUESTIONS, DEFAULT_WHO_AM_I_QUESTIONS
            ),
            best=best,
        )

    def _dispatch(
        self, tool: str, args: dict[str, Any], key: str, llm_context: LLMContext
    ) -> tuple[Outcome, Game | None]:
        if tool == "start_game":
            kind = args.get("game")
            if not kind:
                return menu(), None
            game = self._new_game(kind, args, llm_context.language)
            self.sessions[key] = Session(game, llm_context.device_id, time.monotonic())
            return game.start(args.get("player_count")), game

        session = self.sessions.get(key)
        if session is None or time.monotonic() - session.touched > SESSION_TIMEOUT:
            self.sessions.pop(key, None)
            return error(NO_GAME, "start_game"), None
        session.touched = time.monotonic()
        game = session.game

        if tool == "stop":
            return game.stop(), game
        if tool == "repeat":
            return game.repeat(), game
        if tool == "set_players":
            return game.set_players(args["player_count"]), game

        handlers = {
            "quiz_question": (
                QuizGame,
                lambda g: g.quiz_question(
                    args["question"],
                    args["correct_answer"],
                    args.get("options"),
                    args.get("fun_fact"),
                ),
            ),
            "quiz_answer": (
                QuizGame,
                lambda g: g.quiz_answer(args["player_answer"], args["correct"]),
            ),
            "word_chain_turn": (
                WordChainGame,
                lambda g: g.word_chain_turn(
                    args.get("player_word"),
                    args.get("valid_word"),
                    args.get("assistant_word"),
                    args.get("reason"),
                ),
            ),
            "who_am_i_secret": (
                WhoAmIGame,
                lambda g: g.who_am_i_secret(args["secret"]),
            ),
            "who_am_i_question": (
                WhoAmIGame,
                lambda g: g.who_am_i_question(args["question"], args["answer"]),
            ),
            "who_am_i_guess": (
                WhoAmIGame,
                lambda g: g.who_am_i_guess(args["guess"], args["correct"]),
            ),
        }
        game_type, handler = handlers[tool]
        if not isinstance(game, game_type):
            return game.wrong_state(tool), game
        return handler(game), game

    async def async_call(
        self, tool: str, args: dict[str, Any], llm_context: LLMContext
    ) -> dict[str, Any]:
        """Run a tool and return the data for the language model."""
        key = self.session_key(llm_context)
        previous = self.sessions.get(key)
        outcome, game = self._dispatch(tool, args, key, llm_context)

        if tool == "start_game" and previous is not None and previous.game is not game:
            await self.sound.async_stop_music(key)
        if game is not None and outcome.finished:
            self.sessions.pop(key, None)
            if outcome.record:
                self.records[game.kind] = {
                    **outcome.record,
                    "date": dt_util.now().isoformat(),
                }
                self._save()
            if isinstance(game, QuizGame) and game.asked:
                self._remember_questions(game)

        if outcome.sound or outcome.music:
            device_id = previous.device_id if previous else llm_context.device_id
            self.hass.async_create_task(
                self.sound.async_apply(key, device_id, outcome.sound, outcome.music),
                f"{TOOL_PREFIX}sound",
            )

        data = outcome.to_tool_data(TOOL_PREFIX)
        if game is not None and outcome.status != "speak":
            data["game_state"] = game.status()
        return data

    def debug_state(self) -> dict[str, Any]:
        """Running sessions (diagnostics)."""
        return {key: s.game.status() for key, s in self.sessions.items()}


__all__ = ["GAMES", "VoiceGamesManager"]
