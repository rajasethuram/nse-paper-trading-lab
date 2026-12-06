#!/data/data/com.termux/files/usr/bin/bash
# One-time setup of the paper-trading backup runner on an Android phone (Termux from F-Droid).
# Paper trading only: nothing here can place real orders.
# Usage (inside Termux):  bash setup.sh git@github.com:<you>/tradelab-state.git
set -euo pipefail
STATE_REPO="${1:?give the PRIVATE state repo SSH url}"
CODE_REPO="https://github.com/rajasethuram/nse-paper-trading-lab.git"

pkg update -y
pkg install -y python git openssh termux-api termux-services cronie python-numpy
pip install --upgrade pip
pkg install -y python-pandas 2>/dev/null || pip install pandas      # pip build takes ~20 min on a phone
pip install httpx

# deploy key for the private state repo (add the printed public key on GitHub: repo > Settings > Deploy keys,
# tick "Allow write access")
[ -f ~/.ssh/id_ed25519 ] || ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 -C "tradelab-phone"
echo; echo "=== add this deploy key (write access) to the PRIVATE state repo, then press Enter ==="
cat ~/.ssh/id_ed25519.pub; read -r _

cd ~
[ -d tradelab ] || git clone "$CODE_REPO" tradelab
[ -d tradelab-state ] || git clone "$STATE_REPO" tradelab-state
git -C tradelab-state config user.name "tradelab-phone"
git -C tradelab-state config user.email "tradelab-phone@localhost"

cd ~/tradelab
python -m tradelab init
python -m tradelab holidays || true
python -m tradelab backfill --days 60 --fo-days 1      # watchlist + previous-day levels (about 10 minutes)
python -m tradelab sync-in || true

# schedule (phone clock must be IST). 08:55 start of day; 18:30 load the day's Bhavcopy; 03:00 code update.
cat > "$PREFIX/tmp/tl.cron" <<CRON
55 8 * * 1-5 termux-wake-lock; cd ~/tradelab && TRADELAB_RUNNER=phone python -m tradelab failover --role phone >> ~/tradelab/logs/failover.log 2>&1; termux-wake-unlock
30 18 * * 1-5 cd ~/tradelab && python -m tradelab backfill --days 5 --fo-days 1 >> ~/tradelab/logs/backfill.log 2>&1
0 3 * * * cd ~/tradelab && git pull -q
CRON
mkdir -p ~/tradelab/logs
crontab "$PREFIX/tmp/tl.cron"
sv-enable crond || true
echo
echo "Done. Now in Android settings: Apps > Termux > Battery > Unrestricted (otherwise Android kills it)."
echo "Install Termux:API and Termux:Boot from F-Droid so notifications work and cron restarts after reboot."
