// mtplx: status bar + start/stop for the local MTPLX (Qwen) server.
// Drives ~/scripts/mtplx-server.sh. Polls `status-line` every 5 s (paused while the window is hidden).
import { View, div } from "gpui-kit";
import { h_flex } from "gpui-base";
import { exec, home, theme, notify, window, checking, nextCommand } from "herdr";

const DOT = 8; // one dot size for Tailscale and MTPLX
const TEXT = 12; // one text size for every label in the bar

const script = () => `${home()}/scripts/mtplx-server.sh`;

export default class Mtplx extends View {
  init(_props, cx) {
    this.state = "unknown"; // unknown | stopped | loading | running
    this.busy = null; // "starting" | "stopping" while an action runs
    this.speed = ""; // last generation's decode speed, e.g. "48 tok/s"
    this.ts = "unknown"; // up | down | missing | unknown (Tailscale on this machine)
    if (checking()) return;
    cx.timer.every(4000, (cx) => {
      if (window()?.visible !== false) this.poll(cx);
    });
    this.poll(cx);
    cx.spawn(async (cx) => {
      for (;;) {
        const raw = String(await nextCommand());
        const name = raw.replace(/^mtplx[.:]/, "");
        if (name === "start") this.act("start", cx);
        else if (name === "stop") this.act("stop", cx);
        else if (name === "ts-up") this.tsAct("up", cx);
        else if (name === "ts-down") this.tsAct("down", cx);
        else if (name === "toggle") this.act(this.state === "stopped" || this.state === "unknown" ? "start" : "stop", cx);
      }
    });
  }

  poll(cx) {
    cx.spawn(async (cx) => {
      // running | loading | stopped | unreachable | unauthorized | disabled (no role on this machine)
      let next = "unknown";
      try {
        next = (await exec(script(), ["state"], { timeout: 8000 })).stdout.trim() || "unknown";
      } catch (_e) {}
      try {
        this.ts = (await exec(script(), ["tailscale"], { timeout: 5000 })).stdout.trim() || "unknown";
      } catch (_e) {}
      if (next === "running") {
        try {
          this.speed = (await exec(script(), ["last-speed"], { timeout: 5000 })).stdout.trim();
        } catch (_e) {}
      } else this.speed = "";
      const prev = this.state;
      this.state = next;
      // Tell me when it comes up or goes away on its own (not just through this bar).
      const quiet = this.busy || Date.now() < (this.quietUntil ?? 0); // our own action already posted its toast
      if (prev === "loading" && next === "running" && !quiet) notify({ title: "MTPLX server is up", level: "success", timeout: 4000 });
      if (prev === "running" && next === "stopped" && !quiet) notify({ title: "MTPLX server stopped", level: "warning", timeout: 6000 });
      cx.notify();
    });
  }

  // Tailscale up / down (this machine). Slow-ish (a few seconds), so show a busy label meanwhile.
  tsAct(action, cx) {
    if (this.tsBusy) return;
    this.tsBusy = action === "up" ? "connecting…" : "disconnecting…";
    cx.notify();
    cx.spawn(async (cx) => {
      let r;
      try {
        r = await exec(script(), ["tailscale", action], { timeout: 45000 });
      } catch (e) {
        r = { code: 1, stdout: "", stderr: String(e) };
      }
      this.tsBusy = null;
      if (r.code !== 0) notify({ title: `Tailscale ${action} failed`, body: "Still " + (r.stdout.trim() || "unknown") + "; try the Tailscale app if it needs a login.", level: "error" });
      this.poll(cx);
    });
  }

  act(action, cx) {
    if (this.busy) return;
    this.busy = action === "start" ? "starting" : "stopping";
    if (action === "start") this.state = "loading";
    cx.notify();
    cx.spawn(async (cx) => {
      let r;
      try {
        r = await exec(script(), [action], { timeout: 300000 });
      } catch (e) {
        r = { code: 1, stdout: "", stderr: String(e) };
      }
      this.busy = null;
      this.quietUntil = Date.now() + 10000;
      const last = (r.stderr || r.stdout).trim().split("\n").pop();
      if (r.code !== 0) notify({ title: `MTPLX ${action} failed`, body: last, level: "error" });
      else notify({ title: action === "start" ? "MTPLX server is up" : "MTPLX server stopped", level: "success", timeout: 4000 });
      this.poll(cx);
    });
  }

  render(cx) {
    const t = theme();
    const s = this.state;
    const down = s === "unreachable" || s === "unauthorized";
    // Down / unreachable is grayed out, not red. Only a rejected token (a config error to fix) stays red.
    const bad = s === "unauthorized";
    const color = s === "running" ? t.done : s === "loading" || s === "offline" ? t.working : bad ? t.blocked : t.dim;
    const label = this.busy === "stopping" ? "MTPLX stopping…"
      : s === "running" ? "MTPLX running"
      : s === "loading" ? "MTPLX loading…"
      : s === "offline" ? "MTPLX up (Tailscale down)"
      : s === "stopped" ? "MTPLX stopped"
      : s === "unreachable" ? "MTPLX unreachable"
      : s === "unauthorized" ? "MTPLX token rejected"
      : "MTPLX …";
    const action = s === "running" || s === "loading" || s === "offline" ? "Stop" : "Start";
    const dot = div().size(DOT).rounded_full().flex_none().bg(color);
    // Far left: Tailscale. Far right: MTPLX status, speed and the Start/Stop button.
    // The Tailscale label is the button: "Tailscale running" / "Tailscale stopped"; click to flip it.
    const tsLabel = this.tsBusy ? `Tailscale ${this.tsBusy}` : this.ts === "up" ? "Tailscale running" : "Tailscale stopped";
    const tsAction = this.ts === "up" ? "down" : "up";
    const tailscale = h_flex().id("ts-toggle").gap(6).px(6).py(2).rounded(5).items_center().text_size(TEXT).text_color(t.dim)
      .when(!this.tsBusy, (el) => el.cursor_pointer()
        .tooltip(tsAction === "down" ? "Click to disconnect Tailscale" : "Click to connect Tailscale")
        .hover((h) => h.bg(t.hover).text_color(t.foreground))
        .on_click((_e, cx) => this.tsAct(tsAction, cx)))
      .child(div().size(DOT).rounded_full().flex_none().bg(this.ts === "up" && !this.tsBusy ? t.done : t.dim))
      .child(tsLabel);
    return h_flex().size_full().bg(t.chrome).border_t(1).border_color(t.border).pl(4).pr(10).gap(8).items_center().text_size(TEXT)
      .when(this.ts === "up" || this.ts === "down", (el) => el.child(tailscale))
      .child(div().flex_1())
      // MTPLX opted out on this machine (MTPLX_ROLE=none): Tailscale only.
      .when(s !== "disabled", (el) => el
        .child(s === "loading" ? dot.loop("opacity", { from: 0.35, to: 1, period: 1000 }) : dot)
        .child(div().text_size(TEXT).text_color(s === "running" ? t.foreground : bad ? t.blocked : s === "unreachable" ? t.dim : t.muted).child(label))
        .when(s === "running" && this.speed, (el) => el.child(div().text_size(TEXT).text_color(t.dim).child(`· ${this.speed}`))))
      .when(s !== "unknown" && s !== "disabled" && !down && !this.busy, (el) =>
        el.child(div().id("mtplx-toggle").text_size(TEXT).px(8).py(2).rounded(5).text_color(t.muted).cursor_pointer()
          .hover((h) => h.bg(t.hover).text_color(t.foreground))
          .on_click((_e, cx) => this.act(action.toLowerCase(), cx)).child(action)));
  }
}
