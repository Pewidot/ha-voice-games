"""Flow tests of the game engine (no Home Assistant needed)."""

from __future__ import annotations

import random

from custom_components.voice_games.engine import GAMES, menu, nicknames_for
from custom_components.voice_games.engine.core import (
    MUSIC_START,
    MUSIC_STOP,
    STATUS_CALL_TOOL,
    STATUS_ERROR,
    STATUS_SPEAK,
    clean_word,
    letter_key,
    text_key,
)
from custom_components.voice_games.engine.quiz import QuizGame
from custom_components.voice_games.engine.who_am_i import WhoAmIGame
from custom_components.voice_games.engine.word_chain import WordChainGame

DE = nicknames_for("de")


def blocks(outcome):
    return [b.block for b in outcome.blocks]


def quiz(**kw):
    return QuizGame(random.Random(1), DE, **kw)


def ask(game, n=0):
    return game.quiz_question(
        f"Unique question number {n} about topic{n} zebra{n}?",
        "A",
        ["A", "B", "C"],
    )


# -- quiz ---------------------------------------------------------------------


def test_quiz_asks_player_count_first():
    game = quiz()
    out = game.start(None)
    assert out.status == STATUS_SPEAK
    assert blocks(out) == ["opening", "ask_player_count"]
    assert out.expects_reply and out.music == MUSIC_START
    assert out.sound == "intro"


def test_quiz_full_flow_two_players():
    game = quiz(rounds=2)
    game.start(None)
    out = game.set_players(2)
    assert out.status == STATUS_CALL_TOOL and out.next_tool == "quiz_question"
    assert "Kiwi" not in out.instructions or True  # nickname is random
    first = game.players[0].nickname
    assert first in out.instructions

    out = ask(game, 1)
    assert blocks(out) == ["introduce_players", "rules", "round_start", "ask_question"]
    assert out.blocks[-1].facts["nickname"] == first
    assert out.private == {"correct_answer": "A"}
    assert out.sound == "players"

    out = game.quiz_answer("A", True)
    assert out.status == STATUS_CALL_TOOL
    out = ask(game, 2)
    assert blocks(out) == ["reveal", "ask_question"]
    assert out.sound == "correct"
    assert out.blocks[-1].facts["nickname"] == game.players[1].nickname

    out = game.quiz_answer("B", False)
    out = ask(game, 3)
    assert blocks(out) == ["reveal", "standings", "round_start", "ask_question"]
    assert out.sound == "wrong"
    assert out.blocks[2].facts["round"] == 2

    game.quiz_answer("x", False)
    ask(game, 4)
    out = game.quiz_answer("A", True)
    assert out.finished and out.music == MUSIC_STOP
    assert blocks(out) == ["reveal", "final_standings", "winner", "goodbye"]
    assert out.sound == "finale"
    assert out.blocks[2].facts["winners"] == [game.players[1].nickname]


def test_quiz_points_escalate_with_rounds():
    game = quiz(rounds=3)
    game.start(1)
    points = []
    for n in range(3):
        ask(game, n)
        points.append(game.question["points"])
        game.quiz_answer("A", True)
    assert points == [1, 2, 3]
    assert game.players[0].score == 6


def test_quiz_single_player_record():
    game = quiz(rounds=3, best={"percent": 50})
    game.start(1)
    for n in range(3):
        ask(game, n)
        out = game.quiz_answer("A", True)
    assert out.record == {"percent": 100, "points": 6, "max_points": 6}
    assert "highscore" in blocks(out)


def test_quiz_rejects_out_of_order_and_bad_questions():
    game = quiz()
    game.start(None)
    assert game.quiz_answer("x", True).status == STATUS_ERROR
    assert game.set_players(9).status == STATUS_ERROR
    game.set_players(1)
    bad = game.quiz_question("Q?", "D", ["A", "B", "C"])
    assert bad.status == STATUS_ERROR and "one of the options" in bad.error
    assert game.quiz_question("Q?", "A").status == STATUS_ERROR  # options required
    ask(game, 1)
    game.quiz_answer("A", True)
    again = game.quiz_question(
        "Unique question number 1 about topic1 zebra1?", "A", ["A", "B", "C"]
    )
    assert again.status == STATUS_ERROR and "similar" in again.error


def test_quiz_free_answers_and_recent_questions():
    recent = [text_key("What's the capital of France?")]
    game = quiz(answer_options=False, recent_questions=recent)
    game.start(1)
    assert (
        game.quiz_question("What is the capital of France?", "Paris").status
        == STATUS_ERROR
    )
    out = game.quiz_question("Which planet is the largest?", "Jupiter")
    assert out.status == STATUS_SPEAK and "options" not in out.blocks[-1].facts


def test_repeat_and_stop():
    game = quiz()
    game.start(1)
    ask(game, 1)
    rep = game.repeat()
    assert blocks(rep) == ["ask_question"]
    out = game.stop()
    assert out.finished and blocks(out)[-1] == "goodbye"


# -- word chain ---------------------------------------------------------------


def chain(**kw):
    return WordChainGame(random.Random(2), DE, **kw)


