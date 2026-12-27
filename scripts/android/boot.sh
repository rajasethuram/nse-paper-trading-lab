#!/data/data/com.termux/files/usr/bin/sh
# Copy to ~/.termux/boot/ (Termux:Boot) so the scheduler and the website start after the phone restarts.
termux-wake-lock
. $PREFIX/etc/profile
sv-enable crond
# the website, on the phone only: open http://127.0.0.1:8765 in the phone's browser (Add to Home Screen = app)
if python -c "import fastapi, uvicorn" 2>/dev/null && ! pgrep -f "tradelab [s]erve" >/dev/null; then
  cd ~/tradelab && nohup python -m tradelab serve --port 8765 >> ~/tradelab/logs/web.log 2>&1 &
fi
