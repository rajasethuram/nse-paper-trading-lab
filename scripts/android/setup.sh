#!/data/data/com.termux/files/usr/bin/bash
# One-time setup of the paper-trading backup runner on an Android phone (Termux from F-Droid).
# Paper trading only: nothing here can place real orders.
# Usage (inside Termux):  bash setup.sh
# Results are shared through the code repo's `state` branch, AES-encrypted with the key from the laptop
# (run `python -m tradelab state-key` on the laptop and type it here when asked).
set -euo pipefail
CODE_REPO="https://github.com/rajasethuram/nse-paper-trading-lab.git"
STATE_REPO="git@github.com:rajasethuram/nse-paper-trading-lab.git"

pkg update -y
pkg install -y python git openssh openssl-tool termux-api termux-services cronie python-numpy
pip install --upgrade pip
pkg install -y python-pandas 2>/dev/null || pip install pandas      # pip build takes ~20 min on a phone
pip install httpx

# deploy key so the phone can push the encrypted state branch (GitHub: nse-paper-trading-lab > Settings >
# Deploy keys > Add, tick "Allow write access")
[ -f ~/.ssh/id_ed25519 ] || ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 -C "tradelab-phone"
echo; echo "=== add this deploy key (write access) to nse-paper-trading-lab, then press Enter ==="
cat ~/.ssh/id_ed25519.pub; read -r _

cd ~
[ -d tradelab ] || git clone "$CODE_REPO" tradelab
[ -d tradelab-state ] || git clone -b state --single-branch "$STATE_REPO" tradelab-state
mkdir -p ~/.tradelab
if [ ! -f ~/.tradelab/state.key ]; then
  read -r -p "Type the state key shown by 'python -m tradelab state-key' on the laptop: " KEY
  printf '%s' "$KEY" > ~/.tradelab/state.key; chmod 600 ~/.tradelab/state.key
fi
git -C tradelab-state config user.name "tradelab-phone"
git -C tradelab-state config user.email "tradelab-phone@localhost"

cd ~/tradelab
python -m tradelab init
python -m tradelab holidays || true
python -m tradelab backfill --days 60 --fo-days 1      # watchlist + previous-day levels (about 10 minutes)
python -m tradelab sync-in || true

# schedule (phone clock must be IST). 08:45 + 22:00 copy the laptop's results to the phone; 08:55 start of day;
# 18:30 load the day's Bhavcopy; 03:00 code update.
cat > "$PREFIX/tmp/tl.cron" <<CRON
0 7 * * 1-5 cd ~/tradelab && python -m tradelab news >> ~/tradelab/logs/news.log 2>&1
55 8 * * 1-5 termux-wake-lock; cd ~/tradelab && TRADELAB_RUNNER=phone python -m tradelab failover --role phone >> ~/tradelab/logs/failover.log 2>&1; termux-wake-unlock
30 18 * * 1-5 cd ~/tradelab && python -m tradelab backfill --days 5 --fo-days 1 >> ~/tradelab/logs/backfill.log 2>&1
0 22 * * 1-5 cd ~/tradelab && python -m tradelab sync-in >> ~/tradelab/logs/sync.log 2>&1
45 8 * * 1-5 cd ~/tradelab && python -m tradelab sync-in >> ~/tradelab/logs/sync.log 2>&1
0 3 * * * cd ~/tradelab && git pull -q
CRON
mkdir -p ~/tradelab/logs
crontab "$PREFIX/tmp/tl.cron"
sv-enable crond || true
echo
echo "Done. Now in Android settings: Apps > Termux > Battery > Unrestricted (otherwise Android kills it)."
echo "Install Termux:API and Termux:Boot from F-Droid so notifications work and cron restarts after reboot."
