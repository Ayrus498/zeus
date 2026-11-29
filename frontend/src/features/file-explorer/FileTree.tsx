import { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronRight, File as FileIcon, Folder, Globe, RefreshCw } from "lucide-react";
import { api } from "../../services/api";
import type { TreeNode } from "../../services/types";
import { useApp } from "../../stores/app";
import { cn } from "../../lib/utils";
import { ContextMenu } from "../../components/ui/contextmenu";
import { ConfirmDialog, type ConfirmRequest } from "../../components/ui/confirm";
import { useBrowser } from "../tools/browser/browserStore";
import { isBrowsable } from "../tools/browser/url";
import { buildMenu, copyText, join, type FileActions } from "./fileMenu";
import { NameDialog, type NameRequest } from "./NameDialog";

const BADGE = { created: ["A", "text-ok"], modified: ["M", "text-warn"], deleted: ["D", "text-danger"] } as const;

type OnMenu = (node: TreeNode | null, e: React.MouseEvent) => void;

function Dir({ pid, node, depth, status, version, onMenu, onOpenBrowser, selected, onSelect }: { pid: number; node: TreeNode; depth: number; status: Map<string, keyof typeof BADGE>; version: number;
  onMenu: OnMenu; onOpenBrowser: (path: string) => void; selected: string | null; onSelect: (path: string) => void }) {
  const [open, setOpen] = useState<boolean>(false);
  const [kids, setKids] = useState<TreeNode[] | null>(null);
  const { setOpenFile } = useApp();
  const load = useCallback(() => api.tree(pid, node.path).then(setKids).catch(() => setKids([])), [pid, node.path]);
  useEffect(() => { if (open) void load(); }, [open, version, load]);
  const st = status.get(node.path);
  const web = !node.is_dir && isBrowsable(node.path);
  return (
    <div>
      <div className={cn("group flex items-center rounded hover:bg-surface-2", selected === node.path && "bg-surface-2")} data-testid="tree-row" data-path={node.path} onContextMenu={(e) => { onSelect(node.path); onMenu(node, e); }}>
        <button className="flex min-w-0 flex-1 cursor-pointer items-center gap-1 rounded px-1 py-0.5 text-left text-[13px]" style={{ paddingLeft: depth * 12 + 4 }} data-testid="tree-item"
          onClick={() => { onSelect(node.path); if (node.is_dir) setOpen(!open); else setOpenFile({ path: node.path, mode: st === "modified" || st === "created" ? "diff" : "file" }); }}>
          {node.is_dir ? (open ? <ChevronDown size={13} /> : <ChevronRight size={13} />) : <span className="w-[13px]" />}
          {node.is_dir ? <Folder size={13} className="shrink-0 text-accent" /> : <FileIcon size={13} className="shrink-0 text-muted" />}
          <span className={cn("truncate", st === "created" && "text-ok", st === "modified" && "text-warn")}>{node.name}</span>
          {st && <span className={cn("ml-auto pr-1 font-mono text-[10px]", BADGE[st][1])}>{BADGE[st][0]}</span>}
        </button>
        {web && <button type="button" className="mr-1 grid h-5 w-5 shrink-0 cursor-pointer place-items-center rounded text-muted hover:bg-border hover:text-accent" aria-label={`Open ${node.name} in the browser`}
          title="Open in the Browser tool" data-testid="open-in-browser" onClick={() => onOpenBrowser(node.path)}><Globe size={12} /></button>}
      </div>
      {open && kids?.map((k) => <Dir key={k.path} pid={pid} node={k} depth={depth + 1} status={status} version={version} onMenu={onMenu} onOpenBrowser={onOpenBrowser} selected={selected} onSelect={onSelect} />)}
    </div>
  );
}

