#!/usr/bin/env bash
# Control the local MTPLX (Qwen) server. One interface for pi, herdr-app and starship.
#
# The role comes from ~/.config/mtplx/env (per machine, NOT tracked by yadm); default: client.
#   MTPLX_ROLE=server   this machine runs the model (and the mtplx-control.py daemon)
#   MTPLX_ROLE=client   (default) control the server over Tailscale; needs MTPLX_SERVER_HOST (the
#                       server's tailnet name or 100.x address), from $MTPLX_SERVER_HOST, this env
#                       file, or atuin kv (namespace "env", e.g. `atuin_env_set MTPLX_SERVER_HOST ...`)
#   MTPLX_ROLE=none     opt out: `state` prints "disabled" and the rest refuse.
#
# Usage: mtplx-server.sh {state|start|stop|restart|status|status-line|last-speed|tailscale [up|down]|host|url|token|logs}
#   host / url: where the server listens (own Tailscale address on the server, MTPLX_SERVER_HOST on a client)
#   state: running | loading | offline (up, Tailscale down) | stopped | unreachable | unauthorized | disabled
set -u

CONF_DIR="${MTPLX_CONF_DIR:-$HOME/.config/mtplx}"
# shellcheck disable=SC1091
[[ -f "$CONF_DIR/env" ]] && . "$CONF_DIR/env"
ROLE="${MTPLX_ROLE:-client}"  # only one server, so every other machine is a client
MODEL="${MTPLX_MODEL:-Youssofal/Qwen4-35B-A3B-MTPLX-Bare-Speed}"
PORT="${MTPLX_PORT:-8000}"
CONTROL_PORT="${MTPLX_CONTROL_PORT:-8765}"
SERVER_HOST="${MTPLX_SERVER_HOST:-}"
MTPLX="${MTPLX_BIN:-$HOME/.local/bin/mtplx}"
TOKEN_FILE="$CONF_DIR/token"
STATE_DIR="$HOME/.mtplx"
PID_FILE="$STATE_DIR/server.pid"
LOG_FILE="$STATE_DIR/server.log"

die() { echo "$*" >&2; exit 1; }
# Shared secret (control daemon + LLM API key). Order: local file, $MTPLX_TOKEN, atuin kv (namespace "env").
token() {
  if [[ -s "$TOKEN_FILE" ]]; then cat "$TOKEN_FILE"
  elif [[ -n "${MTPLX_TOKEN:-}" ]]; then printf '%s\n' "$MTPLX_TOKEN"
  elif command -v atuin >/dev/null 2>&1; then atuin kv get -n env MTPLX_TOKEN 2>/dev/null
  fi
}

ts_bin() {
  command -v tailscale 2>/dev/null || { [[ -x /Applications/Tailscale.app/Contents/MacOS/Tailscale ]] && echo /Applications/Tailscale.app/Contents/MacOS/Tailscale; }
}
# `tailscale ip -4` keeps printing the old address while Tailscale is stopped, so ask `status`
# (exit 0 only when the backend is Running) before trusting it.
ts_running() { local t; t=$(ts_bin) || return 1; "$t" status >/dev/null 2>&1; }
bind_host() { local t; t=$(ts_bin) || return 1; ts_running || return 1; "$t" ip -4 2>/dev/null | head -1; }

# Is Tailscale up on this machine? Prints up | down | missing.
ts_state() {
  ts_bin >/dev/null || { echo missing; return 0; }
  if ts_running; then echo up; else echo down; fi
}

# Where clients reach the model: env / env file / atuin kv (clients), or our own Tailscale address (server).
server_host() {
  if [[ -n "$SERVER_HOST" ]]; then printf '%s\n' "$SERVER_HOST"
  elif command -v atuin >/dev/null 2>&1; then atuin kv get -n env MTPLX_SERVER_HOST 2>/dev/null
  fi
}
own_ip() { local t; t=$(ts_bin) || return 1; "$t" ip -4 2>/dev/null | head -1; }  # last-known address is fine for a URL

# ---------------------------------------------------------------- server role

