"""Shared building blocks of the game engine.

The engine is plain Python without Home Assistant imports. A game is a small
state machine. Every move returns an ``Outcome``: either the ordered list of
moderation blocks the host has to speak now, a request to call another tool
first (when the host still has to supply content such as a question), or an
error explaining what the host did wrong.

The blocks fix *what* is said and in which order; the language model only
phrases each block in its own words.
"""

from __future__ import annotations

import random
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

MIN_PLAYERS = 1
MAX_PLAYERS = 6

STATUS_SPEAK = "speak"
STATUS_CALL_TOOL = "call_tool_first"
STATUS_ERROR = "error"

# Sounds named here must exist as sounds/<name>.mp3.
SOUND_INTRO = "intro"
SOUND_PLAYERS = "players"
SOUND_ROUND = "round"
SOUND_QUESTION = "question"
SOUND_CORRECT = "correct"
SOUND_WRONG = "wrong"
SOUND_ACCEPT = "accept"
SOUND_FINALE = "finale"
SOUND_OUTRO = "outro"
SOUND_MENU = "menu"

ALL_SOUNDS = (
    SOUND_INTRO,
    SOUND_PLAYERS,
    SOUND_ROUND,
    SOUND_QUESTION,
    SOUND_CORRECT,
    SOUND_WRONG,
    SOUND_ACCEPT,
    SOUND_FINALE,
    SOUND_OUTRO,
    SOUND_MENU,
)

MUSIC_START = "start"
MUSIC_STOP = "stop"


@dataclass
class Block:
    """One moderation step the host has to speak."""

    block: str
    convey: str
    facts: dict[str, Any] = field(default_factory=dict)
    sound: str | None = None

    def as_dict(self, number: int) -> dict[str, Any]:
        """Serialize for the language model."""
        return {"n": number, "block": self.block, "convey": self.convey, **self.facts}


@dataclass
class Outcome:
    """Result of a move."""

    status: str
    blocks: list[Block] = field(default_factory=list)
    next_tool: str | None = None
    instructions: str | None = None
    expects_reply: bool = False
    error: str | None = None
    private: dict[str, Any] | None = None
    music: str | None = None
    finished: bool = False
    record: dict[str, Any] | None = None

    @property
    def sound(self) -> str | None:
        """Sound to play right before the blocks are spoken."""
        if self.status != STATUS_SPEAK:
            return None
        sounds = [b.sound for b in self.blocks if b.sound]
        if SOUND_FINALE in sounds:
            return SOUND_FINALE
        return sounds[0] if sounds else None

    def to_tool_data(self, tool_prefix: str) -> dict[str, Any]:
        """Serialize for the language model."""
        data: dict[str, Any] = {"status": self.status}
        if self.status == STATUS_SPEAK:
            data["speak"] = [b.as_dict(i) for i, b in enumerate(self.blocks, 1)]
            data["expects_reply"] = self.expects_reply
            data["game_over"] = self.finished
        elif self.status == STATUS_CALL_TOOL:
            data["next_tool"] = f"{tool_prefix}{self.next_tool}"
            data["instructions"] = self.instructions
        else:
            data["error"] = self.error
            if self.next_tool:
                data["expected_tool"] = f"{tool_prefix}{self.next_tool}"
        if self.private:
            data["private"] = self.private
        return data


def error(message: str, expected_tool: str | None = None) -> Outcome:
    """Build an error outcome."""
    return Outcome(STATUS_ERROR, error=message, next_tool=expected_tool)


@dataclass
class Player:
    """A player of a game."""

    number: int
    nickname: str
    score: int = 0
    active: bool = True

    def as_fact(self) -> dict[str, Any]:
        """Serialize for blocks."""
        return {"player": self.number, "nickname": self.nickname}


def opening_block(game_title: str) -> Block:
    """Opening of every game."""
    return Block(
        "opening",
        "Open the game as an energetic show host in one or two sentences. "
        "Invent a fresh opener every time, never the same words twice.",
        {"game": game_title},
        sound=SOUND_INTRO,
    )


def ask_player_count_block() -> Block:
    """Ask how many people play."""
    return Block(
        "ask_player_count",
        f"Ask how many people are playing ({MIN_PLAYERS} to {MAX_PLAYERS}).",
    )


def introduce_players_block(players: list[Player]) -> Block:
    """Hand out the nicknames."""
    if len(players) == 1:
        convey = "Tell the player their nickname for this game, with a playful remark."
    else:
        convey = (
            "Give every player their nickname, in the listed order "
            "(player 1 gets the first one, and so on). Tell them to remember it, "
            "because you will call each of them by it."
        )
    return Block(
        "introduce_players",
        convey,
        {"players": [p.as_fact() for p in players]},
        sound=SOUND_PLAYERS,
    )


def standings(players: list[Player]) -> list[dict[str, Any]]:
    """Players sorted by score."""
    ranked = sorted(players, key=lambda p: (-p.score, p.number))
    return [{"nickname": p.nickname, "points": p.score} for p in ranked]


def highscore_block(detail: str) -> Block:
    """A new all-time record."""
    return Block(
        "highscore",
        "Announce that this is a new all-time record of this home and celebrate it.",
        {"record": detail},
    )


def goodbye_block() -> Block:
    """Close the show."""
    return Block(
        "goodbye",
        "Thank everyone, close the show warmly and mention they can start "
        "a new game any time.",
        sound=SOUND_OUTRO,
    )


_UMLAUTS = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "s"})
_ARTICLES = {
    "der",
    "die",
    "das",
    "den",
    "dem",
    "des",
    "ein",
    "eine",
    "einen",
    "einem",
    "the",
    "a",
    "an",
}


