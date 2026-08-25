"""Tests for TodoistFastListEntity update + delete."""
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from homeassistant.components.todo import TodoItem, TodoItemStatus
from homeassistant.exceptions import HomeAssistantError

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


@pytest.mark.asyncio
async def test_update_todo_item_completes_task(hass):
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")]}
    )
    coordinator.api.complete_task = AsyncMock()
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    await entity.async_update_todo_item(
        TodoItem(uid="t1", summary="Buy milk", status=TodoItemStatus.COMPLETED)
    )

    assert coordinator.data["p1"][0].checked is True
    coordinator.api.complete_task.assert_awaited_once_with("t1")


@pytest.mark.asyncio
async def test_update_todo_item_uncompletes_task(hass):
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=True, project_id="p1")]}
    )
    coordinator.api.uncomplete_task = AsyncMock()
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    await entity.async_update_todo_item(
        TodoItem(uid="t1", summary="Buy milk", status=TodoItemStatus.NEEDS_ACTION)
    )

    assert coordinator.data["p1"][0].checked is False
    coordinator.api.uncomplete_task.assert_awaited_once_with("t1")


@pytest.mark.asyncio
async def test_update_todo_item_rolls_back_on_failure(hass):
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")]}
    )
    request = httpx.Request("POST", "https://api.todoist.com/rest/v2/tasks/t1/close")
    response = httpx.Response(404, request=request)
    coordinator.api.complete_task = AsyncMock(
        side_effect=httpx.HTTPStatusError("not found", request=request, response=response)
    )
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    with pytest.raises(HomeAssistantError):
        await entity.async_update_todo_item(
            TodoItem(uid="t1", summary="Buy milk", status=TodoItemStatus.COMPLETED)
        )

    assert coordinator.data["p1"][0].checked is False


@pytest.mark.asyncio
async def test_update_todo_item_rolls_back_on_network_failure(hass):
    """A connection error (not an HTTP status error) must still roll back."""
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")]}
    )
    coordinator.api.complete_task = AsyncMock(
        side_effect=httpx.ConnectError("connection failed")
    )
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    with pytest.raises(HomeAssistantError):
        await entity.async_update_todo_item(
            TodoItem(uid="t1", summary="Buy milk", status=TodoItemStatus.COMPLETED)
        )

    assert coordinator.data["p1"][0].checked is False


@pytest.mark.asyncio
async def test_update_todo_item_propagates_due_date(hass):
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")]}
    )
    coordinator.api.update_task = AsyncMock()
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    from datetime import date

    new_due = date(2026, 9, 1)
    await entity.async_update_todo_item(
        TodoItem(uid="t1", summary="Buy milk", status=TodoItemStatus.NEEDS_ACTION, due=new_due)
    )

    assert coordinator.data["p1"][0].due_date == new_due
    coordinator.api.update_task.assert_awaited_once_with("t1", due_date=new_due)


@pytest.mark.asyncio
async def test_update_todo_item_propagates_description(hass):
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1", description="old")]}
    )
    coordinator.api.update_task = AsyncMock()
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    await entity.async_update_todo_item(
        TodoItem(
            uid="t1",
            summary="Buy milk",
            status=TodoItemStatus.NEEDS_ACTION,
            description="new description",
        )
    )

    assert coordinator.data["p1"][0].description == "new description"
    coordinator.api.update_task.assert_awaited_once_with(
        "t1", description="new description"
    )


@pytest.mark.asyncio
async def test_update_todo_item_clearing_description_is_not_dropped(hass):
    """An explicit empty-string description must clear the field, not fall back."""
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1", description="old")]}
    )
    coordinator.api.update_task = AsyncMock()
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    await entity.async_update_todo_item(
        TodoItem(
            uid="t1",
            summary="Buy milk",
            status=TodoItemStatus.NEEDS_ACTION,
            description="",
        )
    )

    assert coordinator.data["p1"][0].description == ""
    coordinator.api.update_task.assert_awaited_once_with("t1", description="")


@pytest.mark.asyncio
async def test_update_todo_item_clearing_due_date_is_not_dropped(hass):
    """Removing a due date (item.due becomes None) must clear the field,
    not silently fall back to the prior due date."""
    from datetime import date

    coordinator = _make_coordinator(
        hass,
        {
            "p1": [
                TodoistFastTask(
                    id="t1",
                    content="Buy milk",
                    checked=False,
                    project_id="p1",
                    due_date=date(2026, 9, 1),
                )
            ]
        },
    )
    coordinator.api.update_task = AsyncMock()
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    await entity.async_update_todo_item(
        TodoItem(uid="t1", summary="Buy milk", status=TodoItemStatus.NEEDS_ACTION, due=None)
    )

    assert coordinator.data["p1"][0].due_date is None
    coordinator.api.update_task.assert_awaited_once_with("t1", due_date=None)


