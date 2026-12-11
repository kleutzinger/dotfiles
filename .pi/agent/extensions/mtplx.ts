// /mtplx start|stop|restart|status — controls the local MTPLX server via ~/scripts/mtplx-server.sh.
// Also auto-starts the server when the mtplx provider's model is selected (or active at session start).
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { homedir } from "node:os";
import { join } from "node:path";

const SCRIPT = join(homedir(), "scripts", "mtplx-server.sh");
const PROVIDER = "mtplx";

export default function (pi: ExtensionAPI) {
  const run = (action: string) => pi.exec(SCRIPT, [action], { timeout: 300_000 });

  async function ensureRunning(ctx: any) {
    const state = (await run("state")).stdout.trim();
    if (state === "running" || state === "loading" || state === "disabled") return; // disabled: no role on this machine
    if (state === "unreachable" || state === "unauthorized") {
      ctx.ui.notify(`MTPLX server ${state}`, "error");
      return;
    }
    ctx.ui.setStatus("mtplx", "MTPLX: starting…");
    const r = await run("start");
    ctx.ui.setStatus("mtplx", r.code === 0 ? "MTPLX: running" : undefined);
    ctx.ui.notify(r.code === 0 ? "MTPLX server started" : `MTPLX failed: ${r.stderr || r.stdout}`, r.code === 0 ? "info" : "error");
  }

  pi.on("session_start", async (_e, ctx) => {
    if (ctx.model?.provider === PROVIDER) await ensureRunning(ctx);
  });
  pi.on("model_select", async (e, ctx) => {
    if (e.model?.provider === PROVIDER) await ensureRunning(ctx);
  });

  pi.registerCommand("mtplx", {
    description: "MTPLX server: start | stop | restart | status",
    handler: async (args, ctx) => {
      const action = (args || "status").trim().split(/\s+/)[0];
      if (!["start", "stop", "restart", "status"].includes(action)) {
        ctx.ui.notify("usage: /mtplx start|stop|restart|status", "warning");
        return;
      }
      ctx.ui.setStatus("mtplx", `MTPLX: ${action}…`);
      const r = await run(action);
      const out = (r.stdout || r.stderr).trim().split("\n").pop() || "";
      ctx.ui.setStatus("mtplx", action === "stop" || (action === "status" && r.code !== 0) ? undefined : "MTPLX: running");
      ctx.ui.notify(out, r.code === 0 ? "info" : "error");
    },
  });
}