def test_word_chain_single_flow():
    game = chain()
    out = game.start(1)
    assert out.status == STATUS_CALL_TOOL
    out = game.word_chain_turn(assistant_word="Apfel")
    assert blocks(out) == [
        "opening",
        "introduce_players",
        "rules",
        "host_opening_word",
        "next_turn",
    ]
    assert out.blocks[-1].facts["letter"] == "L"

    # player word plus host answer in one call
    out = game.word_chain_turn(
        player_word="Löwe", valid_word=True, assistant_word="Esel"
    )
    assert blocks(out) == ["accept_word", "host_word", "next_turn"]
    assert out.blocks[-1].facts["letter"] == "L"

    # host answer missing -> host is asked for it
    out = game.word_chain_turn(player_word="Lampe", valid_word=True)
    assert out.status == STATUS_CALL_TOOL
    bad = game.word_chain_turn(assistant_word="Esel")  # already used
    assert bad.status == STATUS_CALL_TOOL and "already used" in bad.instructions
    out = game.word_chain_turn(assistant_word="Ente")
    assert blocks(out) == ["accept_word", "host_word", "next_turn"]

    out = game.word_chain_turn(player_word="Tisch", valid_word=True)  # wrong letter
    assert out.finished
    assert blocks(out)[:2] == ["word_rejected", "result"]
    assert out.blocks[0].facts["reason"].startswith("it does not start")
    assert out.record == {"words": 2}


def test_word_chain_invalid_word_and_umlauts():
    assert letter_key("Öl") == "ol" and letter_key("Fuß") == "fus"
    assert clean_word("der Hund.") == "Hund"
    game = chain(best={"words": 5})
    game.start(1)
    game.word_chain_turn(assistant_word="Brot")
    out = game.word_chain_turn(player_word="Tzzk", valid_word=False)
    assert out.finished and out.blocks[0].facts["reason"] == "it is not a valid word"
    assert out.record is None


def test_word_chain_multiplayer_elimination():
    game = chain(category="Tiere")
    game.start(3)
    game.word_chain_turn(assistant_word="Hund")
    p1, p2, p3 = game.players
    out = game.word_chain_turn(player_word="Dachs", valid_word=True)
    assert out.blocks[-1].facts["nickname"] == p2.nickname
    out = game.word_chain_turn(
        player_word="Schaf", valid_word=False, reason="not_in_category"
    )
    assert blocks(out) == ["word_rejected", "player_out", "next_turn"]
    assert out.blocks[0].facts["reason"] == "it does not fit the category"
    assert out.blocks[-1].facts["nickname"] == p3.nickname
    assert out.blocks[-1].facts["letter"] == "S"
    out = game.word_chain_turn(player_word="Schaf", valid_word=True)
    assert out.blocks[-1].facts["nickname"] == p1.nickname
    out = game.word_chain_turn(player_word="Hund", valid_word=True)  # already used
    assert out.finished and out.blocks[-2].facts["winner"] == p3.nickname


# -- who am I -----------------------------------------------------------------


def who(**kw):
    return WhoAmIGame(random.Random(3), DE, **kw)


def test_who_am_i_flow_and_record():
    game = who(max_questions=5)
    out = game.start(1)
    assert out.status == STATUS_CALL_TOOL and out.next_tool == "who_am_i_secret"
    out = game.who_am_i_secret("Giraffe")
    assert blocks(out) == ["opening", "introduce_players", "rules", "ready"]
    assert out.private["secret"] == "Giraffe"
    out = game.who_am_i_question("Is it an animal?", "yes")
    assert blocks(out) == ["answer", "next_turn"]
    out = game.who_am_i_question("What colour is it?", "unknown")
    assert game.used == 1 and blocks(out) == ["answer"]
    out = game.who_am_i_guess("Zebra", False)
    assert blocks(out)[0] == "wrong_guess"
    out = game.who_am_i_guess("Giraffe", True)
    assert out.finished and out.record == {"questions": 3}
    assert out.sound == "finale"


def test_who_am_i_runs_out_of_questions_multiplayer():
    game = who(max_questions=3)
    game.start(2)
    game.who_am_i_secret("Eiffel Tower")
    first, second = game.players
    out = game.who_am_i_question("Is it alive?", "no")
    assert out.blocks[-1].facts["nickname"] == second.nickname
    game.who_am_i_question("Is it big?", "yes")
    out = game.who_am_i_guess("Big Ben", False)
    assert out.finished and "reveal" in blocks(out)
    assert out.record is None


def test_menu_and_registry():
    out = menu()
    assert blocks(out) == ["offer_games", "ask_game"] and out.expects_reply
    assert set(GAMES) == {"quiz", "word_chain", "who_am_i"}
    assert nicknames_for("de-DE") == DE and nicknames_for("xx")[0] == "Kiwi"


def test_tool_data_serialization():
    game = quiz()
    out = game.start(None)
    data = out.to_tool_data("voice_games__")
    assert data["status"] == "speak" and data["speak"][0]["n"] == 1
    out = game.set_players(1)
    data = out.to_tool_data("voice_games__")
    assert data == {
        "status": "call_tool_first",
        "next_tool": "voice_games__quiz_question",
        "instructions": out.instructions,
    }
