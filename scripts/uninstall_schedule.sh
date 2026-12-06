#!/bin/zsh
# Remove the Mac schedule installed by install_schedule.sh
for f in "$HOME"/Library/LaunchAgents/in.tradelab.*.plist; do
  [[ -e "$f" ]] || continue
  name=$(basename "$f" .plist)
  launchctl bootout "gui/$(id -u)/$name" 2>/dev/null || true
  rm -f "$f"
  echo "removed $name"
done
