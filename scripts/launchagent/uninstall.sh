#!/bin/bash
# uninstall.sh — unload and remove the JARVIS watch_loop launchd agent.
set -euo pipefail

DST="$HOME/Library/LaunchAgents/ai.jarvis.watch.plist"
LABEL="ai.jarvis.watch"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$DST"
echo "✓ $LABEL removed"
