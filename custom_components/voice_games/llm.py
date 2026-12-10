"""LLM tools of Voice Games, added to the Assist API of every conversation agent."""

from __future__ import annotations

from typing import override

import probatio
from homeassistant.components.llm import LLMTools
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.llm import (
    LLM_API_ASSIST,
    LLMContext,
    Tool,
    ToolAnnotations,
    ToolInput,
    ToolResult,
)

from .const import DOMAIN, TOOL_PREFIX
from .engine import GAMES
from .engine.core import MAX_PLAYERS, MIN_PLAYERS
from .engine.who_am_i import ANSWERS

P = TOOL_PREFIX

PROMPT = f"""You are also the host of voice games: a quiz show, a word chain (also called word snake) and "who am I".
- Start a game with {P}start_game when the user names one or asks to play; if they just want to play something, call {P}start_game without a game.
- The tools control the game flow. Every result has a status:
  - "speak": your reply consists of exactly the blocks in "speak", in that order. Phrase every block freely, briefly and in the user's language, as a lively game show host with fresh wording each time. Do not skip, add, or reorder steps and do not ask anything the blocks do not ask.
  - "call_tool_first": do not reply yet. Immediately call the tool in "next_tool" and follow its "instructions".
  - "error": correct the call as described and call again; do not mention the error to the players.
- Facts under "private" are only for you: never say them.
- Never invent scores, turns, players or results; they come from the tools. You create the questions, words and secrets when a result asks for them, and you judge answers: fairly but generously, accepting synonyms, slips and speech-recognition errors.
- While a game runs, treat what the players say as their move. If they want to stop, call {P}stop; if they want to hear something again, call {P}repeat.
- Speak in plain sentences: no markdown, no asterisks, no lists or line breaks.
- If "expects_reply" is true, your very last sentence is the question to the player and ends with a question mark; say nothing after it (read answer options before the question or inside it)."""

COUNT = probatio.All(
    probatio.Coerce(int), probatio.Range(min=MIN_PLAYERS, max=MAX_PLAYERS)
)


class VoiceGameTool(Tool):
    """A tool that forwards to the game manager."""

    annotations = ToolAnnotations(destructive=False, open_world=False)
    integration = DOMAIN

    def __init__(self, short: str, title: str, description: str, schema: dict) -> None:
        """Init."""
        self.short = short
        self.name = f"{TOOL_PREFIX}{short}"
        self.title = title
        self.description = description
        self.parameters = probatio.Schema(schema)

    @override
    async def async_call(
        self, hass: HomeAssistant, tool_input: ToolInput, llm_context: LLMContext
    ) -> ToolResult:
        """Run the move."""
        try:
            args = self.parameters(tool_input.tool_args)
        except probatio.Invalid as err:
            return ToolResult(data={"status": "error", "error": str(err)}, error=True)
        manager = hass.data.get(DOMAIN)
        if manager is None:
            return ToolResult(
                data={"status": "error", "error": "Voice Games is not set up."},
                error=True,
            )
        data = await manager.async_call(self.short, args, llm_context)
        return ToolResult(data=data, error=data.get("status") == "error")

    def __eq__(self, other: object) -> bool:
        """Tools with the same name are interchangeable."""
        return isinstance(other, VoiceGameTool) and other.name == self.name

    def __hash__(self) -> int:
        """Hash by name."""
        return hash(self.name)


def _opt(name: str, description: str) -> probatio.Optional:
    return probatio.Optional(name, description=description)


def _req(name: str, description: str) -> probatio.Required:
    return probatio.Required(name, description=description)