def clean_word(text: str) -> str:
    """Strip punctuation and a leading article from a spoken word."""
    words = text.strip().strip(".,!?;:\"'„“”»«").split()
    if len(words) > 1 and words[0].casefold() in _ARTICLES:
        words = words[1:]
    return " ".join(words)


def letter_key(text: str) -> str:
    """Lowercase letters only, umlauts and accents folded (Ä -> a, é -> e)."""
    folded = unicodedata.normalize("NFKC", text).lower().translate(_UMLAUTS).casefold()
    decomposed = unicodedata.normalize("NFKD", folded)
    return "".join(ch for ch in decomposed if ch.isalpha())


def text_key(text: str) -> frozenset[str]:
    """Set of normalized words, used to spot repeated questions."""
    folded = unicodedata.normalize("NFKC", text).lower().translate(_UMLAUTS).casefold()
    return frozenset(w for w in re.split(r"\W+", folded) if len(w) > 2)


def similarity(a: frozenset[str], b: frozenset[str]) -> float:
    """Jaccard similarity of two word sets."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


class Game:
    """Base class of a game."""

    kind = ""
    title = ""

    def __init__(self, rng: random.Random, nicknames: list[str]) -> None:
        """Init."""
        self.rng = rng
        self._nickname_pool = nicknames
        self.players: list[Player] = []
        self.pending: list[Block] = []
        self.state = "await_players"
        self.turn = 0  # index into active players
        self.finished = False
        self._repeat: list[Block] = []

    # -- helpers -----------------------------------------------------------

    def _speak(
        self,
        blocks: list[Block],
        *,
        expects_reply: bool,
        music: str | None = None,
        finished: bool = False,
        record: dict[str, Any] | None = None,
        private: dict[str, Any] | None = None,
    ) -> Outcome:
        """Speak pending blocks followed by the given ones."""
        all_blocks = [*self.pending, *blocks]
        self.pending = []
        if expects_reply:
            # The last blocks ask for input; remember them for repeat().
            self._repeat = blocks[-1:]
        if finished:
            self.finished = True
            music = MUSIC_STOP
        return Outcome(
            STATUS_SPEAK,
            all_blocks,
            expects_reply=expects_reply,
            music=music,
            finished=finished,
            record=record,
            private=private,
        )

    def _defer(
        self,
        blocks: list[Block],
        tool: str,
        instructions: str,
        private: dict[str, Any] | None = None,
        music: str | None = None,
    ) -> Outcome:
        """Hold blocks back until the host supplied content via another tool."""
        self.pending.extend(blocks)
        return Outcome(
            STATUS_CALL_TOOL,
            next_tool=tool,
            instructions=instructions,
            private=private,
            music=music,
        )

    def _assign_players(self, count: int) -> list[Player]:
        names = self.rng.sample(self._nickname_pool, count)
        self.players = [Player(i, name) for i, name in enumerate(names, 1)]
        return self.players

    @property
    def active_players(self) -> list[Player]:
        """Players still in the game."""
        return [p for p in self.players if p.active]

    @property
    def current(self) -> Player:
        """Player whose turn it is."""
        active = self.active_players
        return active[self.turn % len(active)]

    def _advance(self) -> None:
        self.turn = (self.turn + 1) % max(len(self.active_players), 1)

    def wrong_state(self, tool: str) -> Outcome:
        """The host called a tool that does not fit the current state."""
        expected = self.expected_tool()
        return error(
            f"{tool} does not fit now; the {self.kind} game is waiting for "
            f"{expected}. Call that instead.",
            expected,
        )

    # -- moves shared by all games ----------------------------------------

    def expected_tool(self) -> str:
        """Tool the game is waiting for."""
        return {
            "await_players": "set_players",
        }.get(self.state, "")

    def start(self, player_count: int | None) -> Outcome:
        """Open the game."""
        self.pending = [opening_block(self.title)]
        if player_count is None:
            return self._speak(
                [ask_player_count_block()], expects_reply=True, music=MUSIC_START
            )
        outcome = self.set_players(player_count)
        outcome.music = MUSIC_START
        return outcome

    def set_players(self, count: int) -> Outcome:
        """Set the number of players."""
        if self.state != "await_players":
            return self.wrong_state("set_players")
        if not MIN_PLAYERS <= count <= MAX_PLAYERS:
            return error(
                f"player_count must be between {MIN_PLAYERS} and {MAX_PLAYERS}. "
                "Ask the players again."
            )
        players = self._assign_players(count)
        return self._after_players([introduce_players_block(players)])

    def _after_players(self, blocks: list[Block]) -> Outcome:
        raise NotImplementedError

    def repeat(self) -> Outcome:
        """Say the last request for input again."""
        if not self._repeat:
            return error("There is nothing to repeat right now.")
        return Outcome(
            STATUS_SPEAK,
            list(self._repeat),
            expects_reply=True,
            private=self.private_facts(),
        )

    def stop(self) -> Outcome:
        """End the game early."""
        blocks: list[Block] = []
        if self.players and any(p.score for p in self.players):
            blocks.append(
                Block(
                    "standings",
                    "The game is ended early. Give the current scores.",
                    {"standings": standings(self.players)},
                )
            )
        else:
            blocks.append(Block("game_ended", "Say the game is ended early."))
        blocks.append(goodbye_block())
        self.pending = []
        return self._speak(blocks, expects_reply=False, finished=True)

    def private_facts(self) -> dict[str, Any] | None:
        """Facts the host must keep in mind but never say."""
        return None

    def status(self) -> dict[str, Any]:
        """Snapshot for debugging and the status tool."""
        return {
            "game": self.kind,
            "state": self.state,
            "players": [
                {"nickname": p.nickname, "points": p.score, "active": p.active}
                for p in self.players
            ],
        }
