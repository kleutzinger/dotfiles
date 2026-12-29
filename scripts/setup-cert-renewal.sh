#!/usr/bin/env bash
# One-time setup for automatic renewal of the kevbot.xyz + *.kevbot.xyz cert.
# Usage: sudo ./setup-cert-renewal.sh      (safe to re-run)
#
# certbot.timer already runs `certbot renew` twice a day. This switches the cert
# from manual TXT records to the Cloudflare API, and makes each run push the
# cert into dokku (see dokku-cert-sync.sh). New dokku apps get the cert from the
# global-cert plugin.
#
# Needs a Cloudflare API token with Zone / DNS / Edit on the kevbot.xyz zone:
# https://dash.cloudflare.com/profile/api-tokens
set -euo pipefail

DOMAIN="kevbot.xyz"
LIVE_DIR="/etc/letsencrypt/live/$DOMAIN"
RENEWAL_CONF="/etc/letsencrypt/renewal/$DOMAIN.conf"
CREDS="/etc/letsencrypt/cloudflare.ini"
VHOST="/etc/nginx/conf.d/00-default-vhost.conf"
SYNC="/usr/local/sbin/dokku-cert-sync"
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

step() { printf '\n==> %s\n' "$*"; }

[[ $EUID -eq 0 ]] || { echo "Please run as root" >&2; exit 1; }

BACKUP_DIR="/root/cert-renewal-backup-$(date +%Y-%m-%d-%H%M%S)"
step "Backing up current config to $BACKUP_DIR"
mkdir -m 700 "$BACKUP_DIR"
cp -a "$RENEWAL_CONF" "$VHOST" "$BACKUP_DIR/"

step "Cloudflare API token"
replace=y
if [[ -s "$CREDS" ]]; then
    read -rp "$CREDS already exists. Replace the token? [y/N] " replace
fi
if [[ "$replace" == [Yy]* ]]; then
    read -rsp "Paste the token (hidden): " token
    echo
    [[ "$token" =~ ^[A-Za-z0-9_-]+$ ]] || { echo "That doesn't look like an API token" >&2; exit 1; }
    (umask 077; printf 'dns_cloudflare_api_token = %s\n' "$token" >"$CREDS")
    unset token
fi
chown root:root "$CREDS"
chmod 600 "$CREDS"

certbot_args=(
    certonly --non-interactive --cert-name "$DOMAIN"
    -d "$DOMAIN" -d "*.$DOMAIN"
    --dns-cloudflare --dns-cloudflare-credentials "$CREDS"
    --dns-cloudflare-propagation-seconds 60
)

step "Testing against Let's Encrypt staging (takes a minute or two)"
certbot "${certbot_args[@]}" --dry-run

if grep -q '^authenticator = dns-cloudflare' "$RENEWAL_CONF"; then
    step "Renewal already uses Cloudflare, not issuing a new cert"
else
    step "Issuing a real cert, which saves Cloudflare as the renewal method"
    certbot "${certbot_args[@]}" --force-renewal
fi

step "Pointing the default nginx vhost at certbot's own files"
sed -i \
    -e "s#$LIVE_DIR/server\.crt#$LIVE_DIR/fullchain.pem#" \
    -e "s#$LIVE_DIR/server\.key#$LIVE_DIR/privkey.pem#" "$VHOST"
if ! nginx -t; then
    cp -a "$BACKUP_DIR/$(basename "$VHOST")" "$VHOST"
    echo "nginx rejected the change, restored $VHOST" >&2
    exit 1
fi
systemctl reload nginx

step "Installing $SYNC and hooking it into certbot.service"
install -o root -g root -m 755 "$SCRIPT_DIR/dokku-cert-sync.sh" "$SYNC"
mkdir -p /etc/systemd/system/certbot.service.d
cat >/etc/systemd/system/certbot.service.d/dokku.conf <<EOF
[Service]
ExecStartPost=$SYNC
EOF
systemctl daemon-reload
systemctl enable --now certbot.timer

if grep -rsn '/etc/nginx/ssl' /etc/nginx /home/dokku/*/nginx.conf.d; then
    echo "WARNING: the config above uses /etc/nginx/ssl, which is no longer updated" >&2
fi

step "Running certbot.service once, the same way the timer does"
if ! systemctl start certbot.service; then
    journalctl -u certbot.service -n 60 --no-pager
    echo "certbot.service failed, see the log above" >&2
    exit 1
fi
journalctl -u certbot.service -n 15 --no-pager

step "Done"
openssl x509 -in "$LIVE_DIR/fullchain.pem" -noout -enddate -fingerprint -sha256
grep '^authenticator' "$RENEWAL_CONF"
systemctl list-timers certbot.timer --no-pager
