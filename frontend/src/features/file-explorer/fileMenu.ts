import type { MenuEntry } from "../../components/ui/contextmenu";
import type { TreeNode } from "../../services/types";
import { isBrowsable } from "../tools/browser/url";

/** What the file tree can do; FileTree supplies them (they call the backend and refresh the tree). Kept apart from the menu so the menu is plain data. */
export interface FileActions {
  open(node: TreeNode): void;
  openInBrowser(path: string): void;
  reveal(path: string): void;
  openDefault(path: string): void;
  openWith(path: string, app: string): void;
  copy(text: string): void;
  newFile(dir: string): void;
  newFolder(dir: string): void;
  rename(node: TreeNode): void;
  remove(node: TreeNode): void;
  refresh(): void;
  loadApps(path: string): void;
}

export interface MenuState { root: string; apps: { id: string; name: string }[] | null; loading: boolean; readOnly: boolean }

export const dirOf = (path: string): string => (path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "");
export const join = (dir: string, name: string): string => (dir ? `${dir}/${name}` : name);

/** The right-click menu of a file or folder (`node`), or of the empty area of the tree (null). */
export function buildMenu(node: TreeNode | null, a: FileActions, s: MenuState): MenuEntry[] {
  const dir = node ? (node.is_dir ? node.path : dirOf(node.path)) : "";
  const create: MenuEntry[] = [
    { label: "New file…", onSelect: () => a.newFile(dir), disabled: s.readOnly, testId: "ctx-new-file" },
    { label: "New folder…", onSelect: () => a.newFolder(dir), disabled: s.readOnly, testId: "ctx-new-folder" },
  ];
  if (!node) {
    return [...create, "separator",
      { label: "Open project folder in file explorer", onSelect: () => a.reveal(""), testId: "ctx-reveal" },
      { label: "Copy project path", onSelect: () => a.copy(s.root), testId: "ctx-copy-path" },
      { label: "Refresh", onSelect: a.refresh, testId: "ctx-refresh" }];
  }
  const withApps: MenuEntry = {
    label: "Open with", testId: "ctx-open-with", loading: s.loading, onOpen: () => a.loadApps(node.path),
    children: [{ label: "Default application", onSelect: () => a.openDefault(node.path), testId: "ctx-open-default" },
      ...(s.apps ?? []).map((p) => ({ label: p.name, onSelect: () => a.openWith(node.path, p.id), testId: `ctx-app-${p.id}` }))],
  };
  const items: MenuEntry[] = [];
  if (!node.is_dir) {
    items.push({ label: "Open", onSelect: () => a.open(node), testId: "ctx-open" });
    if (isBrowsable(node.path)) items.push({ label: "Open in browser", onSelect: () => a.openInBrowser(node.path), testId: "ctx-open-browser" });
  }
  items.push({ label: "Open in file explorer", onSelect: () => a.reveal(node.path), testId: "ctx-reveal" });
  if (!node.is_dir) items.push(withApps);
  if (node.is_dir) items.push("separator", ...create);
  items.push("separator",
    { label: "Copy path", onSelect: () => a.copy(`${s.root.replace(/\/+$/, "")}/${node.path}`), testId: "ctx-copy-path" },
    { label: "Copy relative path", onSelect: () => a.copy(node.path), testId: "ctx-copy-rel" },
    "separator",
    { label: "Rename…", onSelect: () => a.rename(node), disabled: s.readOnly, hint: "F2", testId: "ctx-rename" },
    { label: "Delete", onSelect: () => a.remove(node), disabled: s.readOnly, danger: true, hint: "Del", testId: "ctx-delete" });
  return items;
}

/** Copy to the clipboard; the webview may not allow navigator.clipboard, so fall back to a hidden textarea. */
export async function copyText(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* fall through */ }
  const t = document.createElement("textarea");
  t.value = text; t.style.position = "fixed"; t.style.opacity = "0";
  document.body.appendChild(t); t.select();
  try { return document.execCommand("copy"); } finally { t.remove(); }
}
