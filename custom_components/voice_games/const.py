"""Constants of Voice Games."""

from __future__ import annotations

DOMAIN = "voice_games"
TOOL_PREFIX = f"{DOMAIN}__"

SOUND_URL = f"/{DOMAIN}/sounds"

CONF_SOUND_EFFECTS = "sound_effects"
CONF_BACKGROUND_MUSIC = "background_music"
CONF_MEDIA_PLAYER = "media_player"
CONF_QUIZ_ROUNDS = "quiz_rounds"
CONF_WHO_AM_I_QUESTIONS = "who_am_i_questions"

DEFAULT_SOUND_EFFECTS = True
DEFAULT_BACKGROUND_MUSIC = True
DEFAULT_QUIZ_ROUNDS = 3
DEFAULT_WHO_AM_I_QUESTIONS = 20

# A game nobody touched for this long is dropped (and its music stopped).
SESSION_TIMEOUT = 20 * 60
# Length of sounds/music_loop.mp3 in seconds; the loop is restarted after it.
MUSIC_LOOP_SECONDS = 64.0

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 1
RECENT_QUESTIONS = 300
