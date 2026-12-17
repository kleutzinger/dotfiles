// dnd: statusbar button + popup that mutes Herdr's alert sounds on every instance.
// Mutes by setting sounds.enabled=false in settings.json (Herdr applies it live), here and on every
// machine herdr-core can reach. sounds.dnd_until (ms epoch, 0 = until turned off) records when to
// switch back; sounds.dnd_prev remembers whether sounds were on before, so turning DND off restores that.
// Remote machines are only changed while this app is running to lift it (it checks every few seconds).
import { View, div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { theme, props, run, machines, appHome, exec, readTextFile, writeTextFile, openOverlay, closeOverlay, notify, checking, nextCommand } from "herdr";

const TEXT = 12;
const DURATIONS = [
  ["30 minutes", 30],
  ["1 hour", 60],
  ["2 hours", 120],
  ["4 hours", 240],
  ["Until I turn it off", 0],
];

const REMOTE_PY = `
import json, os, sys
on = sys.argv[1] == "on"; until = int(sys.argv[2])
p = os.path.expanduser("~/.config/herdr-app/settings.json")
d = json.load(open(p)) if os.path.exists(p) else {}
s = d.setdefault("sounds", {})
if on:
    if "dnd_until" not in s: s["dnd_prev"] = s.get("enabled", True)
    s["enabled"] = False; s["dnd_until"] = until
else:
    s["enabled"] = s.pop("dnd_prev", True); s.pop("dnd_until", None)
os.makedirs(os.path.dirname(p), exist_ok=True)
json.dump(d, open(p + ".tmp", "w"), indent=2); os.replace(p + ".tmp", p)
`;

// settings() only reports the keys Herdr knows, so read dnd_until from the file. null = off.
let cached = null;
const dndUntil = () => cached;
async function refresh() {
  try {
    const s = JSON.parse((await readTextFile(`${appHome()}/settings.json`)) ?? "{}").sounds;
    cached = s && s.enabled === false && typeof s.dnd_until === "number" ? s.dnd_until : null;
  } catch (_e) {}
}

async function patchLocal(on, until) {
  const path = `${appHome()}/settings.json`;
  const text = await readTextFile(path);
  const d = text ? JSON.parse(text) : {};
  const s = { ...(d.sounds ?? {}) };
  if (on) {
    if (s.dnd_until === undefined) s.dnd_prev = s.enabled !== false;
    s.enabled = false;
    s.dnd_until = until;
  } else {
    s.enabled = s.dnd_prev ?? true;
    delete s.dnd_prev;
    delete s.dnd_until;
  }
  await writeTextFile(path, JSON.stringify({ ...d, sounds: s }, null, 2) + "\n", text);
}

let applying = false;
// minutes: >0 for that long, 0 for until turned off. on=false turns it off.
async function apply(on, minutes = 0, quiet = false) {
  if (applying) return;
  applying = true;
  const until = minutes > 0 ? Date.now() + minutes * 60000 : 0;
  const failed = [];
  try {
    try {
      await patchLocal(on, until);
    } catch (e) {
      notify({ title: "Do not disturb failed", body: String(e), level: "error" });
      return;
    }
    const remotes = machines().filter((m) => m.name);
    await Promise.all(remotes.map(async (m) => {
      try {
        const r = await exec("python3", ["-c", REMOTE_PY, on ? "on" : "off", String(until)], { on: m.name, timeout: 20000 });
        if (r.code !== 0) failed.push(m.name);
      } catch (_e) {
        failed.push(m.name);
      }
    }));
    if (failed.length) notify({ title: "Do not disturb: couldn't reach " + failed.join(", "), body: "Those machines keep their current sound setting.", level: "warning", timeout: 6000 });
    else if (!quiet) notify({ title: on ? "Do not disturb on" : "Do not disturb off", level: "success", timeout: 2500 });
  } finally {
    applying = false;
  }
}

function left(until) {
  const m = Math.ceil((until - Date.now()) / 60000);
  if (m <= 0) return "<1m";
  return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m`;
}

export default class Dnd extends View {
  init(_p, cx) {
    if (checking() || props()?.overlay) return;
    const tick = (cx) => cx.spawn(async (cx) => {
      await refresh();
      const u = dndUntil();
      if (u && Date.now() >= u) await apply(false, 0, true).then(refresh);
      cx.notify();
    });
    cx.timer.every(3000, tick);
    tick(cx);
    cx.spawn(async (cx) => {
      for (;;) {
        const name = String(await nextCommand()).replace(/^dnd[.:]/, "");
        if (name === "off") apply(false);
        else if (/^\d+$/.test(name)) apply(true, Number(name));
        await refresh();
        cx.notify();
      }
    });
  }

  menu(cx) {
    const t = theme();
    const on = dndUntil() !== null;
    // Hand the work to the bar's copy (palette commands reach it); this popup closes right away.
    const pick = (cmd) => (_e, cx) => { const id = props().overlay; run(cmd, {}); closeOverlay(id); };
    const row = (id, label, cmd, color) => h_flex().id(id).h(28).px(10).items_center().rounded(6).text_size(13)
      .text_color(color ?? t.foreground).cursor_pointer().hover((s) => s.bg(t.hover)).on_click(pick(cmd)).child(label);
    const col = v_flex().size_full().p(6).gap(1).rounded(8).bg(t.popover)
      .child(div().px(10).h(24).flex().items_center().text_size(11).text_color(t.dim).child("Mute alert sounds on all machines for…"));
    DURATIONS.forEach(([label, min]) => col.child(row(`d${min}`, label, `dnd.${min}`)));
    if (on) col.child(div().h(1).my(3).bg(t.border)).child(row("off", "Turn off", "dnd.off", t.blocked));
    return col;
  }

  render(cx) {
    if (props()?.overlay) return this.menu(cx);
    const t = theme();
    const until = dndUntil();
    const on = until !== null;
    const label = on ? (until === 0 ? "DND · on" : `DND · ${left(until)} left`) : "Do not disturb";
    const color = on ? t.working : t.dim;
    return h_flex().size_full().bg(t.chrome).border_t(1).border_color(t.border).pl(4).pr(10).items_center().text_size(TEXT)
      .child(h_flex().id("dnd-toggle").gap(6).px(8).py(2).rounded(5).items_center().text_size(TEXT).text_color(on ? t.working : t.dim)
                .cursor_pointer().hover((h) => h.bg(t.hover).text_color(on ? t.working : t.foreground))
        .tooltip(on ? "Do not disturb is on, so alert sounds are muted. Click to change or turn off." : "Mute alert sounds on all machines")
        .on_click((_e, cx) => openOverlay({ mod: "dnd", kind: "popup", width: 250, height: on ? 232 : 196, props: { on } }))
        .child(on ? div().size(8).rounded_full().flex_none().bg(color) : div().size(8).rounded_full().flex_none().bg(color))
        .child(label));
  }
}
