#!/bin/sh
# Add a `dokku` git remote from the repo's .dokku-app-name file.
# File contents: just the app name (host is always kevbot.xyz).
# Used by `git dokku-link` and the git-template post-checkout hook.
# Never fails: always exits 0 so it can't break a checkout/clone.

HOST="dokku@kevbot.xyz"

top=$(git rev-parse --show-toplevel 2>/dev/null) || exit 0
file="$top/.dokku-app-name"
[ -f "$file" ] || { [ -n "$DOKKU_LINK_VERBOSE" ] && echo "dokku-link: no .dokku-app-name in $top"; exit 0; }

app=$(tr -d '[:space:]' < "$file")
[ -n "$app" ] || exit 0
want="$HOST:$app"

have=$(git -C "$top" remote get-url dokku 2>/dev/null)
if [ -z "$have" ]; then
  git -C "$top" remote add dokku "$want" && echo "dokku-link: added remote dokku -> $want"
elif [ "$have" != "$want" ]; then
  echo "dokku-link: warning: remote dokku is $have but .dokku-app-name says $want (left unchanged)" >&2
elif [ -n "$DOKKU_LINK_VERBOSE" ]; then
  echo "dokku-link: remote dokku already -> $want"
fi
exit 0
