"""Config flow for the todoist_fast integration."""
from __future__ import annotations

import logging
from typing import Any

import httpx
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from todoist_api_python.api_async import TodoistAPIAsync

from .const import CONF_API_TOKEN, DOMAIN

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema({vol.Required(CONF_API_TOKEN): str})

# The integration supports exactly one Todoist account per HA instance (the
# spec's Global Constraints: config entry stores exactly one token, no
# multi-account support). A fixed unique_id lets reauth swap the token on
# the existing entry regardless of whether the token itself changed — the
# SDK has no account-identity endpoint to key a real unique_id on, and
# deriving one from the token would break on every rotation.
SINGLE_ACCOUNT_UNIQUE_ID = "account"


class TodoistFastConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for todoist_fast."""

    VERSION = 1

    async def _validate_token(
        self, token: str
    ) -> dict[str, str]:
        """Validate a token against the Todoist API. Returns an errors dict."""
        errors: dict[str, str] = {}
        api = TodoistAPIAsync(token)
        try:
            async for _ in await api.get_projects():
                break
        except httpx.HTTPStatusError as err:
            if err.response.status_code == 401:
                errors["base"] = "invalid_auth"
            else:
                _LOGGER.error("Unexpected error validating Todoist token: %s", err)
                errors["base"] = "cannot_connect"
        except httpx.RequestError as err:
            _LOGGER.error("Error connecting to Todoist: %s", err)
            errors["base"] = "cannot_connect"
        return errors

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._validate_token(user_input[CONF_API_TOKEN])
            if not errors:
                await self.async_set_unique_id(SINGLE_ACCOUNT_UNIQUE_ID)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Todoist Fast", data=user_input)

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> FlowResult:
        """Handle reauth triggered by an invalid/revoked token."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._validate_token(user_input[CONF_API_TOKEN])
            if not errors:
                reauth_entry = self._get_reauth_entry()
                return self.async_update_reload_and_abort(
                    reauth_entry, data=user_input
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_USER_SCHEMA,
            errors=errors,
        )
