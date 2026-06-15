#!/bin/bash
# install-all.sh — Install / refresh every JARVIS launchd agent in one shot.
# Idempotent: re-running is safe. Designed to be called from
#   persona doctor  (when it warns about missing daemons)
# or directly by master.
#
# Affected agents:
#   ai.jarvis.watch     — watch_loop (always-on draft generator)
#   ai.jarvis.autonomy  — autonomous Raphael self-reflection
#   ai.jarvis.poll      — iMessage + Obsidian poller
#   ai.jarvis.backup    — daily rsync to /Volumes/2/JARVIS_BACKUP
#   ai.jarvis.morning   — weekday 07:00 morning briefing
#
# To uninstall everything: scripts/launchagent/uninstall-all.sh
set -euo pipefail

SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
DST_DIR="$HOME/Library/LaunchAgents"
UID_N="$(id -u)"

mkdir -p "$DST_DIR"

installed=0
skipped=0
failed=0

for plist in "$SRC_DIR"/ai.jarvis.*.plist; do
  name="$(basename "$plist")"
  label="${name%.plist}"
  dst="$DST_DIR/$name"

  if cmp -s "$plist" "$dst" 2>/dev/null && launchctl print "gui/$UID_N/$label" >/dev/null 2>&1; then
    echo "= $label already installed and loaded"
    skipped=$((skipped+1))
    continue
  fi

  cp "$plist" "$dst"
  launchctl bootout "gui/$UID_N/$label" 2>/dev/null || true
  if launchctl bootstrap "gui/$UID_N" "$dst" 2>/dev/null; then
    launchctl enable "gui/$UID_N/$label" 2>/dev/null || true
    # kickstart only continuous agents; daily ones (backup/morning) fire on schedule
    if [[ "$label" == "ai.jarvis.watch" || "$label" == "ai.jarvis.autonomy" || "$label" == "ai.jarvis.poll" ]]; then
      launchctl kickstart -k "gui/$UID_N/$label" 2>/dev/null || true
    fi
    echo "✓ $label installed and bootstrapped"
    installed=$((installed+1))
  else
    echo "✗ $label bootstrap failed" >&2
    failed=$((failed+1))
  fi
done

echo
echo "summary: $installed installed, $skipped already-OK, $failed failed"

if (( failed > 0 )); then
  exit 1
fi

echo
echo "Verify with:   persona doctor --deep"
echo "Stop all:      scripts/launchagent/uninstall-all.sh"
echo "Halt drafts:   touch .jarvis/STOP   # watch_loop honors this immediately"
