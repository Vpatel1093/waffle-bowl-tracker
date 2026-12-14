#!/usr/bin/env bash
# Copy the Yahoo login cookies from a signed-in Chrome (remote debugging
# port, default 9333) into the Fly secret YAHOO_COOKIES. The value goes
# through stdin, so it never shows in argv, shell history or the terminal.
set -euo pipefail
cd "$(dirname "$0")/../.."
APP="${FLY_APP:-waffle-bowl-tracker}"
PORT="${1:-9333}"
cookies="$(python3 scripts/tokens/yahoo_cookies_from_chrome.py "$PORT")"
printf 'YAHOO_COOKIES=%s\n' "$cookies" | flyctl secrets import --app "$APP"
echo "[OK] YAHOO_COOKIES updated on $APP"
