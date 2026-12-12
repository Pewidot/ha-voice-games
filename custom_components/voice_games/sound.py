"""Sound effects and background music on the speaker of the voice satellite."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
from typing import Any

from homeassistant.components.media_player import (
    ATTR_MEDIA_ANNOUNCE,
    ATTR_MEDIA_CONTENT_ID,
    ATTR_MEDIA_CONTENT_TYPE,
    SERVICE_PLAY_MEDIA,
    MediaPlayerEntityFeature,
    MediaType,
)
from homeassistant.components.media_player import (
    DOMAIN as MEDIA_PLAYER_DOMAIN,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    SERVICE_MEDIA_STOP,
)
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
)
from homeassistant.helpers.network import NoURLAvailableError, get_url

from .const import (
    CONF_BACKGROUND_MUSIC,
    CONF_MEDIA_PLAYER,
    CONF_SOUND_EFFECTS,
    DEFAULT_BACKGROUND_MUSIC,
    DEFAULT_SOUND_EFFECTS,
    MUSIC_LOOP_SECONDS,
    SOUND_URL,
)

_LOGGER = logging.getLogger(__name__)

MUSIC = "music_loop"
SATELLITE_DOMAIN = "assist_satellite"
# While the satellite thinks or speaks, the music pauses: speakers that do not
# duck media would otherwise play it at full level under the reply.
BUSY_STATES = ("processing", "responding")
FREE_STATES = ("idle", "listening")


@dataclass
class _Music:
    """Background music of one game session."""

    target: str
    satellite: str | None
    playing: bool = False
    unsub_loop: Callable[[], None] | None = None
    unsub_state: Callable[[], None] | None = None


class SoundPlayer:
    """Plays jingles and loops the background music."""

    def __init__(self, hass: HomeAssistant, options: Mapping[str, Any]) -> None:
        """Init."""
        self.hass = hass
        self.options = options
        self._music: dict[str, _Music] = {}

    @property
    def effects(self) -> bool:
        """Sound effects enabled."""
        return self.options.get(CONF_SOUND_EFFECTS, DEFAULT_SOUND_EFFECTS)

    @property
    def music(self) -> bool:
        """Background music enabled."""
        return self.options.get(CONF_BACKGROUND_MUSIC, DEFAULT_BACKGROUND_MUSIC)

    @callback
    def target(self, device_id: str | None) -> str | None:
        """Media player to use: the configured one, else the satellite's own."""
        if configured := self.options.get(CONF_MEDIA_PLAYER):
            return configured
        if not device_id:
            return None
        registry = er.async_get(self.hass)
        for entry in er.async_entries_for_device(registry, device_id):
            if entry.domain == MEDIA_PLAYER_DOMAIN and not entry.disabled_by:
                return entry.entity_id
        return None

    @callback
    def satellite(self, device_id: str | None) -> str | None:
        """The voice satellite entity of the device the players talk to."""
        if not device_id:
            return None
        registry = er.async_get(self.hass)
        for entry in er.async_entries_for_device(registry, device_id):
            if entry.domain == SATELLITE_DOMAIN and not entry.disabled_by:
                return entry.entity_id
        return None

    def _url(self, name: str) -> str:
        path = f"{SOUND_URL}/{name}.mp3"
        try:
            return get_url(self.hass, allow_cloud=False, prefer_external=False) + path
        except NoURLAvailableError:
            return path

    def _supports(self, entity_id: str, feature: MediaPlayerEntityFeature) -> bool:
        state = self.hass.states.get(entity_id)
        if state is None:
            return False
        return bool(state.attributes.get(ATTR_SUPPORTED_FEATURES, 0) & feature)

    async def _play(self, entity_id: str, name: str, announce: bool) -> None:
        data: dict[str, Any] = {
            ATTR_ENTITY_ID: entity_id,
            ATTR_MEDIA_CONTENT_ID: self._url(name),
            ATTR_MEDIA_CONTENT_TYPE: MediaType.MUSIC,
        }
        if announce and self._supports(
            entity_id, MediaPlayerEntityFeature.MEDIA_ANNOUNCE
        ):
            data[ATTR_MEDIA_ANNOUNCE] = True
        try:
            await self.hass.services.async_call(
                MEDIA_PLAYER_DOMAIN, SERVICE_PLAY_MEDIA, data, blocking=True
            )
        except Exception:  # noqa: BLE001 - a missing sound must never break a game
            _LOGGER.warning("Could not play %s on %s", name, entity_id, exc_info=True)

    async def _stop(self, entity_id: str) -> None:
        if not self._supports(entity_id, MediaPlayerEntityFeature.STOP):
            return
        try:
            await self.hass.services.async_call(
                MEDIA_PLAYER_DOMAIN,
                SERVICE_MEDIA_STOP,
                {ATTR_ENTITY_ID: entity_id},
                blocking=True,
            )
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not stop music on %s", entity_id, exc_info=True)

    async def async_apply(
        self, key: str, device_id: str | None, sound: str | None, music: str | None
    ) -> None:
        """Apply the sound and music changes of one move, in a sensible order."""
        if music == "stop":
            await self.async_stop_music(key)
        target = self.target(device_id)
        if target is None:
            return
        if sound and self.effects:
            await self._play(target, sound, announce=True)
        if music == "start" and self.music:
            self._start_music(key, target, self.satellite(device_id))

    @callback
    def _start_music(self, key: str, target: str, satellite: str | None) -> None:
        if old := self._cancel(key):
            if old.playing and old.target != target:
                self.hass.async_create_task(self._stop(old.target))
        session = _Music(target, satellite)
        self._music[key] = session
        if satellite:
            session.unsub_state = async_track_state_change_event(
                self.hass, [satellite], partial(self._satellite_changed, key)
            )
            state = self.hass.states.get(satellite)
            if state is not None and state.state in BUSY_STATES:
                return  # starts once the satellite has finished its reply
        self._resume(key)

    @callback
    def _resume(self, key: str, _now: Any = None) -> None:
        """Play the loop and restart it when it ends."""
        if (session := self._music.get(key)) is None:
            return
        if session.unsub_loop:
            session.unsub_loop()
        session.playing = True
        self.hass.async_create_task(self._play(session.target, MUSIC, announce=False))
        session.unsub_loop = async_call_later(
            self.hass, MUSIC_LOOP_SECONDS, partial(self._resume, key)
        )

    @callback
    def _pause(self, key: str) -> None:
        if (session := self._music.get(key)) is None or not session.playing:
            return
        session.playing = False
        if session.unsub_loop:
            session.unsub_loop()
            session.unsub_loop = None
        self.hass.async_create_task(self._stop(session.target))

    @callback
    def _satellite_changed(self, key: str, event: Event[EventStateChangedData]) -> None:
        if (session := self._music.get(key)) is None:
            return
        new_state = event.data["new_state"]
        state = new_state.state if new_state else None
        if state in BUSY_STATES:
            self._pause(key)
        elif state in FREE_STATES and not session.playing:
            self._resume(key)

    @callback
    def _cancel(self, key: str) -> _Music | None:
        session = self._music.pop(key, None)
        if session is None:
            return None
        for unsub in (session.unsub_loop, session.unsub_state):
            if unsub:
                unsub()
        return session

    async def async_stop_music(self, key: str) -> None:
        """Stop the music of a session, if it is playing."""
        if (session := self._cancel(key)) and session.playing:
            await self._stop(session.target)

    async def async_shutdown(self) -> None:
        """Stop everything."""
        for key in list(self._music):
            await self.async_stop_music(key)
