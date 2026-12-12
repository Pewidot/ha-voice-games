# Voice Games for Home Assistant

Party games for your Home Assistant voice assistant: a **quiz show**, a **word chain** and **who am I?**, hosted by the LLM behind your Assist pipeline, with jingles, background music and nicknames for every player.

> Deutsch: siehe [unten](#deutsch).

## Games

| Game | How it plays |
| --- | --- |
| **Quiz show** | 1–6 players. The assistant asks how many are playing and hands out a nickname to each one, so it can call the right person. Every player gets their own question per round, the questions get harder (and worth more points) round by round, and the show ends with the standings and a winner. |
| **Word chain** | Each word has to start with the last letter of the previous one, no repeats, optionally within a category ("animals"). One player plays against the assistant; with several players the assistant referees and a mistake knocks a player out. |
| **Who am I?** | The assistant thinks of a person, animal or thing. Players take turns asking yes/no questions or guessing – 20 questions in total. |

Start a game by name ("Let's play a quiz", "word chain with two players", "who am I with animals") or just say "I want to play a game" and the assistant offers the games. "Repeat the question" and "stop the game" work at any time.

## How it works

The integration adds tools to the **Assist API** of your conversation agents. The game flow is not left to the model:

- **The integration owns the show.** Every tool result contains the moderation steps to speak next, in a fixed order (opening, player count, nicknames, rules, round, question, reveal, standings, final, goodbye …), plus the state: whose turn it is, scores, rounds, used words, records.
- **The LLM is the host.** It phrases every step freely and differently each time, writes the quiz questions, picks words and secrets, and judges the answers – so "Lima", "it's Lima" or a misheard "Lina" can all be right, and word validity is judged with real language understanding instead of string matching.
- **Sounds** (intro, round, question, right, wrong, final, applause, outro) play on the speaker of the satellite you are talking to, right before the spoken reply. A quiet music loop plays while the players think and answer, and pauses while the assistant speaks. All sounds are synthesized from scratch by [`tools/make_sounds.py`](tools/make_sounds.py).
- **The microphone stays open** while a game waits for an answer. Home Assistant itself only keeps listening when the reply ends with a question mark, which models sometimes forget (for example when they read the answer options after the question); during a game the integration decides from the game state instead.
- **Records** (best quiz score, longest word chain, fewest questions in who am I) and recently asked quiz questions are stored, so questions do not repeat across games.

## Requirements

- Home Assistant **2026.10** or newer.
- A conversation agent backed by an LLM that supports tool calling (OpenAI, Anthropic, Gemini, Ollama, OpenRouter, …) with **Assist** enabled under "Control Home Assistant".
- For sounds: a voice satellite with its own media player (e.g. ESPHome based satellites), or any media player you pick in the options.
- Recommended: satellites that support continued conversation, so the microphone reopens after a question.

## Installation

### HACS

1. HACS → ⋮ → *Custom repositories* → add `https://github.com/Pewidot/ha-voice-games` as *Integration*.
2. Install **Voice Games** and restart Home Assistant.
3. *Settings → Devices & services → Add integration → Voice Games*.

### Manual

Copy `custom_components/voice_games` into your `config/custom_components` folder, restart Home Assistant and add the integration.

No further setup is needed: the game tools appear in the Assist API of every LLM agent automatically.

## Options

| Option | Default | |
| --- | --- | --- |
| Sound effects | on | Jingles on the satellite's speaker. |
| Background music | on | Quiet loop while the players think and answer. It pauses while the assistant thinks and speaks (needs the satellite's own `assist_satellite` entity). Turn it off if it disturbs speech recognition. |
| Speaker for sounds | empty | Empty = the media player of the satellite you talk to. |
| Quiz rounds | 3 | Questions per player. Players can also ask for a number of rounds. |
| Questions in who am I | 20 | |

## Tips

- If players ask for "no answer options", the quiz switches to free answers.
- Games are tracked per satellite, so two rooms can play different games at the same time.
- Smaller local models work, but follow the moderation steps more reliably with a short, clear system prompt of your own.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-test.txt
pytest
python tools/make_sounds.py   # regenerate the sounds (needs numpy and ffmpeg)
```

The game logic lives in `custom_components/voice_games/engine` and has no Home Assistant imports.

---

## Deutsch

Sprachspiele für den Home-Assistant-Sprachassistenten: **Quizshow**, **Wortkette** und **Wer bin ich?** – moderiert vom LLM deiner Assist-Pipeline, mit Jingles, Hintergrundmusik und Spitznamen für alle Spieler.

- **Quizshow:** 1–6 Spieler. Der Assistent fragt nach der Spielerzahl und vergibt Spitznamen, damit er reihum die richtige Person fragt. Jede Runde bekommt jeder eine eigene Frage, die Fragen werden schwerer und bringen mehr Punkte, am Ende gibt es Rangliste und Sieger.
- **Wortkette:** Jedes Wort beginnt mit dem letzten Buchstaben des vorigen, keine Wiederholungen, optional mit Kategorie. Allein gegen den Assistenten oder mit mehreren – wer einen Fehler macht, fliegt raus.
- **Wer bin ich?:** Der Assistent denkt sich etwas aus, ihr fragt reihum mit Ja/Nein-Fragen oder ratet.

Starten mit dem Spielnamen („Lass uns ein Quiz spielen“, „Wortkette zu zweit“) oder einfach „Ich möchte ein Spiel spielen“. „Wiederhol die Frage“ und „Spiel beenden“ gehen jederzeit.

Die Integration gibt den Ablauf vor (Reihenfolge der Moderationsschritte, Spielstand, Reihenfolge der Spieler), das LLM formuliert frei, denkt sich die Fragen aus und bewertet die Antworten. Wartet ein Spiel auf eine Antwort, bleibt das Mikrofon offen, auch wenn das LLM seine Antwort nicht mit einem Fragezeichen beendet. Voraussetzungen: Home Assistant 2026.10+, ein LLM-Konversationsagent mit aktiviertem „Assist“. Installation über HACS (benutzerdefiniertes Repository) oder manuell, danach Integration „Voice Games“ hinzufügen – weitere Einrichtung ist nicht nötig.

## License

MIT – code and sounds.
