#!/usr/bin/env bash
# Admin saytini HTTPS bilan ochadi. Serverda root sifatida bir marta: bash setup-web.sh panel.example.uz
# Domen oldin shu serverga yo'naltirilgan bo'lsin. Sertifikatni Caddy o'zi oladi va yangilaydi.
set -euo pipefail
DOMAIN="${1:?domen kerak}"
ENV=/opt/uzum-slot-bot/.env
[[ "$DOMAIN" =~ ^[a-z0-9.-]+\.[a-z]+$ ]] || { echo "XATO: domen noto'g'ri" >&2; exit 1; }

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq caddy

[ -e /etc/caddy/Caddyfile.orig ] || cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.orig
cat > /etc/caddy/Caddyfile <<CADDY
$DOMAIN {
	encode gzip
	header Strict-Transport-Security "max-age=31536000"
	reverse_proxy 127.0.0.1:8080
}
CADDY
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl enable -q caddy
systemctl restart caddy

# .env oxirida yangi qator bo'lmasligi mumkin, shuning uchun avval qator qo'shiladi
cp -p "$ENV" "$ENV.bak"
sed -i '/^ADMIN_URL=/d' "$ENV"
printf '\nADMIN_URL=https://%s\n' "$DOMAIN" >> "$ENV"
systemctl restart uzum-slot-bot
sleep 8
systemctl is-active uzum-slot-bot caddy
