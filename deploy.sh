#!/usr/bin/env bash
# Copies custom_components/todoist_fast and www/todoist-fast-card.js into
# a running Home Assistant config directory, then reminds you to restart.
#
# Usage: ./deploy.sh /path/to/homeassistant/config
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "Usage: $0 /path/to/homeassistant/config" >&2
  exit 1
fi

HA_CONFIG="$1"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$HA_CONFIG/custom_components"
rsync -a --delete \
  "$SCRIPT_DIR/custom_components/todoist_fast/" \
  "$HA_CONFIG/custom_components/todoist_fast/"

mkdir -p "$HA_CONFIG/www"
cp "$SCRIPT_DIR/www/todoist-fast-card.js" "$HA_CONFIG/www/todoist-fast-card.js"

echo "Deployed. Next steps:"
echo "  1. Restart Home Assistant (integration load requires a restart)."
echo "  2. Settings > Integrations > Add Integration > Todoist Fast."
echo "  3. Register the card resource:"
echo "     ha_config_set_dashboard_resource(url='/local/todoist-fast-card.js', type='module')"
