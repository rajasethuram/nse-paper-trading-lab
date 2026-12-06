#!/data/data/com.termux/files/usr/bin/sh
# Copy to ~/.termux/boot/ (Termux:Boot) so the scheduler starts after the phone restarts.
termux-wake-lock
. $PREFIX/etc/profile
sv-enable crond
