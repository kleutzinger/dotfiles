#!/usr/bin/env python3
"""Tiny remote control for the local MTPLX server, reachable over Tailscale.

Runs only on the machine whose ~/.config/mtplx/env says MTPLX_ROLE=server. It
listens on this machine's Tailscale address (never the LAN, never 0.0.0.0) and
requires the shared secret in ~/.config/mtplx/token on every request:

    GET  /status   -> "running|loading|stopped\\n<last speed, e.g. 48 tok/s>\\n"
    POST /start    -> 202, starts the server in the background
    POST /stop     -> 202, stops it

Usage: mtplx-control.py {serve|install|uninstall|status}
  install/uninstall manage a launchd agent so the daemon survives logins and reboots.
"""
import hmac
import os
import plistlib
import shutil
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = os.path.expanduser("~")
CONF = os.path.join(HOME, ".config", "mtplx")
SCRIPT = os.path.join(HOME, "scripts", "mtplx-server.sh")
LABEL = "dev.kevin.mtplx-control"
PLIST = os.path.join(HOME, "Library", "LaunchAgents", LABEL + ".plist")
LOG = os.path.join(HOME, ".mtplx", "control.log")


def load_env():
    env = {}
    try:
        with open(os.path.join(CONF, "env")) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip().strip("\"'")
    except OSError:
        pass
    return env


def read_token():
    """Same order as mtplx-server.sh: token file, $MTPLX_TOKEN, atuin kv (namespace env)."""
    try:
        with open(os.path.join(CONF, "token")) as f:
            tok = f.read().strip()
            if tok:
                return tok
    except OSError:
        pass
    if os.environ.get("MTPLX_TOKEN"):
        return os.environ["MTPLX_TOKEN"].strip()
    atuin = shutil.which("atuin")
    if atuin:
        try:
            return subprocess.run([atuin, "kv", "get", "-n", "env", "MTPLX_TOKEN"], capture_output=True,
                                  text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return ""


def tailscale_ip():
    tb = shutil.which("tailscale") or "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
    try:
        out = subprocess.run([tb, "ip", "-4"], capture_output=True, text=True, timeout=5).stdout.split()
        return out[0] if out else None
    except (OSError, subprocess.SubprocessError):
        return None


def script(*args, timeout=10):
    r = subprocess.run([SCRIPT, *args], capture_output=True, text=True, timeout=timeout)
    return r.stdout.strip()


class Handler(BaseHTTPRequestHandler):
    server_version = "mtplx-control"

    def log_message(self, fmt, *args):  # one line per request, to the launchd log
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def _reply(self, code, body=""):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authed(self):
        tok = read_token()
        given = self.headers.get("Authorization", "")
        if not tok or not given.startswith("Bearer "):
            return False
        return hmac.compare_digest(given[7:].strip().encode(), tok.encode())

    def do_GET(self):
        if not self._authed():
            return self._reply(401, "unauthorized\n")
        if self.path != "/status":
            return self._reply(404, "not found\n")
        state = script("state")
        speed = script("last-speed") if state == "running" else ""
        self._reply(200, f"{state}\n{speed}\n")

    def do_POST(self):
        if not self._authed():
            return self._reply(401, "unauthorized\n")
        if self.path == "/start":
            # `start` blocks until the model is loaded; run it detached and let /status report progress.
            subprocess.Popen([SCRIPT, "start"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            return self._reply(202, "starting\n")
        if self.path == "/stop":
            subprocess.Popen([SCRIPT, "stop"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            return self._reply(202, "stopping\n")
        self._reply(404, "not found\n")


def serve():
    env = load_env()
    if env.get("MTPLX_ROLE") != "server":
        sys.exit("not the server (MTPLX_ROLE != server in ~/.config/mtplx/env); refusing to listen")
    if not read_token():
        sys.exit("missing ~/.config/mtplx/token")
    port = int(env.get("MTPLX_CONTROL_PORT", "8765"))
    while True:  # Tailscale may come up after login: wait for its address instead of exiting
        ip = tailscale_ip()
        if ip:
            break
        sys.stderr.write("waiting for a Tailscale address...\n")
        sys.stderr.flush()
        time.sleep(10)
    httpd = ThreadingHTTPServer((ip, port), Handler)
    sys.stderr.write(f"listening on {ip}:{port}\n")
    sys.stderr.flush()
    httpd.serve_forever()


def install():
    if load_env().get("MTPLX_ROLE") != "server":
        sys.exit("not the server (MTPLX_ROLE != server in ~/.config/mtplx/env)")
    py = "/opt/homebrew/bin/python3.13"
    if not os.path.exists(py):
        py = sys.executable
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    plist = {
        "Label": LABEL,
        "ProgramArguments": [py, os.path.abspath(__file__), "serve"],
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 15,
        "StandardErrorPath": LOG,
        "StandardOutPath": LOG,
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:/Applications/Tailscale.app/Contents/MacOS"},
    }
    with open(PLIST, "wb") as f:
        plistlib.dump(plist, f)
    uid = str(os.getuid())
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", PLIST], capture_output=True, text=True)
    if r.returncode:
        sys.exit("launchctl bootstrap failed: " + r.stderr.strip())
    print(f"installed {PLIST}; log: {LOG}")


def uninstall():
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
    if os.path.exists(PLIST):
        os.remove(PLIST)
    print("removed")


def status():
    r = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"], capture_output=True, text=True)
    print("loaded" if r.returncode == 0 else "not loaded")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    {"serve": serve, "install": install, "uninstall": uninstall, "status": status}.get(cmd, lambda: sys.exit(__doc__))()
