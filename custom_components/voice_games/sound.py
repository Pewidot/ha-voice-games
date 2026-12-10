"""Sound effects and background music on the speaker of the voice satellite."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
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
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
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


class SoundPlayer:
    """Plays jingles and loops the background music."""

    def __init__(self, hass: HomeAssistant, options: Mapping[str, Any]) -> None:
        """Init."""
        self.hass = hass
        self.options = options
        self._music: dict[str, tuple[str, Callable[[], None] | None]] = {}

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
            self._start_music(key, target)

    @callback
    def _start_music(self, key: str, target: str) -> None:
        self._cancel(key)

        @callback
        def _loop(_now: Any = None) -> None:
            self.hass.async_create_task(self._play(target, MUSIC, announce=False))
            unsub = async_call_later(self.hass, MUSIC_LOOP_SECONDS, _loop)
            self._music[key] = (target, unsub)

        self._music[key] = (target, None)
        _loop()

    @callback
    def _cancel(self, key: str) -> str | None:
        target, unsub = self._music.pop(key, (None, None))
        if unsub:
            unsub()
        return target

    async def async_stop_music(self, key: str) -> None:
        """Stop the music of a session, if it was started by us."""
        if target := self._cancel(key):
            await self._stop(target)

    async def async_shutdown(self) -> None:
        """Stop everything."""
        for key in list(self._music):
            await self.async_stop_music(key)
