# MTPLX local LLM (Qwen) — who runs it, who controls it

Only one machine (the "server", the Mac with the memory for it) actually runs the model.
Every other machine is a "client": it shows the server's state in herdr-app and can start/stop it
over Tailscale. Every machine is a client unless its env file says otherwise.

Role + secret are per-machine and **not tracked by yadm**:

    ~/.config/mtplx/env     MTPLX_ROLE=server | client (default) | none   (+ MTPLX_SERVER_HOST=<tailscale name or 100.x ip>)
    ~/.config/mtplx/token   shared secret (control daemon auth + LLM API key)
                            -- or $MTPLX_TOKEN, or `atuin kv set --key MTPLX_TOKEN … -n env`

No env file => client. `MTPLX_ROLE=none` opts a machine out: `state` prints `disabled`, the herdr-app bar
shows only the Tailscale button, pi stays quiet.

## Server (this is the only machine that needs mtplx installed)

    pipx install --python python3.13 mtplx      # 3.0.0 needs Python <= 3.14 wheels
    mkdir -p ~/.config/mtplx && chmod 700 ~/.config/mtplx
    echo MTPLX_ROLE=server > ~/.config/mtplx/env
    openssl rand -hex 24 > ~/.config/mtplx/token && chmod 600 ~/.config/mtplx/token
    ~/scripts/mtplx-control.py install          # launchd agent, listens on the Tailscale IP :8765 only
    atuin kv set --key MTPLX_TOKEN "$(cat ~/.config/mtplx/token)" -n env   # hand the secret to clients

The model server itself listens on the Tailscale IP :8000 with the token as API key (never the LAN).

## Client

    # nothing to do: client is the default role (no env file needed)
    atuin_env_set MTPLX_SERVER_HOST <server tailscale ip/name>   # once, for every machine (atuin kv, namespace env)
    # token: pulled from atuin kv automatically (or copy it to ~/.config/mtplx/token)

The server's address is never committed: `mtplx-server.sh url` resolves it (server: its own Tailscale address;
client: $MTPLX_SERVER_HOST, then ~/.config/mtplx/env, then atuin kv), and the pi extension registers the
`mtplx` provider from that at startup. (Not in `models.json`.)

Then in herdr-app switch to the `main-mtplx` layout (bottom bar) or use the palette entries
"MTPLX: start or stop server".

## States

running | loading | offline (server up but Tailscale is down on the server) | stopped | unreachable (server machine off / Tailscale down / daemon not running) | unauthorized (token mismatch) | disabled (MTPLX_ROLE=none)

`~/scripts/mtplx-server.sh {state|start|stop|restart|status|status-line|last-speed|tailscale [up|down]|host|url|token|logs}`

The herdr-app bar (layout `main-mtplx`): Tailscale on the far left (click to connect/disconnect), MTPLX status,
speed and Start/Stop on the far right. Popups go top right via the `toast-intake` + `toast-host` mods
(`"toast": "toast-intake"` and a floating `toast-host` block in the layout).
Note: `tailscale ip -4` keeps answering while Tailscale is stopped, so "up" is decided by `tailscale status`.