# The server listens on this machine's Tailscale address only (API key required).
# Any HTTP answer, even 401, means it is up.
srv_healthy() {
  local host code; host=$(bind_host) || return 1; [[ -n "$host" ]] || return 1
  code=$(curl -s -o /dev/null -m 2 -w '%{http_code}' -H "Authorization: Bearer $(token)" "http://$host:$PORT/health" 2>/dev/null)
  [[ "$code" =~ ^(200|401|403)$ ]]
}
pid_alive() { local p; p=$(cat "$PID_FILE" 2>/dev/null); [[ -n "$p" ]] && kill -0 "$p" 2>/dev/null; }
listener_pid() { lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -1; }
server_pid() { if pid_alive; then cat "$PID_FILE"; else listener_pid; fi; }

# Check the local process first: connecting to our own Tailscale address with nothing
# listening hangs for the full timeout instead of being refused.
# offline = the process is alive but Tailscale is down, so it has no address to be reached on.
srv_state() {
  if ! pid_alive && [[ -z "$(listener_pid)" ]]; then echo stopped
  elif [[ -z "$(bind_host)" ]]; then echo offline
  elif srv_healthy; then echo running
  else echo loading; fi
}

srv_start() {
  mkdir -p "$STATE_DIR"
  case "$(srv_state)" in
    running) echo "already running"; return 0 ;;
    offline) echo "already running (Tailscale is down, so it can't be reached)"; return 0 ;;
    loading) echo "already loading"; return 0 ;;
  esac
  local host; host=$(bind_host)
  [[ -n "$host" ]] || die "Tailscale isn't running (no 100.x address); the server only listens on the tailnet"
  if [[ ! -s "$TOKEN_FILE" ]]; then  # mtplx wants a key *file*: materialise it from env/atuin
    local t; t=$(token); [[ -n "$t" ]] || die "no token: put one in $TOKEN_FILE, \$MTPLX_TOKEN, or atuin kv (-n env MTPLX_TOKEN)"
    mkdir -p "$CONF_DIR"; (umask 077; printf '%s\n' "$t" >"$TOKEN_FILE")
  fi
  echo "starting MTPLX ($MODEL) on $host:$PORT ..."
  nohup "$MTPLX" serve --model "$MODEL" --host "$host" --port "$PORT" --api-key-file "$TOKEN_FILE" >"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  local i
  for i in $(seq 1 120); do
    if srv_healthy; then echo "ready (pid $(cat "$PID_FILE"))"; return 0; fi
    if ! pid_alive; then
      echo "server exited during startup; see $LOG_FILE" >&2; tail -5 "$LOG_FILE" | cut -c1-300 >&2; return 1
    fi
    sleep 2
  done
  echo "timed out waiting for server; see $LOG_FILE" >&2; return 1
}

srv_stop() {
  local pid; pid=$(server_pid)
  if [[ -z "$pid" ]]; then echo "not running"; rm -f "$PID_FILE"; return 0; fi
  kill "$pid"
  local i
  for i in $(seq 1 30); do kill -0 "$pid" 2>/dev/null || { echo "stopped (pid $pid)"; rm -f "$PID_FILE"; return 0; }; sleep 1; done
  kill -9 "$pid" 2>/dev/null; rm -f "$PID_FILE"; echo "killed (pid $pid)"
}

# Decode speed of the most recent generation, e.g. "48 tok/s" (empty if none yet).
srv_last_speed() {
  tail -n 400 "$LOG_FILE" 2>/dev/null | grep '"event": "mtplx_openai_generation"' | tail -1 \
    | sed -n 's/.*"tok_s": \([0-9.]*\).*/\1/p' | awk 'NF{printf "%.0f tok/s\n", $1}'
}

# ---------------------------------------------------------------- client role

