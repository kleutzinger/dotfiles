#!/bin/sh
# toggles the herdr-app window (launches it if not running)
# bind this to a hotkey
# accepts the --new-terminal flag to focus herdr and open a new terminal tab

if [ "$1" = "--new-terminal" ]; then
	NEW_TERMINAL="true"
else
	NEW_TERMINAL="false"
fi

window_id=$(xdotool search --classname '^herdr-app$' 2>/dev/null | head -n1)

# not running: launch it
if [ -z "$window_id" ]; then
	herdr-app &
	if [ "$NEW_TERMINAL" = "true" ]; then
		# wait for the window before asking for a new terminal
		for _ in $(seq 50); do
			xdotool search --classname '^herdr-app$' >/dev/null 2>&1 && break
			sleep 0.1
		done
		herdr-app do terminal.open
	fi
	exit 0
fi

active_id=$(xdotool getactivewindow 2>/dev/null)
if [ "$active_id" = "$window_id" ] && [ "$NEW_TERMINAL" = "false" ]; then
	xdotool windowminimize "$window_id"
else
	xdotool windowactivate "$window_id"
	if [ "$NEW_TERMINAL" = "true" ]; then
		herdr-app do terminal.open
	fi
fi
