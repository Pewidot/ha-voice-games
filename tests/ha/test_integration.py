"""Integration tests: setup, LLM tools, sounds and records."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.voice_games.const import (
    CONF_BACKGROUND_MUSIC,
    CONF_MEDIA_PLAYER,
    DOMAIN,
)

PREFIX = f"{DOMAIN}__"


def ctx(device_id: str | None = None) -> llm.LLMContext:
    return llm.LLMContext(
        platform="test",
        context=None,
        language="de",
        assistant="conversation",
        device_id=device_id,
    )


async def setup(hass: HomeAssistant, options: dict | None = None) -> MockConfigEntry:
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, title="Voice Games", options=options or {})
    entry.add_to_hass(hass)
    with patch(
        "homeassistant.components.http.HomeAssistantHTTP.async_register_static_paths",
        AsyncMock(),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def call(hass, tool, args=None, device_id=None):
    api = await llm.async_get_api(hass, "assist", ctx(device_id))
    result = await api.async_call_tool(llm.ToolInput(PREFIX + tool, args or {}))
    return result.data


async def test_config_flow_creates_single_entry(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    with patch(
        "homeassistant.components.http.HomeAssistantHTTP.async_register_static_paths",
        AsyncMock(),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    again = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert again["type"] is FlowResultType.ABORT


async def test_options_flow(hass: HomeAssistant) -> None:
    entry = await setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    with patch(
        "homeassistant.components.http.HomeAssistantHTTP.async_register_static_paths",
        AsyncMock(),
    ):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "sound_effects": True,
                "background_music": False,
                "quiz_rounds": 2,
                "who_am_i_questions": 10,
            },
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_BACKGROUND_MUSIC] is False


async def test_tools_are_part_of_assist_api(hass: HomeAssistant) -> None:
    await setup(hass)
    api = await llm.async_get_api(hass, "assist", ctx())
    names = {t.name for t in api.tools}
    assert {
        PREFIX + "start_game",
        PREFIX + "set_players",
        PREFIX + "quiz_question",
        PREFIX + "quiz_answer",
        PREFIX + "word_chain_turn",
        PREFIX + "who_am_i_secret",
        PREFIX + "who_am_i_question",
        PREFIX + "who_am_i_guess",
        PREFIX + "repeat",
        PREFIX + "stop",
    } <= names
    assert "voice games" in api.api_prompt
    # serializable for the LLM
    for tool in api.tools:
        if tool.name.startswith(PREFIX):
            assert llm.probatio.to_openapi(
                tool.parameters, custom_serializer=api.custom_serializer
            )


async def test_quiz_round_trip_and_record(hass: HomeAssistant, hass_storage) -> None:
    await setup(hass)
    data = await call(hass, "start_game", {})
    assert [b["block"] for b in data["speak"]] == ["offer_games", "ask_game"]

    data = await call(hass, "start_game", {"game": "quiz", "rounds": 3})
    assert [b["block"] for b in data["speak"]] == ["opening", "ask_player_count"]
    data = await call(hass, "set_players", {"player_count": "1"})
    assert data["status"] == "call_tool_first"
    assert data["next_tool"] == PREFIX + "quiz_question"

    for i in range(3):
        q = await call(
            hass,
            "quiz_question",
            {
                "question": f"Frage {i} über Thema{i} Zebra{i} Banane{i}?",
                "correct_answer": "A",
                "options": ["A", "B", "C"],
            },
        )
        assert q["status"] == "speak" and q["private"] == {"correct_answer": "A"}
        data = await call(hass, "quiz_answer", {"player_answer": "A", "correct": True})
    assert data["game_over"] is True
    assert "highscore" in [b["block"] for b in data["speak"]]
    await hass.async_block_till_done()
    manager = hass.data[DOMAIN]
    assert manager.records["quiz"]["percent"] == 100
    assert len(manager._data["recent_questions"]) == 3
    # game is over now
    data = await call(hass, "repeat")
    assert data["status"] == "error"


async def test_bad_arguments_and_wrong_game(hass: HomeAssistant) -> None:
    await setup(hass)
    data = await call(hass, "set_players", {"player_count": 2})
    assert data["status"] == "error" and "start_game" in data["error"]
    await call(hass, "start_game", {"game": "word_chain", "player_count": 1})
    data = await call(hass, "quiz_answer", {"player_answer": "x", "correct": True})
    assert (
        data["status"] == "error"
        and data["expected_tool"] == PREFIX + "word_chain_turn"
    )
    data = await call(hass, "set_players", {"player_count": 99})
    assert data["status"] == "error"


async def test_sessions_are_per_device(hass: HomeAssistant) -> None:
    await setup(hass)
    await call(hass, "start_game", {"game": "quiz"}, device_id="a")
    await call(hass, "start_game", {"game": "who_am_i"}, device_id="b")
    manager = hass.data[DOMAIN]
    assert manager.debug_state()["a"]["game"] == "quiz"
    assert manager.debug_state()["b"]["game"] == "who_am_i"
    data = await call(hass, "stop", device_id="a")
    assert data["game_over"] is True
    assert "a" not in manager.debug_state()


async def test_sounds_play_on_satellite_speaker(hass: HomeAssistant) -> None:
    entry = await setup(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "sat")}
    )
    er.async_get(hass).async_get_or_create(
        "media_player",
        "test",
        "sat_speaker",
        device_id=device.id,
        suggested_object_id="sat",
    )
    hass.states.async_set(
        "media_player.sat", "idle", {"supported_features": 1048576 | 512 | 4096}
    )
    play = async_mock_service(hass, "media_player", "play_media")
    stop = async_mock_service(hass, "media_player", "media_stop")

    await call(
        hass, "start_game", {"game": "quiz", "player_count": 1}, device_id=device.id
    )
    await hass.async_block_till_done()
    # deferred outcome: no jingle yet, but the music started
    assert [c.data["media_content_id"].rsplit("/", 1)[-1] for c in play] == [
        "music_loop.mp3"
    ]
    assert "announce" not in play[0].data

    await call(
        hass,
        "quiz_question",
        {
            "question": "Wie heißt die Hauptstadt von Peru?",
            "correct_answer": "Lima",
            "options": ["Lima", "Quito", "Bogotá"],
        },
        device_id=device.id,
    )
    await hass.async_block_till_done()
    # the opening block comes first, so the intro jingle plays right before the speech
    assert play[-1].data["media_content_id"].endswith("/voice_games/sounds/intro.mp3")
    assert play[-1].data["announce"] is True
    assert play[-1].data["entity_id"] == "media_player.sat"

    await call(hass, "stop", device_id=device.id)
    await hass.async_block_till_done()
    assert len(stop) == 1
    assert play[-1].data["media_content_id"].endswith("outro.mp3")


async def test_music_pauses_while_the_satellite_thinks_or_speaks(
    hass: HomeAssistant,
) -> None:
    entry = await setup(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "sat2")}
    )
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "media_player",
        "test",
        "sat2_speaker",
        device_id=device.id,
        suggested_object_id="sat2",
    )
    registry.async_get_or_create(
        "assist_satellite",
        "test",
        "sat2_satellite",
        device_id=device.id,
        suggested_object_id="sat2",
    )
    hass.states.async_set(
        "media_player.sat2", "idle", {"supported_features": 1048576 | 512 | 4096}
    )
    play = async_mock_service(hass, "media_player", "play_media")
    stop = async_mock_service(hass, "media_player", "media_stop")

    def music() -> int:
        return sum(c.data["media_content_id"].endswith("music_loop.mp3") for c in play)

    async def satellite(state: str) -> None:
        hass.states.async_set("assist_satellite.sat2", state)
        await hass.async_block_till_done()

    await satellite("processing")
    await call(
        hass, "start_game", {"game": "quiz", "player_count": 1}, device_id=device.id
    )
    await hass.async_block_till_done()
    assert music() == 0  # not under the reply
    await satellite("responding")
    assert music() == 0
    await satellite("listening")
    assert (music(), len(stop)) == (1, 0)  # while the player answers

    await satellite("processing")
    assert len(stop) == 1
    await satellite("responding")
    assert (music(), len(stop)) == (1, 1)
    await satellite("idle")
    assert music() == 2

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=65))
    await hass.async_block_till_done()
    assert music() == 3  # the loop restarts

    await satellite("processing")
    assert len(stop) == 2
    await call(hass, "stop", device_id=device.id)
    await hass.async_block_till_done()
    assert len(stop) == 2  # already paused, nothing left to stop
    await satellite("idle")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=200))
    await hass.async_block_till_done()
    assert music() == 3  # game over: the music stays off


async def test_configured_player_and_disabled_music(hass: HomeAssistant) -> None:
    await setup(
        hass, {CONF_MEDIA_PLAYER: "media_player.living", CONF_BACKGROUND_MUSIC: False}
    )
    hass.states.async_set("media_player.living", "idle", {"supported_features": 512})
    play = async_mock_service(hass, "media_player", "play_media")
    await call(hass, "start_game", {"game": "word_chain"})
    await hass.async_block_till_done()
    assert len(play) == 1
    assert play[0].data["media_content_id"].endswith("intro.mp3")
    assert "announce" not in play[0].data  # speaker cannot announce
    await call(hass, "stop")


def _chat_log(hass: HomeAssistant, tool_data: dict | None, reply: str):
    from homeassistant.components.conversation.chat_log import (
        AssistantContent,
        ChatLog,
        ToolResultContent,
        UserContent,
    )

    log = ChatLog(hass, "test")
    log.content.append(UserContent(content="B ist die Antwort"))
    if tool_data is not None:
        log.content.append(
            ToolResultContent(
                agent_id="conversation.test",
                tool_call_id="1",
                tool_name=PREFIX + "quiz_answer",
                result=llm.ToolResult(tool_data),
            )
        )
    log.content.append(AssistantContent(agent_id="conversation.test", content=reply))
    return log


async def test_microphone_stays_open_while_a_game_waits(hass: HomeAssistant) -> None:
    entry = await setup(hass)
    waiting = {"status": "speak", "speak": [], "expects_reply": True}
    done = {"status": "speak", "speak": [], "expects_reply": False}
    question = "Frage 2: Welches Tier ist das größte? A) Elefant B) Giraffe"

    assert _chat_log(hass, waiting, question).continue_conversation
    assert not _chat_log(hass, done, "Danke fürs Spielen!").continue_conversation
    assert not _chat_log(hass, None, "Licht ist aus.").continue_conversation
    # Home Assistant's own rule still applies.
    assert _chat_log(hass, done, "Noch eine Runde?").continue_conversation

    # A game result from an earlier turn does not count.
    log = _chat_log(hass, waiting, question)
    from homeassistant.components.conversation.chat_log import (
        AssistantContent,
        UserContent,
    )

    log.content.append(UserContent(content="Mach das Licht aus"))
    log.content.append(AssistantContent(agent_id="conversation.test", content="Ok."))
    assert not log.continue_conversation

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not _chat_log(hass, waiting, question).continue_conversation


async def test_real_quiz_question_keeps_microphone_open(hass: HomeAssistant) -> None:
    await setup(hass)
    data = await call(hass, "start_game", {"game": "quiz", "player_count": 1})
    while data["status"] == "call_tool_first":
        data = await call(
            hass,
            "quiz_question",
            {
                "question": "Welcher Planet ist der größte?",
                "correct_answer": "Jupiter",
                "options": ["Mars", "Jupiter", "Venus"],
            },
        )
    assert data["status"] == "speak"
    assert data["expects_reply"] is True
    assert _chat_log(hass, data, "Mars, Jupiter oder Venus. Los!").continue_conversation
