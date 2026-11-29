import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import { cn } from "../../lib/utils";

export interface MenuItem {
  label: string; icon?: ReactNode; hint?: string; danger?: boolean; disabled?: boolean; testId?: string;
  onSelect?: () => void;
  /** A submenu (shown to the right); `loading` while its items are being fetched. */
  children?: MenuItem[]; loading?: boolean; onOpen?: () => void;
}
export type MenuEntry = MenuItem | "separator";

/** A right-click menu at the pointer. Closes on a click elsewhere, Escape, scrolling or resizing; arrow keys move, Enter picks. */
export function ContextMenu({ x, y, items, onClose }: { x: number; y: number; items: MenuEntry[]; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ x, y });
  useLayoutEffect(() => {                                              // keep it on screen
    const r = box.current?.getBoundingClientRect();
    if (r) setPos({ x: Math.max(4, Math.min(x, window.innerWidth - r.width - 4)), y: Math.max(4, Math.min(y, window.innerHeight - r.height - 4)) });
  }, [x, y, items.length]);
  useEffect(() => {
    const away = (e: Event) => { if (!box.current?.contains(e.target as Node)) onClose(); };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") { onClose(); return; }
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      e.preventDefault();
      const els = [...(box.current?.querySelectorAll<HTMLButtonElement>(":scope > [role=menuitem]:not(:disabled)") ?? [])];
      const i = els.indexOf(document.activeElement as HTMLButtonElement);
      els[(i + (e.key === "ArrowDown" ? 1 : -1) + els.length) % els.length]?.focus();
    };
    document.addEventListener("mousedown", away, true); document.addEventListener("keydown", key); window.addEventListener("resize", onClose); window.addEventListener("blur", onClose);
    document.addEventListener("scroll", onClose, true);
    return () => { document.removeEventListener("mousedown", away, true); document.removeEventListener("keydown", key); window.removeEventListener("resize", onClose); window.removeEventListener("blur", onClose); document.removeEventListener("scroll", onClose, true); };
  }, [onClose]);
  return (
    <div ref={box} role="menu" data-testid="context-menu" style={{ left: pos.x, top: pos.y }} onContextMenu={(e) => e.preventDefault()}
      className="fixed z-50 min-w-52 rounded-lg border border-border bg-surface p-1 text-xs shadow-xl">
      <Entries items={items} onClose={onClose} />
    </div>
  );
}

function Entries({ items, onClose }: { items: MenuEntry[]; onClose: () => void }) {
  return <>{items.map((it, i) => it === "separator" ? <div key={i} className="my-1 border-t border-border" role="separator" /> : <Row key={i} item={it} onClose={onClose} />)}</>;
}

function Row({ item, onClose }: { item: MenuItem; onClose: () => void }) {
  const [sub, setSub] = useState(false);
  const [flip, setFlip] = useState(false);                              // not enough room on the right: open the submenu to the left
  const subBox = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => { if (sub) { const r = subBox.current?.getBoundingClientRect(); if (r) setFlip(r.right > window.innerWidth - 4 && r.width < r.left); } }, [sub, item.loading, item.children?.length]);
  const has = !!item.children || !!item.onOpen;
  const open = () => { if (has && !sub) { setSub(true); item.onOpen?.(); } };
  return (
    <div className="relative" onMouseEnter={open} onMouseLeave={() => setSub(false)}>
      <button role="menuitem" type="button" disabled={item.disabled} data-testid={item.testId} aria-haspopup={has || undefined} aria-expanded={has ? sub : undefined}
        onClick={() => { if (has) { open(); return; } onClose(); item.onSelect?.(); }}
        onKeyDown={(e) => { if (has && (e.key === "ArrowRight" || e.key === "Enter")) { e.preventDefault(); open(); } }}
        className={cn("flex w-full cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-surface-2 focus:bg-surface-2 focus:outline-none disabled:cursor-not-allowed disabled:opacity-45", item.danger && "text-danger")}>
        <span className="grid w-4 shrink-0 place-items-center text-muted">{item.icon}</span>
        <span className="min-w-0 flex-1 truncate">{item.label}</span>
        {item.hint && <span className="shrink-0 text-[10px] text-muted">{item.hint}</span>}
        {has && <ChevronRight size={12} className="shrink-0 text-muted" />}
      </button>
      {has && sub && (
        <div ref={subBox} role="menu" className={cn("absolute top-0 z-50 min-w-48 rounded-lg border border-border bg-surface p-1 shadow-xl", flip ? "right-full -mr-1" : "left-full -ml-1")} data-testid={item.testId ? `${item.testId}-sub` : undefined}>
          {item.loading && <div className="px-2 py-1.5 text-muted">Looking for applications…</div>}
          {!item.loading && <Entries items={item.children ?? []} onClose={onClose} />}
        </div>)}
    </div>
  );
}
