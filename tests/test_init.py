"""Tests for todoist_fast integration setup."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.todoist_fast.const import CONF_API_TOKEN, DOMAIN


async def _one_page(items):
    yield items


@pytest.mark.asyncio
async def test_setup_entry_stores_coordinator(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_API_TOKEN: "tok"})
    entry.add_to_hass(hass)

    fake_api = MagicMock()
    fake_api.get_projects = AsyncMock(side_effect=lambda *a, **k: _one_page([]))
    fake_api.get_tasks = AsyncMock(side_effect=lambda *a, **k: _one_page([]))

    with patch(
        "custom_components.todoist_fast.TodoistAPIAsync", return_value=fake_api
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.entry_id in hass.data[DOMAIN]


@pytest.mark.asyncio
async def test_unload_entry_removes_coordinator(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_API_TOKEN: "tok"})
    entry.add_to_hass(hass)
    fake_api = MagicMock()
    fake_api.get_projects = AsyncMock(side_effect=lambda *a, **k: _one_page([]))
    fake_api.get_tasks = AsyncMock(side_effect=lambda *a, **k: _one_page([]))

    with patch(
        "custom_components.todoist_fast.TodoistAPIAsync", return_value=fake_api
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.entry_id not in hass.data.get(DOMAIN, {})
