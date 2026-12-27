#!/data/data/com.termux/files/usr/bin/bash
# Paper-trading backup runner on an Android phone (Termux). Paper trading only: no real orders.
#
#   bash setup.sh keys     1) install packages and make the phone's GitHub key (~/.ssh/id_ed25519.pub)
#                             -> add it on GitHub: nse-paper-trading-lab > Settings > Deploy keys > Add,
#                                tick "Allow write access". The state key goes in ~/.tradelab/state.key
#                                (scripts/android/usb_bootstrap.py copies both over the USB cable)
#   bash setup.sh finish   2) clone code + encrypted state branch, load 60 days of data, install the schedule
set -euo pipefail
CODE_REPO="https://github.com/rajasethuram/nse-paper-trading-lab.git"
STATE_REPO="git@github.com:rajasethuram/nse-paper-trading-lab.git"

keys() {
  pkg update -y
  pkg install -y python git openssh openssl-tool termux-services cronie python-numpy
  mkdir -p ~/.ssh ~/.tradelab
  [ -f ~/.ssh/id_ed25519 ] || ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 -C "tradelab-phone"
  ssh-keyscan github.com >> ~/.ssh/known_hosts 2>/dev/null
  pkg install -y termux-api || true                  # notifications (needs the matching Termux:API app)
  pkg install -y tur-repo && pkg update -y           # Termux User Repository: prebuilt pandas
  python -c "import pandas" 2>/dev/null || pandas_build
  pip install httpx
  web_install
  python -c "import pandas, numpy, httpx; print('python libs ok', pandas.__version__)"
  echo "KEYS-DONE: state key $( [ -f ~/.tradelab/state.key ] && echo ok || echo MISSING)"
}

pandas_build() {
  # Play Store Termux: build pandas from source (prebuilt package's pip step cannot run inside dpkg)
  pkg install -y build-essential binutils ninja patchelf
  pip install cython meson-python meson versioneer "setuptools>=61" wheel
  pip install --no-build-isolation pandas
  python -c "import pandas; print('pandas ok', pandas.__version__)"
}

web_install() {
  # the website on the phone itself (http://127.0.0.1:8765 in the phone's browser). Optional: trading works without it
  pkg install -y python-pydantic-core 2>/dev/null || pkg install -y rust 2>/dev/null || true
  pip install fastapi uvicorn || echo "website libs not installed: trading still works"
}

finish() {
  cd ~
  [ -d tradelab ] || git clone -q "$CODE_REPO" tradelab
  [ -d tradelab-state ] || git clone -q -b state --single-branch "$STATE_REPO" tradelab-state
  git -C tradelab-state config user.name "tradelab-phone"
  git -C tradelab-state config user.email "tradelab-phone@localhost"
  mkdir -p ~/tradelab/logs
  cd ~/tradelab
  python -m tradelab init
  python -m tradelab holidays || true
  python -m tradelab backfill --days 60 --fo-days 1      # watchlist + previous-day levels (~10 minutes)
  TRADELAB_RUNNER=phone python -m tradelab sync-in || true
  cron_install
  sv-enable crond 2>/dev/null || (crond && echo "crond started")
  mkdir -p ~/.termux/boot && cp ~/tradelab/scripts/android/boot.sh ~/.termux/boot/start-tradelab && chmod +x ~/.termux/boot/start-tradelab
  echo "FINISH-DONE"
}

cron_install() {
  # schedule (phone clock is IST): 07:00 news; 08:45 + 22:00 copy laptop results; 08:55 failover runner;
  # every 5 min 09:00-15:59 restart the runner if Android killed it (it resumes from the saved state);
  # 18:30 load the day's Bhavcopy; 19:20 evening job (swing, momentum book, learning, diary; skipped if the Mac
  # already did it), 21:40 retry if NSE was late; 03:00 code update (the schedule re-installs itself if it changed)
  cat > "$PREFIX/tmp/tl.cron" <<'CRON'
0 7 * * 1-5 cd ~/tradelab && python -m tradelab news >> ~/tradelab/logs/news.log 2>&1
45 8 * * 1-5 cd ~/tradelab && TRADELAB_RUNNER=phone python -m tradelab sync-in >> ~/tradelab/logs/sync.log 2>&1
55 8 * * 1-5 termux-wake-lock; cd ~/tradelab && TRADELAB_RUNNER=phone python -m tradelab failover --role phone >> ~/tradelab/logs/failover.log 2>&1; termux-wake-unlock
*/5 9-15 * * 1-5 pgrep -f "tradelab [f]ailover" >/dev/null || (termux-wake-lock; cd ~/tradelab && echo "$(date) watchdog restart" >> ~/tradelab/logs/failover.log && TRADELAB_RUNNER=phone python -m tradelab failover --role phone >> ~/tradelab/logs/failover.log 2>&1)
30 18 * * 1-5 cd ~/tradelab && python -m tradelab backfill --days 5 --fo-days 1 >> ~/tradelab/logs/backfill.log 2>&1
20 19 * * 1-5 termux-wake-lock; cd ~/tradelab && TRADELAB_RUNNER=phone python -m tradelab eod >> ~/tradelab/logs/eod.log 2>&1; termux-wake-unlock
40 21 * * 1-5 cd ~/tradelab && TRADELAB_RUNNER=phone python -m tradelab eod >> ~/tradelab/logs/eod.log 2>&1
0 22 * * 1-5 cd ~/tradelab && TRADELAB_RUNNER=phone python -m tradelab sync-in >> ~/tradelab/logs/sync.log 2>&1
0 3 * * * cd ~/tradelab && git pull -q && python -c "from tradelab.failover import refresh_phone_schedule as r; print(r())" >> ~/tradelab/logs/sync.log 2>&1
*/15 * * * * python -c "import fastapi" 2>/dev/null && ! pgrep -f "tradelab [s]erve" >/dev/null && cd ~/tradelab && (nohup python -m tradelab serve --port 8765 >> ~/tradelab/logs/web.log 2>&1 &)
CRON
  crontab "$PREFIX/tmp/tl.cron"
}

case "${1:-}" in
  keys) keys ;;
  finish) finish ;;
  cron) cron_install; echo "CRON-DONE" ;;
  pandas) pandas_build; pip install httpx ;;
  web) web_install; cron_install; mkdir -p ~/.termux/boot; cp ~/tradelab/scripts/android/boot.sh ~/.termux/boot/start-tradelab; echo "WEB-DONE: restart the phone or run: sh ~/.termux/boot/start-tradelab" ;;
  *) echo "usage: bash setup.sh keys | finish | cron | web"; exit 1 ;;
esac
