#!/usr/bin/env bash
# Serverda root sifatida ishlaydi (Ubuntu 24.04). deploy.ps1 chaqiradi. Qayta ishga tushirish xavfsiz.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"   # yuklangan fayllar
APP=/opt/uzum-slot-bot
DATA=/var/lib/uzum-slot-bot
SESSION_DIR=$DATA/.local/share/uzum-slot-bot   # config.py: PAY_SESSION

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq python3-venv sqlite3

# 512 MB serverda xotira yetmay qolmasin
if [ ! -f /swapfile ]; then
  fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

id uzumbot >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin uzumbot
install -d -o uzumbot -g uzumbot -m 700 "$DATA" "$DATA/.local" "$DATA/.local/share" "$SESSION_DIR" "$DATA/backups"
install -d -m 755 "$APP"

# Ma'lumot faqat birinchi marta ko'chiriladi: ishlayotgan baza hech qachon ustidan yozilmaydi
if [ -d "$SRC/private" ]; then
  if [ -e "$DATA/data.db" ]; then
    echo "XATO: serverda data.db bor, ko'chirish to'xtatildi" >&2
    exit 1
  fi
  install -o root -g uzumbot -m 640 "$SRC/private/.env" "$APP/.env"
  [ ! -f "$SRC/private/pay.session" ] || install -o uzumbot -g uzumbot -m 600 "$SRC/private/pay.session" "$SESSION_DIR/pay.session"
  install -o uzumbot -g uzumbot -m 600 "$SRC/private/data.db" "$DATA/data.db"
fi
[ -f "$APP/.env" ] || { echo "XATO: $APP/.env yo'q, avval -Migrate bilan ishga tushiring" >&2; exit 1; }

install -m 644 "$SRC"/*.py "$SRC/requirements.txt" "$APP/"
[ -d "$APP/.venv" ] || python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q --disable-pip-version-check -r "$APP/requirements.txt"

install -m 644 "$SRC/deploy/uzum-slot-bot.service" /etc/systemd/system/uzum-slot-bot.service
install -m 755 "$SRC/deploy/backup.sh" /etc/cron.daily/uzum-slot-bot-backup
systemctl daemon-reload
systemctl enable -q uzum-slot-bot
systemctl restart uzum-slot-bot
sleep 8
systemctl --no-pager --lines=15 status uzum-slot-bot
