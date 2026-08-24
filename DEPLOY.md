# Deploying todoist-fast

1. Run `./deploy.sh <path-to-HA-config>` (or, if HA runs on a remote host,
   `rsync` the same two paths over SSH/Samba instead).
2. Restart Home Assistant — new custom_components only load on restart.
3. Settings > Devices & Services > Add Integration > search "Todoist
   Fast" > paste your Todoist API token (Todoist Settings > Integrations
   > Developer > API token).
4. Register the card as a Lovelace resource (via the HA MCP
   `ha_config_set_dashboard_resource` tool, or Settings > Dashboards >
   Resources): url `/local/todoist-fast-card.js`, type `module`.
5. Add a card to any dashboard:
   ```yaml
   type: custom:todoist-fast-card
   entity: todo.inbox
   ```
6. Known limitation: a Todoist project created after setup won't appear
   as an entity until the integration is reloaded (Settings >
   Integrations > Todoist Fast > Reload).

Rotating your Todoist API token (Settings > Integrations > Developer >
API token > regenerate) is supported via Home Assistant's built-in reauth
flow: when the old token stops working, HA raises a repair notification —
click it, paste the new token, and the existing entry updates in place.
No duplicate entries.
