#!/bin/bash
# uninstall-all.sh — unload + delete every ai.jarvis.* launchd agent.
set -euo pipefail

LA="$HOME/Library/LaunchAgents"
for src in "$LA"/ai.jarvis.*.plist; do
  [ -f "$src" ] || continue
  name="$(basename "$src")"
  label="${name%.plist}"
  launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
  rm -f "$src"
  echo "  ✓ $label  removed"
done
echo "all JARVIS agents removed"
