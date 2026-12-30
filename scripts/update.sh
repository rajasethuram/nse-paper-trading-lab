#!/bin/zsh
# Laptop: get the newest code each morning and restart the website. Your own unsaved code changes are never
# overwritten: if they are in the way, the update is skipped and logged.
cd "$(dirname "$0")/.." || exit 1
mkdir -p logs
{
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') update"
  if [[ "$(git branch --show-current)" == main ]] && git pull -q --ff-only origin main; then
    launchctl kickstart -k "gui/$(id -u)/in.tradelab.web"
    echo "now at $(git log --oneline -1)"
    .venv/bin/python -m tradelab.handover mac          # once: the old practice trades go to the online website, locked
  else
    echo "update skipped: not on main, no internet, or unsaved code changes"
  fi
} >> logs/update.log 2>&1