TOOLS = [
    VoiceGameTool(
        "start_game",
        "Start a voice game",
        "Start a voice game, or offer the available games when the user just wants "
        "to play something (leave game empty). Starting a game ends a running one. "
        "Pass player_count only if the user already said how many people play.",
        {
            _opt(
                "game",
                "quiz = quiz show, word_chain = word chain / word snake, "
                "who_am_i = guess with yes/no questions",
            ): probatio.In(list(GAMES)),
            _opt("player_count", "Number of players, if already known"): COUNT,
            _opt(
                "rounds", "quiz: number of rounds, only if the user asked for it"
            ): probatio.All(probatio.Coerce(int), probatio.Range(min=1, max=10)),
            _opt(
                "topic",
                "quiz: one topic for all questions, only if the user asked for it",
            ): str,
            _opt(
                "difficulty", "quiz: fixed difficulty, only if the user asked for it"
            ): probatio.In(["easy", "medium", "hard"]),
            _opt(
                "answer_options",
                "quiz: false if the user wants to answer without "
                "options (default true)",
            ): bool,
            _opt(
                "category",
                "word_chain / who_am_i: category, only if the user asked for one",
            ): str,
        },
    ),
    VoiceGameTool(
        "set_players",
        "Set the number of players",
        "Tell the running game how many people play, after the players answered "
        "the question how many they are.",
        {_req("player_count", "Number of players"): COUNT},
    ),
    VoiceGameTool(
        "quiz_question",
        "Register a quiz question",
        f"Register the next quiz question you wrote. Only call it when a {DOMAIN} "
        "result asks for a question.",
        {
            _req("question", "The question, in the players' language"): str,
            _req(
                "correct_answer",
                "The correct answer (exactly one of the options, if any)",
            ): str,
            _opt("options", "The answer options in the order you will read them"): [
                str
            ],
            _opt("fun_fact", "A short surprising fact about the answer"): str,
        },
    ),
    VoiceGameTool(
        "quiz_answer",
        "Judge a quiz answer",
        "Report what the current player answered and whether it is correct. Judge "
        "it yourself: accept synonyms, slips, partial names and speech-recognition "
        "errors; an option may be named by its content or its position. 'I don't "
        "know', a pass or no answer counts as wrong.",
        {
            _req("player_answer", "What the player said"): str,
            _req("correct", "Your judgement"): bool,
        },
    ),
    VoiceGameTool(
        "word_chain_turn",
        "Make a word chain move",
        "A move in the word chain. When a player said a word: pass player_word and "
        "valid_word (your judgement whether it is a real word and fits the category, "
        "if there is one; set reason to not_in_category when only the category is "
        "wrong). When you play against a single player, also pass assistant_word: "
        "your next word, starting with the last letter of player_word. When a result "
        "asks for your word, pass only assistant_word.",
        {
            _opt("player_word", "The word the player said"): str,
            _opt("valid_word", "Your judgement of player_word"): bool,
            _opt("reason", "Why player_word is invalid"): probatio.In(
                ["not_valid", "not_in_category"]
            ),
            _opt("assistant_word", "Your own word"): str,
        },
    ),
    VoiceGameTool(
        "who_am_i_secret",
        "Pick the secret",
        "Register the secret answer you picked for who am I. Only call it when a "
        f"{DOMAIN} result asks for it.",
        {_req("secret", "What you are thinking of"): str},
    ),
    VoiceGameTool(
        "who_am_i_question",
        "Answer a yes/no question",
        "The current player asked a question about the secret. Answer it truthfully: "
        "yes, no, partly, or unknown if it cannot be answered with yes or no.",
        {
            _req("question", "The player's question"): str,
            _req("answer", "Your truthful answer"): probatio.In(list(ANSWERS)),
        },
    ),
    VoiceGameTool(
        "who_am_i_guess",
        "Judge a guess",
        "The current player guessed what the secret is. Judge whether the guess names "
        "the secret; accept other names for the same thing and small slips.",
        {
            _req("guess", "The player's guess"): str,
            _req("correct", "Your judgement"): bool,
        },
    ),
    VoiceGameTool(
        "repeat",
        "Repeat",
        "Repeat the current question or request of the running game, when the players "
        "ask to hear it again.",
        {},
    ),
    VoiceGameTool(
        "stop",
        "Stop the game",
        "End the running game when the players want to stop or quit.",
        {},
    ),
]


@callback
def async_get_tools(
    hass: HomeAssistant, llm_context: LLMContext, api_id: str
) -> LLMTools | None:
    """Add the game tools to the Assist API."""
    if api_id != LLM_API_ASSIST or DOMAIN not in hass.data:
        return None
    return LLMTools(tools=list(TOOLS), prompt=PROMPT)


def tool_names() -> list[str]:
    """Names of all tools (tests and docs)."""
    return [t.name for t in TOOLS]


__all__ = ["PROMPT", "TOOLS", "async_get_tools", "tool_names"]
