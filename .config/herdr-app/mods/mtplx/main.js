// mtplx: status bar + start/stop for the local MTPLX (Qwen) server.
// Drives ~/scripts/mtplx-server.sh. Polls `status-line` every 5 s (paused while the window is hidden).
import { View, div } from "gpui-kit";
import { h_flex } from "gpui-base";
import { exec, home, theme, notify, window, checking, nextCommand } from "herdr";

const script = () => `${home()}/scripts/mtplx-server.sh`;

export default class Mtplx extends View {
  init(_props, cx) {
    this.state = "unknown"; // unknown | stopped | loading | running
    this.busy = null; // "starting" | "stopping" while an action runs
    this.speed = ""; // last generation's decode speed, e.g. "48 tok/s"
    if (checking()) return;
    cx.timer.every(4000, (cx) => {
      if (window()?.visible !== false) this.poll(cx);
    });
    this.poll(cx);
    cx.spawn(async (cx) => {
      for (;;) {
        const c = await nextCommand();
        const name = typeof c === "string" ? c : c?.command ?? c?.name;
        if (name === "mtplx.start") this.act("start", cx);
        else if (name === "mtplx.stop") this.act("stop", cx);
        else if (name === "mtplx.toggle") this.act(this.state === "stopped" || this.state === "unknown" ? "start" : "stop", cx);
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
      if (next === "running") {
        try {
          this.speed = (await exec(script(), ["last-speed"], { timeout: 5000 })).stdout.trim();
        } catch (_e) {}
      } else this.speed = "";
      const prev = this.state;
      this.state = next;
      // Tell me when it comes up or goes away on its own (not just through this bar).
      if (prev === "loading" && next === "running" && !this.busy) notify({ title: "MTPLX server is up", level: "success", timeout: 4000 });
      if (prev === "running" && next === "stopped" && !this.busy) notify({ title: "MTPLX server stopped", level: "warning", timeout: 6000 });
      cx.notify();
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
      const last = (r.stderr || r.stdout).trim().split("\n").pop();
      if (r.code !== 0) notify({ title: `MTPLX ${action} failed`, body: last, level: "error" });
      else notify({ title: action === "start" ? "MTPLX server is up" : "MTPLX server stopped", level: "success", timeout: 4000 });
      this.poll(cx);
    });
  }

  render(cx) {
    const t = theme();
    const s = this.state;
    // Not configured on this machine (no ~/.config/mtplx/env): show nothing.
    if (s === "disabled") return div().size_full().bg(t.chrome);
    const down = s === "unreachable" || s === "unauthorized";
    const color = s === "running" ? t.done : s === "loading" ? t.working : down ? t.blocked : t.dim;
    const label = this.busy === "stopping" ? "MTPLX stopping…"
      : s === "running" ? "MTPLX running"
      : s === "loading" ? "MTPLX loading…"
      : s === "stopped" ? "MTPLX stopped"
      : s === "unreachable" ? "MTPLX unreachable"
      : s === "unauthorized" ? "MTPLX token rejected"
      : "MTPLX …";
    const action = s === "running" || s === "loading" ? "Stop" : "Start";
    const dot = div().size(8).rounded_full().bg(color);
    return h_flex().size_full().bg(t.chrome).border_t(1).border_color(t.border).px(10).gap(8).items_center().text_size(12)
      .child(s === "loading" ? dot.loop("opacity", { from: 0.35, to: 1, period: 1000 }) : dot)
      .child(div().text_color(s === "running" ? t.foreground : down ? t.blocked : t.muted).child(label))
      .when(s === "running" && this.speed, (el) => el.child(div().text_color(t.dim).child(`· ${this.speed}`)))
      .when(s !== "unknown" && !down && !this.busy, (el) =>
        el.child(div().id("mtplx-toggle").px(8).py(2).rounded(5).text_color(t.muted).cursor_pointer()
          .hover((h) => h.bg(t.hover).text_color(t.foreground))
          .on_click((_e, cx) => this.act(action.toLowerCase(), cx)).child(action)));
  }
}
