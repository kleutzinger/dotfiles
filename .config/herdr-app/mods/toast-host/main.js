// toast-host: draws the notifications filed by `toast-intake`. Put it in a layout as a floating
// block with edge "right", align "start" (top right). Renders nothing while there are none.
import { View, div, image } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { run, theme, shared, setShared, checking } from "herdr";

const DOT = { error: "blocked", warning: "working", success: "done", info: "accent" };

export default class ToastHost extends View {
  init(_props, cx) {
    if (checking()) return;
    // Expire old ones. Only writes shared state when something actually expired.
    cx.timer.every(500, () => {
      const list = shared("toasts") ?? [];
      const now = Date.now();
      const keep = list.filter((x) => x.expires > now);
      if (keep.length !== list.length) setShared("toasts", keep);
    });
  }

  dismiss(id) {
    setShared("toasts", (shared("toasts") ?? []).filter((x) => x.id !== id));
  }

  render(_cx) {
    const list = shared("toasts") ?? [];
    if (!list.length) return div();
    const t = theme();
    return v_flex().w(340).gap(2).children(
      list.map((x) =>
        h_flex().id(`toast-${x.id}`).px(10).py(8).gap(10).items_center().rounded(6).cursor_pointer()
          .hover((s) => s.bg(t.hover))
          .on_click(() => {
            if (x.action?.name) run(x.action.name, x.action.args ?? {});
            this.dismiss(x.id);
          })
          .child(x.icon ? image(x.icon).w(18).h(18).flex_none() : div().size(8).rounded(4).flex_none().bg(t[DOT[x.level] ?? "accent"]))
          .child(
            v_flex().flex_1().overflow_hidden()
              .child(div().truncate().font_semibold().text_size(13).text_color(t.foreground).child(x.title))
              .when(Boolean(x.body), (el) => el.child(div().truncate().text_size(12).text_color(t.muted).child(String(x.body).split("\n", 1)[0])))
          )));
  }
}
