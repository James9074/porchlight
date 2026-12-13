/** Geometry for both cash flow drawings. Pure: values in, paths out. */
export interface FNode { id: string; value: number; kids?: FNode[] }
export interface Placed<T extends FNode> { node: T; depth: number; x: number; y: number; h: number; /** The room it may use for its label. */ slot: number; slotY: number; parent: string | null }
export interface Link { id: string; from: string; to: string; x0: number; x1: number; a0: number; a1: number; b0: number; b1: number; /** Curves as far as here, then runs straight: a family of one keeps clear of the column it passes. */ bend?: number }
type Min = (depth: number, leaf: boolean) => number;
/** Room kept free above a node for the label it carries there. */
type Head = (n: FNode, depth: number) => number;
interface Opts { k: number; min: Min; gap: (depth: number) => number; head?: Head }
function slotOf(n: FNode, d: number, o: Opts): number { const own = n.value * o.k, kids = n.kids ?? [], mn = o.min(d, !kids.length); if (!kids.length) return Math.max(mn, own); const s = kids.reduce((a, c) => a + slotOf(c, d + 1, o), 0) + o.gap(d + 1) * (kids.length - 1); return Math.max(own, mn, s) + (o.head?.(n, d) ?? 0); }
/** The largest scale at which every leaf keeps its label room. */
export function fit(root: FNode, height: number, min: Min, gap: (d: number) => number, head?: Head): { k: number; need: number } {
  const total = Math.max(1, root.value), at = (k: number) => slotOf(root, 0, { k, min, gap, head });
  let lo = 0, hi = height / total; if (at(0) >= height) return { k: Math.max(height * .25 / total, 1e-9), need: at(0) };
  for (let i = 0; i < 40; i++) { const m = (lo + hi) / 2; if (at(m) <= height) lo = m; else hi = m; }
  return { k: lo, need: at(lo) };
}
/** Places a tree left to right: each node centred on the room of its children. xs = column positions by depth. */
export function place<T extends FNode>(root: T, k: number, min: Min, gap: (d: number) => number, xs: readonly number[], top: number, nodeW: number, /** Where a node without children stands, whatever its depth. */ leafX?: number, head?: Head): { nodes: Placed<T>[]; links: Link[] } {
  const nodes: Placed<T>[] = [], links: Link[] = [], o: Opts = { k, min, gap, head };
  const walk = (n: T, d: number, y: number, parent: string | null): Placed<T> => {
    const all = slotOf(n, d, o), up = head?.(n, d) ?? 0, slot = all - up, h = Math.max(1.5, n.value * k); y += up;
    const me: Placed<T> = { node: n, depth: d, x: d > 0 && leafX !== undefined && !n.kids?.length ? leafX : xs[d]!, y: y + (slot - h) / 2, h, slot, slotY: y, parent }; nodes.push(me);
    const kids = (n.kids ?? []) as T[];
    if (kids.length) {
      const inner = kids.reduce((a, c) => a + slotOf(c, d + 1, o), 0) + gap(d + 1) * (kids.length - 1); let cy = y + (slot - inner) / 2; const ps: Placed<T>[] = [];
      for (const c of kids) { const p = walk(c, d + 1, cy, n.id); ps.push(p); cy = p.slotY + p.slot + gap(d + 1); }
      const sum = kids.reduce((a, c) => a + c.value, 0) || 1; let a = me.y; const f = h / Math.max(h, sum * k) ;
      for (const p of ps) { const t = p.node.value * k * f; links.push({ id: `${n.id}>${p.node.id}`, from: n.id, to: p.node.id, x0: me.x + nodeW, x1: p.x, a0: a, a1: a + t, b0: p.y, b1: p.y + p.h, bend: leafX !== undefined && d === 0 && !p.node.kids?.length && xs.length > 2 ? xs[1]! : undefined }); a += t; }
    }
    return me;
  };
  walk(root, 0, top, null);
  return { nodes, links };
}
const n1 = (v: number) => Math.round(v * 10) / 10;
export function ribbon(l: Link): string { const e = l.bend ?? l.x1, m = (l.x0 + e) / 2, pad = Math.min(1, (l.a1 - l.a0) / 6, (l.b1 - l.b0) / 6); return `M${n1(l.x0)} ${n1(l.a0 + pad)}C${n1(m)} ${n1(l.a0 + pad)} ${n1(m)} ${n1(l.b0 + pad)} ${n1(e)} ${n1(l.b0 + pad)}H${n1(l.x1)}V${n1(l.b1 - pad)}H${n1(e)}C${n1(m)} ${n1(l.b1 - pad)} ${n1(m)} ${n1(l.a1 - pad)} ${n1(l.x0)} ${n1(l.a1 - pad)}Z`; }
/** A band that falls down the trunk between a and b, then turns right at row centre yc and runs to x1. */
export function elbowOut(a: number, b: number, y0: number, yc: number, x1: number, ri = 12): string { const t = b - a, ya = yc - t / 2, yb = yc + t / 2, ro = t + ri; return `M${n1(a)} ${n1(y0)}V${n1(yb - ro)}A${n1(ro)} ${n1(ro)} 0 0 0 ${n1(a + ro)} ${n1(yb)}H${n1(x1)}V${n1(ya)}H${n1(b + ri)}A${ri} ${ri} 0 0 1 ${n1(b)} ${n1(ya - ri)}V${n1(y0)}Z`; }
/** The mirror: arrives from the right at row centre yc, turns down into the trunk and reaches y1. */
export function elbowIn(a: number, b: number, yc: number, y1: number, x1: number, ri = 12): string { const t = b - a, ya = yc - t / 2, yb = yc + t / 2, ro = t + ri; return `M${n1(x1)} ${n1(ya)}H${n1(a + ro)}A${n1(ro)} ${n1(ro)} 0 0 0 ${n1(a)} ${n1(ya + ro)}V${n1(y1)}H${n1(b)}V${n1(yb + ri)}A${ri} ${ri} 0 0 1 ${n1(b + ri)} ${n1(yb)}H${n1(x1)}Z`; }
