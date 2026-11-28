import { memo, useEffect, useMemo, useRef, useState } from "react";
import { fmtAxis, niceMax } from "./format";

export interface Series { key: string; label: string; color: string; values: (number | null)[] }
interface ChartProps {
  series: Series[];
  kind: "bars" | "line";                      // bars: the series are stacked on top of each other, one bar per call · line: one line per series
  xLabels: string[];                          // one per point, shown in the tooltip ("#12 · 14:03:22")
  format: (v: number) => string;              // a value in the tooltip
  axis?: (v: number) => string;               // a value on the y axis
  height?: number;
  label: string;                              // accessible name
}

const M = { l: 42, r: 8, t: 8, b: 6 };

/** The width of an element, kept current without re-rendering on every pixel (a resize is applied on the next animation frame). */
function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(640);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    let raf = 0;
    const ro = new ResizeObserver(() => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => setW(Math.max(240, Math.round(el.clientWidth)))); });
    ro.observe(el); setW(Math.max(240, Math.round(el.clientWidth)));
    return () => { cancelAnimationFrame(raf); ro.disconnect(); };
  }, []);
  return [ref, w];
}

/** A stacked-bar or line chart drawn in SVG. Move over it to read every series at that call. Memoised: the live window re-renders often, the chart only when its data changes. */
export const Chart = memo(function Chart({ series, kind, xLabels, format, axis = fmtAxis, height = 150, label }: ChartProps) {
  const [box, width] = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const n = xLabels.length;
  const plotW = Math.max(10, width - M.l - M.r), plotH = height - M.t - M.b;

  const { max, geometry } = useMemo(() => {
    const stack = kind === "bars";
    const totals = Array.from({ length: n }, (_, i) => (stack ? series.reduce((s, x) => s + (x.values[i] ?? 0), 0) : Math.max(0, ...series.map((x) => x.values[i] ?? 0))));
    const max = niceMax(Math.max(0, ...totals));
    const y = (v: number) => M.t + plotH - (Math.min(v, max) / max) * plotH;
    const step = plotW / Math.max(n, 1);
    const cx = (i: number) => M.l + (kind === "bars" ? step * (i + 0.5) : n > 1 ? (plotW * i) / (n - 1) : plotW / 2);
    if (kind === "bars") {
      const bw = Math.max(1, Math.min(28, step * 0.72));
      const rects: Array<{ x: number; y: number; w: number; h: number; color: string; key: string }> = [];
      for (let i = 0; i < n; i++) {
        let base = 0;
        for (const s of series) {
          const v = s.values[i] ?? 0;
          if (v > 0) { rects.push({ x: cx(i) - bw / 2, y: y(base + v), w: bw, h: Math.max(0.5, y(base) - y(base + v)), color: s.color, key: `${s.key}${i}` }); base += v; }
        }
      }
      return { max, geometry: { rects, paths: [] as Array<{ d: string; color: string; key: string; dots: Array<[number, number]> }> } };
    }
    const paths = series.map((s) => {
      let d = "", pen = false;
      const dots: Array<[number, number]> = [];
      s.values.forEach((v, i) => { if (v == null) { pen = false; return; } const px = cx(i), py = y(v); d += `${pen ? "L" : "M"}${px.toFixed(1)},${py.toFixed(1)}`; pen = true; if (n <= 60) dots.push([px, py]); });
      return { d, color: s.color, key: s.key, dots };
    });
    return { max, geometry: { rects: [] as Array<{ x: number; y: number; w: number; h: number; color: string; key: string }>, paths } };
  }, [series, kind, n, plotW, plotH]);

  const onMove = (e: React.PointerEvent) => {
    const r = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - r.left - M.l;
    const i = kind === "bars" ? Math.floor((x / plotW) * n) : Math.round((x / plotW) * (n - 1));
    setHover(n && i >= 0 && i < n ? i : null);
  };
  const hx = hover == null ? 0 : M.l + (kind === "bars" ? (plotW / n) * (hover + 0.5) : n > 1 ? (plotW * hover) / (n - 1) : plotW / 2);
  const ticks = [0, 0.5, 1];

  if (!n) return <div ref={box} className="grid place-items-center rounded bg-surface-2/50 text-xs text-muted" style={{ height }} role="img" aria-label={`${label}: no data yet`}>No data yet</div>;
  return (
    <div ref={box} className="relative select-none" style={{ height }} onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
      <svg width={width} height={height} role="img" aria-label={label} className="block cursor-crosshair overflow-visible">
        {ticks.map((f) => (
          <g key={f}>
            <line x1={M.l} x2={width - M.r} y1={M.t + plotH * (1 - f)} y2={M.t + plotH * (1 - f)} stroke="var(--color-border)" strokeWidth="1" strokeDasharray={f ? "3 3" : undefined} />
            <text x={M.l - 6} y={M.t + plotH * (1 - f) + 3} textAnchor="end" className="fill-muted" fontSize="10" fontFamily="var(--font-mono)">{axis(max * f)}</text>
          </g>))}
        {geometry.rects.map((r) => <rect key={r.key} x={r.x} y={r.y} width={r.w} height={r.h} fill={r.color} rx="1" opacity={hover == null || r.key.endsWith(String(hover)) ? 1 : 0.55} />)}
        {geometry.paths.map((p) => (
          <g key={p.key}>
            <path d={p.d} fill="none" stroke={p.color} strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" />
            {p.dots.map(([x, y], i) => <circle key={i} cx={x} cy={y} r="2" fill={p.color} />)}
          </g>))}
        {hover != null && <line x1={hx} x2={hx} y1={M.t} y2={M.t + plotH} stroke="var(--color-muted)" strokeWidth="1" strokeDasharray="3 3" />}
        {hover != null && kind === "line" && series.map((s) => { const v = s.values[hover]; return v == null ? null : <circle key={s.key} cx={hx} cy={M.t + plotH - (Math.min(v, max) / max) * plotH} r="3.5" fill={s.color} stroke="white" strokeWidth="1" />; })}
      </svg>
      {hover != null && (
        <div className="pointer-events-none absolute z-10 min-w-[8rem] rounded-md border border-border bg-background px-2 py-1.5 text-[11px] shadow-lg" style={{ left: Math.min(Math.max(hx + 10, 4), width - 170), top: 2 }} data-testid="chart-tooltip">
          <div className="mb-0.5 font-mono text-muted">{xLabels[hover]}</div>
          {series.map((s) => (
            <div key={s.key} className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm" style={{ background: s.color }} /><span className="text-muted">{s.label}</span><span className="ml-auto pl-3 font-mono">{s.values[hover] == null ? "–" : format(s.values[hover] as number)}</span></div>))}
        </div>)}
    </div>
  );
});

/** The legend of a chart: a colour per series. */
export function Legend({ series }: { series: Array<Pick<Series, "key" | "label" | "color">> }) {
  return <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-muted">{series.map((s) => <span key={s.key} className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm" style={{ background: s.color }} />{s.label}</span>)}</div>;
}
