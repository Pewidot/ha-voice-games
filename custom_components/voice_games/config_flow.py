"""Config flow of Voice Games."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_BACKGROUND_MUSIC,
    CONF_MEDIA_PLAYER,
    CONF_QUIZ_ROUNDS,
    CONF_SOUND_EFFECTS,
    CONF_WHO_AM_I_QUESTIONS,
    DEFAULT_BACKGROUND_MUSIC,
    DEFAULT_QUIZ_ROUNDS,
    DEFAULT_SOUND_EFFECTS,
    DEFAULT_WHO_AM_I_QUESTIONS,
    DOMAIN,
)


class VoiceGamesConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up Voice Games."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Single step: nothing to configure."""
        if user_input is not None:
            return self.async_create_entry(title="Voice Games", data={})
        return self.async_show_form(step_id="user")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Options."""
        return VoiceGamesOptionsFlow()


class VoiceGamesOptionsFlow(OptionsFlow):
    """Sound and game options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        schema: dict[Any, Any] = {
            probatio.Required(
                CONF_SOUND_EFFECTS,
                default=options.get(CONF_SOUND_EFFECTS, DEFAULT_SOUND_EFFECTS),
            ): selector.BooleanSelector(),
            probatio.Required(
                CONF_BACKGROUND_MUSIC,
                default=options.get(CONF_BACKGROUND_MUSIC, DEFAULT_BACKGROUND_MUSIC),
            ): selector.BooleanSelector(),
            probatio.Optional(
                CONF_MEDIA_PLAYER,
                description={"suggested_value": options.get(CONF_MEDIA_PLAYER)},
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="media_player")
            ),
            probatio.Required(
                CONF_QUIZ_ROUNDS,
                default=options.get(CONF_QUIZ_ROUNDS, DEFAULT_QUIZ_ROUNDS),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1, max=10, mode=selector.NumberSelectorMode.BOX
                )
            ),
            probatio.Required(
                CONF_WHO_AM_I_QUESTIONS,
                default=options.get(
                    CONF_WHO_AM_I_QUESTIONS, DEFAULT_WHO_AM_I_QUESTIONS
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=5, max=40, mode=selector.NumberSelectorMode.BOX
                )
            ),
        }
        return self.async_show_form(step_id="init", data_schema=probatio.Schema(schema))
