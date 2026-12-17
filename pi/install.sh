#!/bin/sh
set -eu

DESTDIR="${DESTDIR:-}"
here=$(cd "$(dirname "$0")" && pwd)
settings="$DESTDIR/etc/greenloop-sender.env"

[ -n "$DESTDIR" ] || [ "$(id -u)" -eq 0 ] || { echo "Run this with sudo." >&2; exit 1; }

mkdir -p "$DESTDIR/opt/greenloop" "$DESTDIR/etc/systemd/system"
cp "$here/sender.py" "$DESTDIR/opt/greenloop/sender.py"
cp "$here/greenloop-sender.service" "$DESTDIR/etc/systemd/system/greenloop-sender.service"

if [ ! -f "$settings" ]; then
  printf 'App address, such as https://greenloop.ie: '
  read -r address
  printf 'Device key (not shown as you paste it): '
  stty -echo 2>/dev/null || true
  read -r key
  stty echo 2>/dev/null || true
  echo
  if [ -z "$address" ] || [ -z "$key" ]; then
    echo "Both are needed. Nothing was written." >&2
    exit 1
  fi
  (umask 077 && printf 'GREENLOOP_API=%s\nDEVICE_KEY=%s\n' "$address" "$key" > "$settings")
fi

systemctl daemon-reload
systemctl enable greenloop-sender
systemctl restart greenloop-sender
echo "The sender is running. Watch it with: journalctl -u greenloop-sender -f"
