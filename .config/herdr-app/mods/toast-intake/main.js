// toast-intake: chosen with `"toast": "toast-intake"` on a layout's root. Herdr opens this mod
// for every notification (its own and every notify()); it files the notification into shared
// state for `toast-host` (a floating block, top right) and closes itself at once.
import { View, div } from "gpui-kit";
import { props, closeOverlay, shared, setShared, checking } from "herdr";

const DEFAULT_MS = 6000;

export default class ToastIntake extends View {
  init(_props, _cx) {
    if (checking()) return;
    const p = props() ?? {};
    const item = {
      id: String(p.overlay ?? Math.random()),
      title: p.title ?? "",
      body: p.body ?? "",
      level: p.level ?? "info",
      icon: p.icon ?? null,
      action: p.action ?? null,
      expires: Date.now() + (typeof p.timeout === "number" ? p.timeout : DEFAULT_MS),
    };
    setShared("toasts", [...(shared("toasts") ?? []), item].slice(-6));
    closeOverlay(p.overlay);
  }

  render(_cx) {
    return div();
  }
}