# remote METHOD PATH -> sets REMOTE_BODY and REMOTE_CODE (000 when unreachable).
# Must not run in a subshell, or the globals are lost.
REMOTE_BODY=""
REMOTE_CODE=000
remote() {
  local host out; host=$(server_host)
  [[ -n "$host" ]] || die "MTPLX_SERVER_HOST isn't set (env var, $CONF_DIR/env, or atuin kv -n env)"
  REMOTE_BODY=""; REMOTE_CODE=000
  out=$(curl -s -m 4 --connect-timeout 2 -w '\n%{http_code}' -X "$1" -H "Authorization: Bearer $(token)" \
        "http://$host:$CONTROL_PORT$2" 2>/dev/null) || return 0
  REMOTE_CODE=${out##*$'\n'}
  REMOTE_BODY=${out%$'\n'*}
}

cli_state() {
  remote GET /status
  case "$REMOTE_CODE" in
    200) echo "$REMOTE_BODY" | head -1 ;;
    401|403) echo unauthorized ;;
    *) echo unreachable ;;
  esac
}

cli_wait() { # cli_wait WANT SECONDS
  local i s
  for ((i = 0; i < $2; i += 2)); do
    s=$(cli_state)
    [[ "$s" == "$1" ]] && { echo "$1"; return 0; }
    [[ "$s" == unreachable || "$s" == unauthorized ]] && { echo "$s" >&2; return 1; }
    sleep 2
  done
  echo "timed out waiting for $1" >&2; return 1
}

cli_start() {
  remote POST /start >/dev/null
  case "$REMOTE_CODE" in 200|202) ;; 401|403) die "unauthorized (token mismatch with the server)" ;; *) die "server unreachable" ;; esac
  echo "starting on $(server_host) ..."
  cli_wait running 300
}

cli_stop() {
  remote POST /stop >/dev/null
  case "$REMOTE_CODE" in 200|202) ;; 401|403) die "unauthorized (token mismatch with the server)" ;; *) die "server unreachable" ;; esac
  cli_wait stopped 60
}

# ---------------------------------------------------------------- dispatch

require_server() { [[ "$ROLE" == server ]] || die "this machine isn't the MTPLX server (role: $ROLE)"; }

state() {
  case "$ROLE" in
    server) srv_state ;;
    client) cli_state ;;
    *) echo disabled ;;
  esac
}

# One-line indicator for prompts: empty unless running/loading. Never touches the
# network on a client (use `state` for that).
status_line() {
  [[ "$ROLE" == server ]] || return 0
  case "$(srv_state)" in
    running) echo "● MTPLX" ;;
    loading) echo "◌ MTPLX loading" ;;
  esac
}

case "${1:-}" in
  state) state ;;
  start) case "$ROLE" in server) srv_start ;; client) cli_start ;; *) die "MTPLX is disabled on this machine (MTPLX_ROLE=$ROLE)" ;; esac ;;
  stop) case "$ROLE" in server) srv_stop ;; client) cli_stop ;; *) die "MTPLX is disabled on this machine (MTPLX_ROLE=$ROLE)" ;; esac ;;
  restart) "$0" stop && "$0" start ;;
  status) s=$(state); echo "$s"; [[ "$s" == running ]] ;;
  status-line) status_line ;;
  last-speed)
    case "$ROLE" in
      server) srv_last_speed ;;
      client) remote GET /status; [[ "$REMOTE_CODE" == 200 ]] && echo "$REMOTE_BODY" | sed -n 2p ;;
    esac ;;
  tailscale)  # no argument: print the state; `up` / `down`: change it, then print the new state
    case "${2:-}" in
      up|down) t=$(ts_bin) || die "tailscale isn't installed"; "$t" "$2" >/dev/null 2>&1; s=$(ts_state); echo "$s"
               if [[ "$2" == up ]]; then [[ "$s" == up ]]; else [[ "$s" == down ]]; fi ;;
      *) ts_state ;;
    esac ;;
  host|url)  # where the model is served; used by pi to register its provider
    case "$ROLE" in server) h=$(own_ip) ;; client) h=$(server_host) ;; *) die "MTPLX is disabled on this machine" ;; esac
    [[ -n "${h:-}" ]] || die "no host known (is Tailscale installed / MTPLX_SERVER_HOST set?)"
    if [[ "$1" == url ]]; then echo "http://$h:$PORT/v1"; else echo "$h"; fi ;;
  token) token ;;
  logs) require_server; tail -f "$LOG_FILE" ;;
  *) echo "usage: $0 {state|start|stop|restart|status|status-line|last-speed|tailscale [up|down]|token|logs}" >&2; exit 2 ;;
esac
