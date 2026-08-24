"""Data coordinator for the todoist_fast integration."""
from __future__ import annotations

import copy
import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable

import httpx
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from todoist_api_python.api_async import TodoistAPIAsync

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(minutes=15)


@dataclass
class TodoistFastTask:
    """A single Todoist task, trimmed to what the todo entity needs."""

    id: str
    content: str
    checked: bool
    project_id: str
    description: str = ""
    due_date: date | None = None


class TodoistFastCoordinator(DataUpdateCoordinator[dict[str, list[TodoistFastTask]]]):
    """Polls Todoist and holds the local task state that entities read from.

    Writes go through optimistic_apply(), not through a full refresh —
    that is what makes entity updates feel instant. The 15-minute poll is
    reconciliation only.
    """

    def __init__(self, hass: HomeAssistant, api: TodoistAPIAsync) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.api = api
        self.projects: dict[str, str] = {}

    async def _async_update_data(self) -> dict[str, list[TodoistFastTask]]:
        try:
            projects: dict[str, str] = {}
            async for page in await self.api.get_projects():
                for project in page:
                    projects[project.id] = project.name
            self.projects = projects

            tasks: dict[str, list[TodoistFastTask]] = {pid: [] for pid in projects}
            async for page in await self.api.get_tasks():
                for task in page:
                    if task.project_id not in tasks:
                        tasks[task.project_id] = []
                    tasks[task.project_id].append(
                        TodoistFastTask(
                            id=task.id,
                            content=task.content,
                            checked=task.completed_at is not None,
                            project_id=task.project_id,
                            description=task.description or "",
                            due_date=task.due.date if getattr(task, "due", None) else None,
                        )
                    )
            return tasks
        except httpx.HTTPStatusError as err:
            if err.response.status_code == 401:
                raise ConfigEntryAuthFailed(
                    f"Todoist token is invalid or revoked: {err}"
                ) from err
            raise UpdateFailed(f"Error communicating with Todoist: {err}") from err
        except httpx.HTTPError as err:
            raise UpdateFailed(f"Error communicating with Todoist: {err}") from err

    def optimistic_apply(
        self, mutator: Callable[[dict[str, list[TodoistFastTask]]], None]
    ) -> dict[str, list[TodoistFastTask]]:
        """Apply a local mutation immediately and notify entities.

        Returns a deep-copy snapshot of the pre-mutation data, for rollback
        if the background API call that follows this fails.
        """
        snapshot = copy.deepcopy(self.data)
        mutator(self.data)
        self.async_set_updated_data(self.data)
        return snapshot

    def rollback(self, snapshot: dict[str, list[TodoistFastTask]]) -> None:
        """Restore a prior snapshot and notify entities (undo a failed write)."""
        self.async_set_updated_data(snapshot)
