#!/bin/sh
# Har kuni bazadan nusxa, oxirgi 14 kunligi saqlanadi
set -eu
cd /var/lib/uzum-slot-bot
umask 077
sqlite3 -cmd ".timeout 30000" data.db ".backup backups/data-$(date +%Y%m%d).db"
find backups -name 'data-*.db' -mtime +14 -delete
