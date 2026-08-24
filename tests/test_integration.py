"""End-to-end wiring test: config entry -> coordinator -> platform -> entity -> service call."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.todoist_fast.const import CONF_API_TOKEN, DOMAIN


class _FakeProject:
    def __init__(self, id, name):
        self.id = id
        self.name = name


class _FakeTask:
    def __init__(self, id, content, project_id, completed_at=None, description="", due=None):
        self.id = id
        self.content = content
        self.project_id = project_id
        self.completed_at = completed_at
        self.description = description
        self.due = due


async def _one_page(items):
    yield items


@pytest.mark.asyncio
async def test_full_setup_and_service_call_completes_task(hass):
    """Setting up a config entry produces a working todo entity that responds
    to a real HA todo.update_item service call, and the write reaches the API.
    """
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_API_TOKEN: "tok"})
    entry.add_to_hass(hass)

    fake_api = MagicMock()
    fake_api.get_projects = AsyncMock(
        side_effect=lambda *a, **k: _one_page([_FakeProject("p1", "Inbox")])
    )
    fake_api.get_tasks = AsyncMock(
        side_effect=lambda *a, **k: _one_page(
            [_FakeTask("t1", "Buy milk", "p1", completed_at=None)]
        )
    )
    fake_api.complete_task = AsyncMock()

    with patch(
        "custom_components.todoist_fast.TodoistAPIAsync", return_value=fake_api
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    state = hass.states.get("todo.inbox")
    assert state is not None
    assert state.state == "1"  # one needs_action item

    await hass.services.async_call(
        "todo",
        "update_item",
        {"entity_id": "todo.inbox", "item": "t1", "status": "completed"},
        blocking=True,
    )
    await hass.async_block_till_done()

    fake_api.complete_task.assert_awaited_once_with("t1")

    state = hass.states.get("todo.inbox")
    assert state.state == "0"  # no more needs_action items


@pytest.mark.asyncio
async def test_service_call_can_set_due_date(hass):
    """todo.update_item with a due_date must reach the entity, not be
    rejected by HA's supported_features validation before this integration
    ever sees the call."""
    from datetime import date

    entry = MockConfigEntry(domain=DOMAIN, data={CONF_API_TOKEN: "tok"})
    entry.add_to_hass(hass)

    fake_api = MagicMock()
    fake_api.get_projects = AsyncMock(
        side_effect=lambda *a, **k: _one_page([_FakeProject("p1", "Inbox")])
    )
    fake_api.get_tasks = AsyncMock(
        side_effect=lambda *a, **k: _one_page(
            [_FakeTask("t1", "Buy milk", "p1", completed_at=None)]
        )
    )
    fake_api.update_task = AsyncMock()

    with patch(
        "custom_components.todoist_fast.TodoistAPIAsync", return_value=fake_api
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    await hass.services.async_call(
        "todo",
        "update_item",
        {
            "entity_id": "todo.inbox",
            "item": "t1",
            "due_date": date(2026, 9, 1),
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    fake_api.update_task.assert_awaited_once_with("t1", due_date=date(2026, 9, 1))


def test_sdk_pagination_methods_are_coroutines_not_async_generators():
    """Regression guard: get_projects()/get_tasks() are coroutine functions
    that resolve to an async iterator — every mock in this suite fakes that
    exact shape (AsyncMock + a fresh async generator per call), and every
    call site in the integration must `await` before `async for`. This test
    fails loudly if a future SDK upgrade flips the shape back, instead of
    the whole suite silently mocking around a live TypeError (as happened
    here: it worked against every mock and crashed the moment it ran
    against the real installed package on a live HA instance)."""
    import inspect

    from todoist_api_python.api_async import TodoistAPIAsync

    for name in ("get_projects", "get_tasks"):
        fn = getattr(TodoistAPIAsync, name)
        assert inspect.iscoroutinefunction(fn), (
            f"{name} is no longer a coroutine function — coordinator.py and "
            "config_flow.py's `await api.{name}()` calls need updating"
        )
        assert not inspect.isasyncgenfunction(fn), (
            f"{name} became an async generator function — drop the `await` "
            "before `async for` in coordinator.py and config_flow.py"
        )
