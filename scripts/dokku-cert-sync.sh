#!/usr/bin/env bash
# Push the current kevbot.xyz wildcard cert from certbot into dokku.
# Does nothing if every app already has it, so it is safe to run any time.
#
# Runs after every successful `certbot renew` (certbot.service ExecStartPost).
# setup-cert-renewal.sh installs a root-owned copy as /usr/local/sbin/dokku-cert-sync;
# re-run that script after editing this file.
set -euo pipefail

DOMAIN="kevbot.xyz"
LIVE_DIR="/etc/letsencrypt/live/$DOMAIN"
DOKKU_HOME="/home/dokku"

[[ $EUID -eq 0 ]] || { echo "Please run as root" >&2; exit 1; }

# bare uppercase sha256 fingerprint, the same format global-cert:report prints
fingerprint() {
    local line
    line=$(openssl x509 -in "$1" -noout -fingerprint -sha256) || return 1
    line=${line#*=}
    echo "${line^^}"
}

common_name() {
    openssl x509 -in "$1" -noout -subject -nameopt RFC2253 | sed -n 's/.*CN=\([^,]*\).*/\1/p'
}

want=$(fingerprint "$LIVE_DIR/fullchain.pem")
apps=$(dokku --quiet apps:list </dev/null)
changed=0
failed=0

have=$(dokku global-cert:report --global --global-cert-fingerprint </dev/null || true)
if [[ "$have" != "$want" ]]; then
    echo "Updating dokku global cert"
    changed=1
    umask 077
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    cp -L "$LIVE_DIR/fullchain.pem" "$tmp/server.crt"
    cp -L "$LIVE_DIR/privkey.pem" "$tmp/server.key"
    # stdin, not file paths: the dokku user can't read /etc/letsencrypt/live
    if ! tar -C "$tmp" -cf - server.crt server.key | dokku global-cert:set; then
        echo "ERROR: global-cert:set failed" >&2
        failed=1
    fi
    # Applying a stale global cert to apps would be pointless, so stop here.
    have=$(dokku global-cert:report --global --global-cert-fingerprint </dev/null || true)
    [[ "$have" == "$want" ]] || { echo "ERROR: dokku global cert was not updated" >&2; exit 1; }
fi

# global-cert:set updates the apps too, but if it died halfway the plugin would
# mistake the missed apps for ones with their own cert and never update them.
for app in $apps; do
    crt="$DOKKU_HOME/$app/tls/server.crt"
    if [[ -e "$crt" ]]; then
        [[ "$(fingerprint "$crt" || true)" == "$want" ]] && continue
        cn=$(common_name "$crt" || true)
        if [[ -n "$cn" && "$cn" != "$DOMAIN" && "$cn" != "*.$DOMAIN" ]]; then
            echo "Skipping $app: it has its own cert ($cn)"
            continue
        fi
    fi
    echo "Applying cert to $app"
    changed=1
    if ! dokku global-cert:apply "$app" </dev/null || [[ "$(fingerprint "$crt" || true)" != "$want" ]]; then
        echo "ERROR: could not update $app" >&2
        failed=1
    fi
done

if [[ $changed -eq 1 ]]; then
    nginx -t && systemctl reload nginx || { echo "ERROR: nginx reload failed" >&2; failed=1; }
else
    echo "All apps already have the current cert"
fi

exit "$failed"
