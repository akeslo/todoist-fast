"""Tests for the todoist_fast config flow."""
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from homeassistant import config_entries

from custom_components.todoist_fast.const import CONF_API_TOKEN, DOMAIN


async def _one_page(items):
    yield items


@pytest.mark.asyncio
async def test_valid_token_creates_entry(hass):
    fake_api = MagicMock()
    fake_api.get_projects = AsyncMock(side_effect=lambda *a, **k: _one_page([]))

    with patch(
        "custom_components.todoist_fast.config_flow.TodoistAPIAsync",
        return_value=fake_api,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_TOKEN: "good-token"}
        )

    assert result["type"] == "create_entry"
    assert result["data"][CONF_API_TOKEN] == "good-token"


@pytest.mark.asyncio
async def test_second_setup_with_different_token_aborts_as_already_configured(hass):
    """Rotating the token via the user flow (not reauth) must not create a
    second config entry — the integration supports one Todoist account, so
    unique_id is fixed rather than derived from the token."""
    fake_api = MagicMock()
    fake_api.get_projects = AsyncMock(side_effect=lambda *a, **k: _one_page([]))

    with patch(
        "custom_components.todoist_fast.config_flow.TodoistAPIAsync",
        return_value=fake_api,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        first = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_TOKEN: "first-token"}
        )
        assert first["type"] == "create_entry"

        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        second = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_TOKEN: "second-token"}
        )

    assert second["type"] == "abort"
    assert second["reason"] == "already_configured"


@pytest.mark.asyncio
async def test_invalid_token_shows_error(hass):
    fake_api = MagicMock()
    request = httpx.Request("GET", "https://api.todoist.com/rest/v2/projects")
    response = httpx.Response(401, request=request)

    async def _raise(*args, **kwargs):
        raise httpx.HTTPStatusError("unauthorized", request=request, response=response)
        yield  # pragma: no cover - unreachable, keeps this an async generator

    fake_api.get_projects = AsyncMock(return_value=_raise())

    with patch(
        "custom_components.todoist_fast.config_flow.TodoistAPIAsync",
        return_value=fake_api,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_TOKEN: "bad-token"}
        )

    assert result["type"] == "form"
    assert result["errors"] == {"base": "invalid_auth"}


@pytest.mark.asyncio
async def test_network_error_shows_cannot_connect(hass):
    """A connection error (not an HTTP status error) must also surface as cannot_connect."""
    fake_api = MagicMock()

    async def _raise(*args, **kwargs):
        raise httpx.ConnectError("connection failed")
        yield  # pragma: no cover - unreachable, keeps this an async generator

    fake_api.get_projects = AsyncMock(return_value=_raise())

    with patch(
        "custom_components.todoist_fast.config_flow.TodoistAPIAsync",
        return_value=fake_api,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_TOKEN: "unreachable-token"}
        )

    assert result["type"] == "form"
    assert result["errors"] == {"base": "cannot_connect"}


@pytest.mark.asyncio
async def test_reauth_flow_updates_entry_with_new_token(hass):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.todoist_fast.const import CONF_API_TOKEN as TOKEN_KEY

    entry = MockConfigEntry(domain=DOMAIN, data={TOKEN_KEY: "old-token"}, unique_id="abc123")
    entry.add_to_hass(hass)

    fake_api = MagicMock()
    fake_api.get_projects = AsyncMock(side_effect=lambda *a, **k: _one_page([]))

    with patch(
        "custom_components.todoist_fast.config_flow.TodoistAPIAsync",
        return_value=fake_api,
    ):
        result = await entry.start_reauth_flow(hass)
        assert result["type"] == "form"
        assert result["step_id"] == "reauth_confirm"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_API_TOKEN: "new-token"}
        )

    assert result["type"] == "abort"
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_TOKEN] == "new-token"
