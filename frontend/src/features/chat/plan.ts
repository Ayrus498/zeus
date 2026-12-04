import type { TodoItem } from "../../services/types";

export function planProgress(todos: TodoItem[]): { done: number; total: number } {
  return { done: todos.filter((t) => t.status === "completed" || t.status === "cancelled").length, total: todos.length };
}

/** The plan in display order: each item followed by its sub-items, with the depth to indent by. */
export function planRows(todos: TodoItem[]): { item: TodoItem; depth: number }[] {
  const out: { item: TodoItem; depth: number }[] = [];
  const seen = new Set<string>();
  const walk = (parent: string, depth: number) => {
    for (const t of todos) if ((t.parent ?? "") === parent && !seen.has(t.id)) { seen.add(t.id); out.push({ item: t, depth }); walk(t.id, depth + 1); }
  };
  walk("", 0);
  for (const t of todos) if (!seen.has(t.id)) out.push({ item: t, depth: 0 });
  return out;
}
