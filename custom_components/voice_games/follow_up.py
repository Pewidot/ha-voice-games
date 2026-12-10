"""Keep the microphone open while a game waits for an answer.

Home Assistant reopens the microphone of a voice satellite only when the reply
of the conversation agent ends with a question mark. Models do not always
manage that, for example when they read the answer options after the question.
While a game waits for a player, the game decides instead of the punctuation.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.conversation.chat_log import ChatLog

from .const import TOOL_PREFIX

_ORIGINAL = "_voice_games_original_continue_conversation"


def game_waits_for_reply(chat_log: ChatLog) -> bool:
    """Whether the last game result of the current turn expects an answer."""
    for content in reversed(chat_log.content):
        if content.role == "user":
            return False
        if content.role == "tool_result" and content.tool_name.startswith(TOOL_PREFIX):
            data: Any = getattr(content.result, "data", None)
            return isinstance(data, dict) and data.get("expects_reply") is True
    return False


def install() -> None:
    """Extend ChatLog.continue_conversation with the game state (once)."""
    if _ORIGINAL in vars(ChatLog):
        return
    original: property = vars(ChatLog)["continue_conversation"]

    def continue_conversation(self: ChatLog) -> bool:
        return bool(original.fget(self)) or game_waits_for_reply(self)

    setattr(ChatLog, _ORIGINAL, original)
    ChatLog.continue_conversation = property(  # type: ignore[method-assign]
        continue_conversation, doc=original.__doc__
    )


def uninstall() -> None:
    """Restore Home Assistant's own rule."""
    original = vars(ChatLog).get(_ORIGINAL)
    if original is None:
        return
    ChatLog.continue_conversation = original  # type: ignore[method-assign]
    delattr(ChatLog, _ORIGINAL)
