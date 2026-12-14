// tailscale-footer: herdr-app 0.1.15 defaults/mods/workspace-chrome, whose
// sidebar footer Add machine opens tailscale-machines instead of machine-add.
import { View, div, image, svg } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { theme, run, props, window, shared, setShared, updates, layout, spaces, checking } from "herdr";

function find(node, id) {
  if (node?.id === id) return node;
  for (const child of node?.children ?? []) {
    const found = find(child, id);
    if (found) return found;
  }
  return null;
}

// The sidebar's rail goes by its width, not a flag: dragging its edge narrows it too.
const narrow = () => (find(layout(), "sidebar")?.size?.px ?? Infinity) < 160;

// To the rail (on macOS wide enough for the traffic lights), or back to the width it had.
function toggleSidebar() {
  const width = find(layout(), "sidebar")?.size?.px;
  if (!narrow()) setShared("sidebar.width", width);
  // Mods edited before the rail went by width still read the flag.
  setShared("sidebar.collapsed", !narrow());
  run("layout.resize", { id: "sidebar", px: narrow() ? (shared("sidebar.width") ?? 268) : window()?.platform === "macos" ? 76 : 44 });
}

const shownPanel = (panel, body) => (panel && !panel.hidden ? body?.active ?? null : null);
const savedPanels = () => { try { const p = JSON.parse(localStorage.getItem("panels") ?? "{}"); if (p && typeof p === "object" && !Array.isArray(p)) return p; } catch {} return {}; };

export default class WorkspaceChrome extends View {
  savePanel(space, value) {
    const panels = savedPanels();
    if (checking() || panels[space] === value) return;
    localStorage.setItem("panels", JSON.stringify({ ...panels, [space]: value }));
  }
  showPanel(value, cx) {
    const pending = { want: value };
    this.pending = pending;
    cx.timer.after(1000, cx => { if (this.pending !== pending) return; this.pending = null; cx.notify(); });
    if (value) { run("layout.select", { stack: "panel-body", child: value }); run("layout.show", { id: "panel" }); }
    else run("layout.hide", { id: "panel" });
  }
  // The open panel is remembered per space and restored on a space switch.
  syncPanel(space, panel, body, cx) {
    if (!space || !panel) return;
    const now = shownPanel(panel, body);
    const stored = savedPanels()[space.id];
    if (space.id !== this.space) {
      const switching = this.space !== undefined;
      this.space = space.id;
      this.pending = null;
      const want = stored === "files" || stored === "changes" ? stored : null;
      if (switching && want !== now) { this.showPanel(want, cx); return; }
    }
    if (this.pending && this.pending.want !== now) return;
    this.pending = null;
    this.savePanel(space.id, now);
  }

  button(id, label, action) {
    const t = theme();
    return div().id(id).size(26).flex_none().flex().items_center().justify_center().rounded(6).text_color(t.muted).hover(s => s.bg(t.hover).text_color(t.foreground))
      .on_mouse_down("left", (_e, cx) => cx.stop_propagation()).on_click(action).child(label);
  }
  render(cx) {
    const t = theme();
    const collapsed = narrow();
    if (props()?.footer) {
      const space = spaces().find(p => p.active);
      const panel = find(layout(), "panel"), body = find(layout(), "panel-body");
      this.syncPanel(space, panel, body, cx);
      const { app } = updates();
      const key = (id, icon, label, on, dim, action) => h_flex().id(id).relative().h(28).flex_1().min_w(0).px(8).gap(7).items_center().rounded(8)
        .when(collapsed, el => el.w(32).flex_none().px(0).justify_center().tooltip(label))
        .when(on, el => el.bg(t.selected))
        .text_color(on ? t.foreground : dim ? t.dim : t.muted).hover(s => s.bg(t.hover).text_color(t.foreground)).cursor_pointer()
        .on_click(action).child(svg(`mods/keypad-footer/${icon}.svg`).size(14))
        .when(!collapsed, el => el.child(div().min_w(0).truncate().child(label)));
      const panelKey = (id, icon, label) => {
        const on = shownPanel(panel, body) === id;
        return key(`panel-${id}`, icon, label, on, false, (_e, cx) => { if (space) this.savePanel(space.id, on ? null : id); this.showPanel(on ? null : id, cx); });
      };
      const dot = div().absolute().top(4).right(5).size(6).rounded_full().bg(t.accent);
      const settings = key("settings", "settings", "Settings", false, false, () => run("app.settings"))
        .when(Boolean(app.ready || app.available), el => el.child(dot));
      const add = key("machine", "plus", "Add machine", false, true, () => run("mod.open", { name: "tailscale-machines" }));
      const pair = (a, b) => h_flex().gap(4).when(collapsed, el => el.flex_col().items_center()).child(a).child(b);
      return v_flex().size_full().bg(t.chrome).border_t(1).border_color(t.border).p(8).gap(4).text_size(13)
        .when(collapsed, el => el.px(0).items_center())
        .child(pair(panelKey("files", "files", "Files"), panelKey("changes", "changes", "Changes")))
        .child(pair(settings, add));
    }
    return h_flex().size_full().bg(t.chrome).pl(collapsed ? 6 : 14).pr(10).gap(4).items_center().text_size(13.5)
      .when(window()?.platform === "macos" && !window()?.fullscreen && !collapsed, el => el.pl(76))
      .when(!collapsed, el => el.child(h_flex().flex_1().gap(8).items_center().child(image("frame/welcome/herdr.png").size(20).rounded(5)).child(div().font_semibold().text_color(t.foreground).child("Herdr"))))
      .when(!collapsed, el => el.child(this.button("search", svg("mods/keypad-footer/search.svg").size(15), () => run("mod.open", { name: "picker" }))))
      // On the macOS rail the traffic lights fill the row; the agents list's » unfolds it.
      .when(!(collapsed && window()?.platform === "macos"), el => el.child(this.button("sidebar-toggle", svg("mods/keypad-footer/sidebar.svg").size(15), toggleSidebar)));
  }
}
