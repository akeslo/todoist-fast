# Todoist Fast

[![hassfest](https://github.com/akeslo/todoist-fast/actions/workflows/validate.yml/badge.svg)](https://github.com/akeslo/todoist-fast/actions/workflows/validate.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

A fast, optimistic-update Home Assistant integration for Todoist, plus a
companion Lovelace card.

## Why

Home Assistant's built-in Todoist integration polls every 15 minutes and
doesn't repaint the UI until the next poll — check off a task and it sits
there checked-but-not-really for up to 15 minutes. This integration writes
to the Todoist API and updates local state immediately, so the UI reflects
the change the instant you make it.

## Features

- Optimistic complete/uncomplete, add, delete, due-date, description, and
  project-move edits — the UI updates immediately, the API call happens in
  the background, and a failure rolls the UI back.
- One `todo` entity per Todoist project. Moving a task between projects
  (`todoist_fast.move_task` service) is a custom entity service — HA's
  native `todo` domain has no concept of moving an item between lists.
- Single-account config flow: paste an API token, done. Token rotation
  goes through Home Assistant's built-in reauth flow — no duplicate
  config entries.
- Companion `todoist-fast-card`: multi-project view with a single shared
  add-row, due-date color coding and filtering, quick-add parsing
  (`#Project`, `@today`, `@tomorrow`, weekday names, `M/D`), click-to-reschedule
  (also lets you move the task to a different project when the card tracks
  more than one), tap/hold actions, and a show/hide-completed toggle.

## Installation

### HACS (recommended)

1. HACS > Integrations > ⋮ > Custom repositories > add
   `https://github.com/akeslo/todoist-fast`, category **Integration**.
2. Install "Todoist Fast", restart Home Assistant.
3. Settings > Devices & Services > Add Integration > search "Todoist
   Fast" > paste your Todoist API token (Todoist Settings > Integrations
   > Developer > API token).

### Manual

1. Copy `custom_components/todoist_fast` into your HA `config/custom_components/`.
2. Restart Home Assistant, then add the integration as above.

## The Lovelace card

The card ships in `www/todoist-fast-card.js` and is not managed by HACS'
integration install path — register it as a dashboard resource once:

Settings > Dashboards > ⋮ > Resources > Add Resource:
- URL: `/local/todoist-fast-card.js` (copy the file into `config/www/`
  first, or point at wherever you placed it)
- Resource type: JavaScript Module

Minimal card config:

```yaml
type: custom:todoist-fast-card
projects:
  - entity: todo.inbox
    name: Inbox
```

See the top-of-file comment in `www/todoist-fast-card.js` for the full
option list (due-date filtering/coloring, quick-add, tap/hold actions,
per-project sections vs. one card per project, etc.).

## Known limitations

- A Todoist project created after setup won't appear as an entity until
  the integration is reloaded (Settings > Integrations > Todoist Fast >
  Reload).
- Labels, sections, and priority are not modeled — Home Assistant's
  `todo` entity only carries summary, status, due date, and description.

## Development

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-test.txt
.venv/bin/python -m pytest -q
```

## License

MIT — see [LICENSE](LICENSE).
