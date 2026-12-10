"""Voice Games: quiz show, word chain and who am I for Assist."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import follow_up
from .const import DOMAIN, SOUND_URL
from .manager import VoiceGamesManager

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type VoiceGamesConfigEntry = ConfigEntry[VoiceGamesManager]

_STATIC_REGISTERED = f"{DOMAIN}_static"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the sound files (once per Home Assistant run)."""
    if not hass.data.get(_STATIC_REGISTERED):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(SOUND_URL, str(Path(__file__).parent / "sounds"), True)]
        )
        hass.data[_STATIC_REGISTERED] = True
    return True


async def async_setup_entry(hass: HomeAssistant, entry: VoiceGamesConfigEntry) -> bool:
    """Set up Voice Games."""
    manager = VoiceGamesManager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager
    hass.data[DOMAIN] = manager
    follow_up.install()
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(
    hass: HomeAssistant, entry: VoiceGamesConfigEntry
) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: VoiceGamesConfigEntry) -> bool:
    """Unload Voice Games."""
    follow_up.uninstall()
    await entry.runtime_data.async_shutdown()
    hass.data.pop(DOMAIN, None)
    return True
