// MTPLX local LLM in pi.
//  - Registers the "mtplx" provider at startup. Its URL comes from `mtplx-server.sh url` (this machine's own
//    Tailscale address on the server, $MTPLX_SERVER_HOST / env file / atuin kv on a client), so no address is
//    committed anywhere. Every machine is a client by default; with MTPLX_ROLE=none nothing is registered.
//  - /mtplx start|stop|restart|status controls the server via ~/scripts/mtplx-server.sh.
//  - Auto-starts the server when the mtplx model is selected (or active at session start).
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { homedir } from "node:os";
import { join } from "node:path";

const SCRIPT = join(homedir(), "scripts", "mtplx-server.sh");
const PROVIDER = "mtplx";

export default async function (pi: ExtensionAPI) {
  const run = (action: string) => pi.exec(SCRIPT, [action], { timeout: 300_000 });

  // `url` never touches the network, so this doesn't slow pi's startup when the server is off.
  let registerError = "";
  try {
    const r = await pi.exec(SCRIPT, ["url"], { timeout: 10_000 });
    const baseUrl = r.stdout.trim();
    if (r.code === 0 && baseUrl) {
      pi.registerProvider(PROVIDER, {
        name: "MTPLX (local Qwen)",
        baseUrl,
        // The shared secret: local file, $MTPLX_TOKEN, or atuin kv (see mtplx-server.sh token).
        apiKey: "!$HOME/scripts/mtplx-server.sh token",
        api: "openai-completions",
        models: [
          {
            type: "chat",
            id: "mtplx-qwen4-35b-a3b-bare-speed",
            name: "Qwen 4 35B (MTPLX)",
            reasoning: true,
            // Pi sends nothing for "off", and the server's default is thinking on ("auto"): say "off" explicitly.
            thinkingLevelMap: { off: "off" },
            input: ["text", "image"],
            cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
            contextWindow: 131072,
            maxTokens: 16384,
            // Qwen's recommended sets: thinking (default) vs non-thinking (`/thinking off`).
            samplingParams: { temperature: 1.0, top_p: 0.95, top_k: 20, min_p: 0.0, presence_penalty: 0.0, repetition_penalty: 1.0 },
            samplingParamsByThinkingLevel: { off: { temperature: 0.7, top_p: 0.8, presence_penalty: 1.5 } },
          },
        ],
      });
    } else {
      registerError = (r.stderr || r.stdout).trim();
    }
  } catch (e) {
    registerError = String(e);
  }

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
    // A machine with a role but no known host: say so instead of silently having no model.
    if (registerError && !/disabled/.test(registerError)) ctx.ui.notify(`MTPLX provider not registered: ${registerError}`, "warning");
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
