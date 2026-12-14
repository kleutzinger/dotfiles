// One tab label for both the sidebar and the tab bar (a copy lives in each mod:
// mods/sheet-side-tabs/tablabel.js and mods/sheet-tabs-labels/tablabel.js — keep them the same).
//
// A name the person gave stays. Otherwise an agent shows its live title (its session),
// an idle shell its folder, anything else the program running. `detail` is the dim
// text the sidebar adds after it: the folder, or for a shell the branch when not main/master.

// Drops a status glyph, keeps a leading bracket or quote (as Herdr's agents list does).
const clean = (s) => (s ?? "").replace(/^[^\p{L}\p{N}\p{Ps}\p{Pi}]+/u, "").replace(/^\[ [!.] \] /, "").trim();

// "~" at home, else the folder's last part.
export function folderName(cwd) {
  if (!cwd) return null;
  const path = cwd.replace(/\/+$/, "") || "/";
  if (/^(\/home\/[^/]+|\/Users\/[^/]+|\/root)$/.test(path)) return "~";
  return path === "/" ? "/" : path.split("/").pop();
}

// The pane a tab is labelled by: its agent if it has one, else its first terminal.
export function leadPane(tabId, ps) {
  return ps.find(p => p.tab === tabId && p.program?.agent)
    ?? ps.find(p => p.tab === tabId && p.terminal)
    ?? ps.find(p => p.tab === tabId);
}

function agentTitle(lead) {
  if (!lead?.program?.agent) return null;
  const live = clean(lead.title);
  const prog = lead.program.name;
  const path = /^[~/]|^[A-Za-z]:\\/.test((lead.title ?? "").replace(/^[^\p{L}\p{N}~/]+/u, ""));
  const telling = live && live !== lead.terminal && live !== prog && !path && !live.includes("@") && live.toLowerCase() !== lead.program.key;
  return telling ? live : null;
}

export function tabLabel(tab, lead) {
  const folder = folderName(lead?.cwd);
  const branch = lead?.branch && lead.branch !== "main" && lead.branch !== "master" ? lead.branch : null;
  const prog = lead?.program?.name || null;
  const idle = !lead || !lead.terminal || lead.program?.shell;
  if (tab.named) return { label: tab.name, detail: idle ? folder : prog };
  if (idle) return { label: folder ?? lead?.title ?? `Tab ${tab.index}`, detail: branch };
  const title = agentTitle(lead);
  if (title) return { label: title, detail: folder ? `${prog} · ${folder}` : prog };
  return { label: prog ?? folder ?? `Tab ${tab.index}`, detail: folder };
}
