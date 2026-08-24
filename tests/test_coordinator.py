"""Tests for TodoistFastCoordinator."""
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from custom_components.todoist_fast.coordinator import (
    TodoistFastCoordinator,
    TodoistFastTask,
)


class _FakeProject:
    def __init__(self, id, name):
        self.id = id
        self.name = name


class _FakeDue:
    def __init__(self, date):
        self.date = date


class _FakeTask:
    def __init__(self, id, content, project_id, completed_at=None, description="", due=None):
        self.id = id
        self.content = content
        self.project_id = project_id
        self.completed_at = completed_at
        self.description = description
        self.due = due


async def _one_page(items):
    """Simulate the SDK's paginated async generator with a single page."""
    yield items


def _make_api(projects, tasks):
    # get_projects()/get_tasks() are coroutine functions that resolve to an
    # async iterator (AsyncIterator[list[...]]) — the real SDK contract is
    # `async for page in await api.get_projects():`, not iterating the call
    # result directly. AsyncMock + side_effect makes each call produce a
    # fresh async generator, matching that shape (and avoiding exhaustion
    # if a test calls it more than once).
    api = MagicMock()
    api.get_projects = AsyncMock(side_effect=lambda *a, **k: _one_page(projects))
    api.get_tasks = AsyncMock(side_effect=lambda *a, **k: _one_page(tasks))
    return api


@pytest.mark.asyncio
async def test_update_data_groups_tasks_by_project(hass):
    api = _make_api(
        projects=[_FakeProject("p1", "Inbox")],
        tasks=[_FakeTask("t1", "Buy milk", "p1", completed_at=None)],
    )
    coordinator = TodoistFastCoordinator(hass, api)

    data = await coordinator._async_update_data()

    assert coordinator.projects == {"p1": "Inbox"}
    assert data["p1"] == [
        TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")
    ]


@pytest.mark.asyncio
async def test_update_data_derives_checked_from_completed_at(hass):
    """checked must come from completed_at, not a nonexistent `checked` attr."""
    api = _make_api(
        projects=[_FakeProject("p1", "Inbox")],
        tasks=[_FakeTask("t1", "Buy milk", "p1", completed_at="2026-08-20T10:00:00Z")],
    )
    coordinator = TodoistFastCoordinator(hass, api)

    data = await coordinator._async_update_data()

    assert data["p1"][0].checked is True


@pytest.mark.asyncio
async def test_update_data_raises_update_failed_on_http_error(hass):
    from homeassistant.helpers.update_coordinator import UpdateFailed

    api = MagicMock()
    request = httpx.Request("GET", "https://api.todoist.com/rest/v2/projects")
    response = httpx.Response(500, request=request)
    api.get_projects = MagicMock(
        side_effect=httpx.HTTPStatusError("server error", request=request, response=response)
    )
    coordinator = TodoistFastCoordinator(hass, api)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


@pytest.mark.asyncio
async def test_update_data_raises_config_entry_auth_failed_on_401(hass):
    from homeassistant.exceptions import ConfigEntryAuthFailed

    api = MagicMock()
    request = httpx.Request("GET", "https://api.todoist.com/rest/v2/projects")
    response = httpx.Response(401, request=request)
    api.get_projects = MagicMock(
        side_effect=httpx.HTTPStatusError("unauthorized", request=request, response=response)
    )
    coordinator = TodoistFastCoordinator(hass, api)

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()


@pytest.mark.asyncio
async def test_update_data_raises_update_failed_on_network_error(hass):
    """A connection error (not an HTTP status error) must still surface as UpdateFailed."""
    from homeassistant.helpers.update_coordinator import UpdateFailed

    api = MagicMock()
    api.get_projects = MagicMock(side_effect=httpx.ConnectError("connection failed"))
    coordinator = TodoistFastCoordinator(hass, api)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


def test_optimistic_apply_mutates_and_snapshots(hass):
    api = MagicMock()
    coordinator = TodoistFastCoordinator(hass, api)
    coordinator.data = {"p1": [TodoistFastTask(id="t1", content="a", checked=False, project_id="p1")]}

    def mark_done(data):
        data["p1"][0] = TodoistFastTask(id="t1", content="a", checked=True, project_id="p1")

    snapshot = coordinator.optimistic_apply(mark_done)

    assert coordinator.data["p1"][0].checked is True
    assert snapshot["p1"][0].checked is False


def test_rollback_restores_snapshot(hass):
    api = MagicMock()
    coordinator = TodoistFastCoordinator(hass, api)
    coordinator.data = {"p1": [TodoistFastTask(id="t1", content="a", checked=False, project_id="p1")]}
    snapshot = coordinator.optimistic_apply(
        lambda data: data["p1"].append(
            TodoistFastTask(id="t2", content="b", checked=False, project_id="p1")
        )
    )

    coordinator.rollback(snapshot)

    assert len(coordinator.data["p1"]) == 1
