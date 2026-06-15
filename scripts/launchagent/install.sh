#!/bin/bash
# install.sh — load the JARVIS watch_loop launchd agent.
# After this, persona watch starts at login and auto-restarts on crash.
# To stop: touch ~/JARVIS_WORKSPACE/.jarvis/STOP   (or run uninstall.sh)
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)/ai.jarvis.watch.plist"
DST="$HOME/Library/LaunchAgents/ai.jarvis.watch.plist"
LABEL="ai.jarvis.watch"

mkdir -p "$HOME/Library/LaunchAgents"
cp "$SRC" "$DST"
echo "→ copied to $DST"

# Bootstrap into the user's GUI launchd domain. Use bootout first to
# replace any existing version. Errors from bootout are non-fatal.
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$DST"
launchctl enable "gui/$(id -u)/$LABEL"
launchctl kickstart -k "gui/$(id -u)/$LABEL"

echo "✓ $LABEL bootstrapped and started"
echo "  logs:  ~/JARVIS_WORKSPACE/.jarvis/watch.stdout.log"
echo "         ~/JARVIS_WORKSPACE/.jarvis/watch.stderr.log"
echo "  stop:  touch ~/JARVIS_WORKSPACE/.jarvis/STOP"
echo "         (the agent's PathState rule halts the agent immediately)"
