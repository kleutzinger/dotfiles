#!/bin/sh
# toggles the herdr-app window (launches it if not running)
# bind this to a hotkey
# accepts the --new-terminal flag to focus herdr and open a new terminal tab
#
# X11 (sxhkd): uses xdotool.
# KDE Wayland: xdotool can't see or move windows, so this runs a one-shot
# KWin script over D-Bus instead (bound in kglobalshortcutsrc via
# ~/.local/share/applications/herdr-toggle.desktop and herdr-new-terminal.desktop).

if [ "$1" = "--new-terminal" ]; then
	NEW_TERMINAL="true"
else
	NEW_TERMINAL="false"
fi

launch() {
	setsid -f herdr-app >/dev/null 2>&1
	if [ "$NEW_TERMINAL" = "true" ]; then
		# wait for the window before asking for a new terminal
		for _ in $(seq 50); do
			herdr-app status >/dev/null 2>&1 && break
			sleep 0.1
		done
		herdr-app do terminal.open
	fi
}

if [ -n "$WAYLAND_DISPLAY" ] && [ "$XDG_CURRENT_DESKTOP" = "KDE" ]; then
	if ! pgrep -x herdr-app >/dev/null; then
		launch
		exit 0
	fi
	js=$(mktemp --suffix=.js)
	cat >"$js" <<EOF
const newTerminal = $NEW_TERMINAL;
const w = workspace.windowList().find(w => w.resourceClass === "herdr-app" && w.normalWindow);
if (w) {
	if (workspace.activeWindow === w && !newTerminal) {
		w.minimized = true;
	} else {
		w.minimized = false;
		if (w.desktops.length && !w.desktops.includes(workspace.currentDesktop))
			workspace.currentDesktop = w.desktops[0];
		workspace.activeWindow = w;
	}
}
EOF
	name="toggle-herdr-$$"
	id=$(qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.loadScript "$js" "$name")
	qdbus6 org.kde.KWin "/Scripting/Script$id" org.kde.kwin.Script.run >/dev/null
	qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.unloadScript "$name" >/dev/null
	rm -f "$js"
	if [ "$NEW_TERMINAL" = "true" ]; then
		herdr-app do terminal.open
	fi
	exit 0
fi

window_id=$(xdotool search --classname '^herdr-app$' 2>/dev/null | head -n1)

# not running: launch it
if [ -z "$window_id" ]; then
	launch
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