@pytest.mark.asyncio
async def test_supported_features_includes_due_date_and_description(hass):
    """The entity must advertise these features or HA's service layer rejects
    any todo.update_item call carrying due_date/description before this
    entity's async_update_todo_item is ever invoked."""
    from homeassistant.components.todo import TodoListEntityFeature

    coordinator = _make_coordinator(hass, {"p1": []})
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    assert entity.supported_features & TodoListEntityFeature.SET_DUE_DATE_ON_ITEM
    assert entity.supported_features & TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM


@pytest.mark.asyncio
async def test_delete_todo_items_removes_locally_then_calls_api(hass):
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")]}
    )
    coordinator.api.delete_task = AsyncMock()
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    await entity.async_delete_todo_items(["t1"])

    assert coordinator.data["p1"] == []
    coordinator.api.delete_task.assert_awaited_once_with("t1")


@pytest.mark.asyncio
async def test_delete_todo_items_rolls_back_on_failure(hass):
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")]}
    )
    request = httpx.Request("DELETE", "https://api.todoist.com/rest/v2/tasks/t1")
    response = httpx.Response(500, request=request)
    coordinator.api.delete_task = AsyncMock(
        side_effect=httpx.HTTPStatusError("server error", request=request, response=response)
    )
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    with pytest.raises(HomeAssistantError):
        await entity.async_delete_todo_items(["t1"])

    assert len(coordinator.data["p1"]) == 1


@pytest.mark.asyncio
async def test_delete_todo_items_rolls_back_on_network_failure(hass):
    """A connection error (not an HTTP status error) must still roll back."""
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")]}
    )
    coordinator.api.delete_task = AsyncMock(
        side_effect=httpx.ConnectError("connection failed")
    )
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")

    with pytest.raises(HomeAssistantError):
        await entity.async_delete_todo_items(["t1"])

    assert len(coordinator.data["p1"]) == 1


def _wire_platform(*entities):
    """Fake the entity_platform lookup async_move_task relies on to resolve
    target_entity_id -> the destination TodoistFastListEntity."""
    platform = MagicMock()
    platform.entities = {f"todo.{e._attr_name.lower()}": e for e in entities}
    for e in entities:
        e.platform = platform
    return platform


@pytest.mark.asyncio
async def test_move_task_moves_between_projects_then_calls_api(hass):
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")], "p2": []}
    )
    coordinator.api.move_task = AsyncMock()
    source = TodoistFastListEntity(coordinator, "p1", "Inbox")
    target = TodoistFastListEntity(coordinator, "p2", "Work")
    _wire_platform(source, target)

    await source.async_move_task("t1", "todo.work")

    assert coordinator.data["p1"] == []
    assert len(coordinator.data["p2"]) == 1
    moved = coordinator.data["p2"][0]
    assert moved.id == "t1"
    assert moved.content == "Buy milk"
    assert moved.project_id == "p2"
    coordinator.api.move_task.assert_awaited_once_with("t1", project_id="p2")


@pytest.mark.asyncio
async def test_move_task_same_target_is_a_noop(hass):
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")]}
    )
    coordinator.api.move_task = AsyncMock()
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")
    _wire_platform(entity)

    await entity.async_move_task("t1", "todo.inbox")

    assert len(coordinator.data["p1"]) == 1
    coordinator.api.move_task.assert_not_awaited()


@pytest.mark.asyncio
async def test_move_task_unknown_target_entity_raises(hass):
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")]}
    )
    entity = TodoistFastListEntity(coordinator, "p1", "Inbox")
    _wire_platform(entity)

    with pytest.raises(HomeAssistantError):
        await entity.async_move_task("t1", "todo.nonexistent")

    assert len(coordinator.data["p1"]) == 1


@pytest.mark.asyncio
async def test_move_task_rolls_back_on_failure(hass):
    coordinator = _make_coordinator(
        hass, {"p1": [TodoistFastTask(id="t1", content="Buy milk", checked=False, project_id="p1")], "p2": []}
    )
    request = httpx.Request("POST", "https://api.todoist.com/rest/v2/tasks/t1/move")
    response = httpx.Response(500, request=request)
    coordinator.api.move_task = AsyncMock(
        side_effect=httpx.HTTPStatusError("server error", request=request, response=response)
    )
    source = TodoistFastListEntity(coordinator, "p1", "Inbox")
    target = TodoistFastListEntity(coordinator, "p2", "Work")
    _wire_platform(source, target)

    with pytest.raises(HomeAssistantError):
        await source.async_move_task("t1", "todo.work")

    assert len(coordinator.data["p1"]) == 1
    assert coordinator.data["p2"] == []
