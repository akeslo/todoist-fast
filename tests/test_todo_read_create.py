"""Tests for TodoistFastListEntity read + create."""
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from homeassistant.components.todo import TodoItem, TodoItemStatus

from custom_components.todoist_fast.coordinator import (
    TodoistFastCoordinator,
    TodoistFastTask,
)
from custom_components.todoist_fast.todo import TodoistFastListEntity


def _make_coordinator(hass, data):
    api = MagicMock()
    coordinator = TodoistFastCoordinator(hass, api)
    coordinator.projects = {"p1": "Inbox"}
    coordinator.data = data
    return coordinator


def test_todo_items_reflects_coordinator_data(hass):
    coordinator = _make_coordinator(
        hass,
        {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")]},
    )
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    items = entity.todo_items

    assert len(items) == 1
    assert items[0].uid == "t1"
    assert items[0].summary == "Buy milk"
    assert items[0].status == TodoItemStatus.NEEDS_ACTION


@pytest.mark.asyncio
async def test_create_todo_item_is_optimistic_then_calls_api(hass):
    coordinator = _make_coordinator(hass, {"p1": []})
    coordinator.api.add_task = AsyncMock()
    coordinator.async_request_refresh = AsyncMock()
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    await entity.async_create_todo_item(TodoItem(summary="Buy milk", status=TodoItemStatus.NEEDS_ACTION))

    assert len(coordinator.data["p1"]) == 1
    assert coordinator.data["p1"][0].content == "Buy milk"
    coordinator.api.add_task.assert_awaited_once_with("Buy milk", project_id="p1")


@pytest.mark.asyncio
async def test_create_todo_item_rolls_back_on_api_failure(hass):
    from homeassistant.exceptions import HomeAssistantError

    coordinator = _make_coordinator(hass, {"p1": []})
    request = httpx.Request("POST", "https://api.todoist.com/rest/v2/tasks")
    response = httpx.Response(429, request=request)
    coordinator.api.add_task = AsyncMock(
        side_effect=httpx.HTTPStatusError("rate limited", request=request, response=response)
    )
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    with pytest.raises(HomeAssistantError):
        await entity.async_create_todo_item(
            TodoItem(summary="Buy milk", status=TodoItemStatus.NEEDS_ACTION)
        )

    assert coordinator.data["p1"] == []


@pytest.mark.asyncio
async def test_create_todo_item_rolls_back_on_network_failure(hass):
    """A connection error (not an HTTP status error) must still roll back."""
    from homeassistant.exceptions import HomeAssistantError

    coordinator = _make_coordinator(hass, {"p1": []})
    coordinator.api.add_task = AsyncMock(
        side_effect=httpx.ConnectError("connection failed")
    )
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    with pytest.raises(HomeAssistantError):
        await entity.async_create_todo_item(
            TodoItem(summary="Buy milk", status=TodoItemStatus.NEEDS_ACTION)
        )

    assert coordinator.data["p1"] == []
