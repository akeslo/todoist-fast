"""Todo platform for the todoist_fast integration."""
from __future__ import annotations

import logging

import httpx
import voluptuous as vol
from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TodoistFastCoordinator, TodoistFastTask

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up one todo entity per Todoist project.

    Projects created in Todoist after this entry was set up require
    reloading the integration to appear — there is no dynamic add.
    """
    coordinator: TodoistFastCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TodoistFastListEntity(coordinator, project_id, name)
        for project_id, name in coordinator.projects.items()
    )

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        "move_task",
        {
            vol.Required("item"): cv.string,
            vol.Required("target_entity_id"): cv.entity_id,
        },
        "async_move_task",
    )


class TodoistFastListEntity(CoordinatorEntity[TodoistFastCoordinator], TodoListEntity):
    """A Todoist project rendered as an HA todo list, with optimistic writes."""

    _attr_has_entity_name = True
    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.SET_DUE_DATE_ON_ITEM
        | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM
    )

    def __init__(
        self, coordinator: TodoistFastCoordinator, project_id: str, name: str
    ) -> None:
        super().__init__(coordinator)
        self._project_id = project_id
        self._attr_name = name
        self._attr_unique_id = f"{DOMAIN}_{project_id}"

    @property
    def todo_items(self) -> list[TodoItem]:
        tasks = self.coordinator.data.get(self._project_id, [])
        return [
            TodoItem(
                uid=task.id,
                summary=task.content,
                status=TodoItemStatus.COMPLETED
                if task.checked
                else TodoItemStatus.NEEDS_ACTION,
                due=task.due_date,
                description=task.description or None,
            )
            for task in tasks
        ]

    async def async_create_todo_item(self, item: TodoItem) -> None:
        pending_id = f"_pending_{item.summary}"

        def mutate(data: dict[str, list[TodoistFastTask]]) -> None:
            data.setdefault(self._project_id, []).append(
                TodoistFastTask(
                    id=pending_id,
                    content=item.summary,
                    checked=False,
                    project_id=self._project_id,
                )
            )

        snapshot = self.coordinator.optimistic_apply(mutate)
        try:
            await self.coordinator.api.add_task(item.summary, project_id=self._project_id)
        except httpx.HTTPError as err:
            self.coordinator.rollback(snapshot)
            raise HomeAssistantError(f"Failed to create task: {err}") from err
        await self.coordinator.async_request_refresh()

    async def async_update_todo_item(self, item: TodoItem) -> None:
        tasks = self.coordinator.data.get(self._project_id, [])
        index = next((i for i, task in enumerate(tasks) if task.id == item.uid), None)
        if index is None:
            raise HomeAssistantError(f"Unknown task id: {item.uid}")
        prior = tasks[index]
        new_checked = item.status == TodoItemStatus.COMPLETED

        # HA's todo component merges the current item with the service call's
        # changed fields before calling this method — item.description/item.due
        # are already the full desired state, including an explicit None to
        # clear a field. No fallback to prior is needed or correct here.
        def mutate(data: dict[str, list[TodoistFastTask]]) -> None:
            data[self._project_id][index] = TodoistFastTask(
                id=prior.id,
                content=item.summary or prior.content,
                checked=new_checked,
                project_id=self._project_id,
                description=item.description or "",
                due_date=item.due,
            )

        snapshot = self.coordinator.optimistic_apply(mutate)
        try:
            if new_checked != prior.checked:
                if new_checked:
                    await self.coordinator.api.complete_task(item.uid)
                else:
                    await self.coordinator.api.uncomplete_task(item.uid)

            update_kwargs: dict = {}
            if item.summary and item.summary != prior.content:
                update_kwargs["content"] = item.summary
            if item.description != (prior.description or None):
                update_kwargs["description"] = item.description or ""
            if item.due != prior.due_date:
                update_kwargs["due_date"] = item.due
            if update_kwargs:
                await self.coordinator.api.update_task(item.uid, **update_kwargs)
        except httpx.HTTPError as err:
            self.coordinator.rollback(snapshot)
            raise HomeAssistantError(f"Failed to update task: {err}") from err

    async def async_move_task(self, item: str, target_entity_id: str) -> None:
        """Move a task to a different project (a different todo entity)."""
        target_entity = self.platform.entities.get(target_entity_id)
        if not isinstance(target_entity, TodoistFastListEntity):
            raise HomeAssistantError(f"Unknown Todoist Fast list: {target_entity_id}")
        target_project_id = target_entity._project_id
        if target_project_id == self._project_id:
            return

        tasks = self.coordinator.data.get(self._project_id, [])
        index = next((i for i, task in enumerate(tasks) if task.id == item), None)
        if index is None:
            raise HomeAssistantError(f"Unknown task id: {item}")
        task = tasks[index]

        def mutate(data: dict[str, list[TodoistFastTask]]) -> None:
            data[self._project_id] = [
                t for t in data.get(self._project_id, []) if t.id != item
            ]
            data.setdefault(target_project_id, []).append(
                TodoistFastTask(
                    id=task.id,
                    content=task.content,
                    checked=task.checked,
                    project_id=target_project_id,
                    description=task.description,
                    due_date=task.due_date,
                )
            )

        snapshot = self.coordinator.optimistic_apply(mutate)
        try:
            await self.coordinator.api.move_task(item, project_id=target_project_id)
        except httpx.HTTPError as err:
            self.coordinator.rollback(snapshot)
            raise HomeAssistantError(f"Failed to move task: {err}") from err

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        def mutate(data: dict[str, list[TodoistFastTask]]) -> None:
            data[self._project_id] = [
                task for task in data.get(self._project_id, []) if task.id not in uids
            ]

        snapshot = self.coordinator.optimistic_apply(mutate)
        try:
            for uid in uids:
                await self.coordinator.api.delete_task(uid)
        except httpx.HTTPError as err:
            self.coordinator.rollback(snapshot)
            raise HomeAssistantError(f"Failed to delete task: {err}") from err
