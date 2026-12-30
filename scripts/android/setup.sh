#!/data/data/com.termux/files/usr/bin/bash
# The phone has retired: since 28 December 2026 the paper test runs online (.github/workflows/lab.yml, scripts/cloud.sh).
# A phone that still carries the old jobs gets this file with its nightly code update, and the first command after that runs it by itself
# (tradelab/phone.py). It ends the schedule, the start after a reboot, the wake lock that kept the phone awake and warm,
# the website server and the trade runner. The phone's old data stays where it is. Deleting the Termux app does the same.
termux-notification --title "Paper trading runs online now" --content "This phone has nothing to do any more. You can delete the Termux app." 2>/dev/null
crontab -r 2>/dev/null
rm -f ~/.termux/boot/start-tradelab
sv-disable crond 2>/dev/null
sv down crond 2>/dev/null
pkill -x crond
termux-wake-unlock 2>/dev/null
echo "PHONE-RETIRED"
pkill -f "^[^ ]*python[^ ]* -m tradelab (failover|live|serve)"     # last, because it may end the command that called this file
exit 0