export function FileTree() {
  const { project, treeVersion, changes, bump, refreshChanges, openFile, setOpenFile, notify, perms } = useApp();
  const [roots, setRoots] = useState<TreeNode[]>([]);
  const [menu, setMenu] = useState<{ x: number; y: number; node: TreeNode | null } | null>(null);
  const [apps, setApps] = useState<{ path: string; list: { id: string; name: string }[] | null }>({ path: "", list: null });
  const [selected, setSelected] = useState<string | null>(null);
  const [naming, setNaming] = useState<NameRequest | null>(null);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  useEffect(() => { if (project) api.tree(project.id).then(setRoots).catch(() => setRoots([])); }, [project, treeVersion]);
  if (!project) return <div className="p-4 text-xs text-muted">No project open.</div>;
  if (project.scratch) return <div className="p-4 text-xs text-muted" data-testid="no-folder-note">No folder selected. Files this chat creates are saved in a folder of its own (its path is shown under the prompt box); choose a folder of your own with the folder button there.</div>;
  const pid = project.id;
  const fail = (e: unknown) => notify(String(e instanceof Error ? e.message : e), "error");
  const closeIfOpen = (path: string) => { if (openFile && (openFile.path === path || openFile.path.startsWith(path + "/"))) setOpenFile(null); };
  const changed = () => { bump(); void refreshChanges(); };
  const actions: FileActions = {
    open: (n) => setOpenFile({ path: n.path, mode: "file" }),
    openInBrowser: (p) => { if (!useBrowser.getState().openFile(p, project.path)) notify("This file cannot be shown in the browser.", "error"); },
    reveal: (p) => void api.osAction(pid, p, "reveal").catch(fail),
    openDefault: (p) => void api.osAction(pid, p, "open").catch(fail),
    openWith: (p, app) => void api.osAction(pid, p, "app", app).catch(fail),
    copy: (t) => void copyText(t).then((ok) => notify(ok ? "Path copied." : "Could not copy to the clipboard.", ok ? "info" : "error")),
    loadApps: (p) => { if (apps.path === p) return; setApps({ path: p, list: null }); void api.osApps(pid, p).then((r) => setApps({ path: p, list: r.apps })).catch(() => setApps({ path: p, list: [] })); },
    refresh: changed,
    newFile: (dir) => setNaming({ title: "New file", label: dir ? `In ${dir}/` : "In the project folder", confirmLabel: "Create", allowSlash: true,
      onSubmit: (name) => api.fsOp(pid, "create_file", join(dir, name)).then((r) => { changed(); setSelected(r.path); setOpenFile({ path: r.path, mode: "file" }); }).catch(fail) }),
    newFolder: (dir) => setNaming({ title: "New folder", label: dir ? `In ${dir}/` : "In the project folder", confirmLabel: "Create", allowSlash: true,
      onSubmit: (name) => api.fsOp(pid, "create_folder", join(dir, name)).then(() => changed()).catch(fail) }),
    rename: (n) => setNaming({ title: `Rename ${n.is_dir ? "folder" : "file"}`, label: n.path, initial: n.name, confirmLabel: "Rename",
      onSubmit: (name) => { if (name === n.name) return; api.fsOp(pid, "rename", n.path, name).then((r) => { closeIfOpen(n.path); setSelected(r.path); changed(); }).catch(fail); } }),
    remove: (n) => setConfirm({ title: `Delete ${n.name}?`, confirmLabel: "Delete",
      description: `${n.is_dir ? "The folder and everything in it" : "The file"} moves to the trash when your system has one; otherwise it is removed for good.`,
      onConfirm: () => api.fsOp(pid, "delete", n.path).then((r) => { closeIfOpen(n.path); changed(); notify(r.trashed ? `${n.name} moved to the trash.` : `${n.name} deleted.`); }).catch(fail) }),
  };
  const readOnly = perms?.mode === "read_only";
  const onMenu = (node: TreeNode | null, e: React.MouseEvent) => { e.preventDefault(); e.stopPropagation(); setMenu({ x: e.clientX, y: e.clientY, node }); };
  const selNode = (): TreeNode | null => { const el = selected ? document.querySelector<HTMLElement>(`[data-testid=tree-row][data-path="${CSS.escape(selected)}"]`) : null; return el && selected ? { name: selected.split("/").pop() ?? selected, path: selected, is_dir: !!el.querySelector("svg.lucide-folder"), symlink: false } : null; };
  const onKey = (e: React.KeyboardEvent) => {                                         // F2 renames and Delete deletes the selected item
    const n = (e.target as HTMLElement).closest("input,textarea") ? null : selNode();
    if (n && !readOnly && e.key === "F2") { e.preventDefault(); actions.rename(n); }
    if (n && !readOnly && e.key === "Delete") { e.preventDefault(); actions.remove(n); }
  };
  const status = new Map(changes.map((c) => [c.path, c.status] as const));
  const deleted = changes.filter((c) => c.status === "deleted");
  return (
    <div className="min-h-full p-2" onContextMenu={(e) => onMenu(null, e)} onKeyDown={onKey} data-testid="file-tree">
      <div className="mb-1 flex items-center justify-between px-1 text-[11px] uppercase tracking-wide text-muted">{project.name}
        <button aria-label="Refresh" className="cursor-pointer rounded p-1 hover:bg-surface-2" onClick={() => { bump(); void refreshChanges(); }}><RefreshCw size={12} /></button></div>
      {roots.map((n) => <Dir key={n.path} pid={pid} node={n} depth={0} status={status} version={treeVersion} onMenu={onMenu} onOpenBrowser={actions.openInBrowser} selected={selected} onSelect={setSelected} />)}
      {!roots.length && <div className="px-2 py-2 text-xs text-muted">Empty folder.</div>}
      {deleted.map((d) => <button key={d.path} className="block w-full cursor-pointer px-2 py-0.5 text-left text-[13px] text-danger line-through" onClick={() => useApp.getState().setOpenFile({ path: d.path, mode: "diff" })}>{d.path}</button>)}
      {menu && <ContextMenu x={menu.x} y={menu.y} onClose={() => setMenu(null)}
        items={buildMenu(menu.node, actions, { root: project.path, apps: menu.node && apps.path === menu.node.path ? apps.list : null, loading: !!menu.node && apps.path === menu.node.path && apps.list === null, readOnly })} />}
      <NameDialog request={naming} onClose={() => setNaming(null)} />
      <ConfirmDialog request={confirm} onClose={() => setConfirm(null)} />
    </div>
  );
}
