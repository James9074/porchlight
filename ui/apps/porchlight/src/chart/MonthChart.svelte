<script lang="ts">
  /**
   * The month chart. Spending so far as a staircase over the usual band, one panel per month on one scale.
   * Posted money is the solid line; known bills still to come continue it as dots. Only what lies above the band is filled.
   * Scrub by mouse, touch or arrow keys; Enter opens the day. The readout lives in the hero, so nothing hides under a thumb.
   */
  import { spending, type SpendRow } from '@fm/data';
  import { size, scaleLinear, niceTicks, line as d3line, area as d3area } from '@fm/kit';
  import { scrub } from '../lib/scrub';
  import { app } from '../lib/app.svelte';
  import { axis, money, fmtDate, maskName } from '../lib/fmt';
  import { usualBand } from '../lib/band';
  import { billsAhead } from '../lib/upcoming';
  import { haptic } from '../lib/motion';
  import { nav } from '../lib/nav.svelte';
  import { layout } from '../lib/layout.svelte';
  export interface Mark { month: string; day: number }
  let { months, focus, core = false, height = 240, bleed = 16, mark = $bindable(null), onfocus, labels = 2 }: { months: string[]; focus: string; core?: boolean; height?: number; bleed?: number; mark?: Mark | null; onfocus?: (m: string) => void; labels?: number } = $props();
  let W = $state(360);
  const uid = $props.id();
  const B = 26, T = $derived(months.length > 1 ? 46 : 26), GAP = $derived(W > 900 ? 36 : 24);
  const multi = $derived(months.length > 1);
  interface Pane { m: string; x0: number; w: number; n: number; focus: boolean; actual: (number | null)[]; median: number[] | null; low: number[] | null; high: number[] | null; asOf: number; value: number; empty: boolean; running: boolean; bills: ReturnType<typeof billsAhead> | null; usual: number | null }
  const paces = $derived(months.map((m) => ({ m, p: spending(app.s).pace(m, { coreOnly: core }), b: usualBand(app.s, m, core), s: spending(app.s).month(m) })));
  const panes = $derived.by((): Pane[] => {
    const inner = W - bleed * 2 - GAP * (months.length - 1), wt = paces.map(({ m }) => (multi && m === focus ? 1.35 : 1)), sum = wt.reduce((a, b) => a + b, 0);
    let x = bleed;
    return paces.map(({ m, p, b, s }, i) => {
      const w = (inner * wt[i]!) / sum, run = m === app.today.slice(0, 7), pane: Pane = { m, x0: x, w, n: p.days, focus: m === focus, actual: p.actual, median: p.median, low: b?.low ?? null, high: b?.high ?? null, asOf: p.asOfDay, value: p.value, empty: !s || s.status === 'empty', running: run, bills: run ? billsAhead(app.s, m, p.value) : null, usual: p.median ? p.median[p.days - 1]! : null };
      x += w + GAP; return pane;
    });
  });
  const top = $derived(Math.max(1000, ...panes.flatMap((p) => [...p.actual.map((v) => v ?? 0), p.high?.[p.n - 1] ?? 0, p.bills?.line[p.n - 1] ?? 0])) * 1.04);
  const y = $derived(scaleLinear().domain([0, top]).range([height - B, T]));
  const ticks = $derived(niceTicks(0, top, height < 190 ? 2 : 3).filter((t) => t > 0 && y(t) > T - 8));
  const X = (p: Pane, d: number) => p.x0 + ((d - .5) / p.n) * p.w;
  const E = (p: Pane) => p.x0 + p.w;
  const r1 = (n: number) => Math.round(n * 10) / 10;
  /** Staircase with softened corners. */
  function stairs(pts: [number, number][], R: number): string {
    if (!pts.length) return '';
    let d = `M${r1(pts[0]![0])} ${r1(pts[0]![1])}`;
    for (let i = 1; i < pts.length; i++) {
      const [ax, ay] = pts[i - 1]!, [bx, by] = pts[i]!, c = pts[i + 1];
      if (!c) { d += `L${r1(bx)} ${r1(by)}`; continue; }
      const l1 = Math.hypot(bx - ax, by - ay), l2 = Math.hypot(c[0] - bx, c[1] - by), r = Math.min(R, l1 / 2, l2 / 2);
      if (r < .3) { d += `L${r1(bx)} ${r1(by)}`; continue; }
      d += `L${r1(bx - ((bx - ax) / l1) * r)} ${r1(by - ((by - ay) / l1) * r)}Q${r1(bx)} ${r1(by)} ${r1(bx + ((c[0] - bx) / l2) * r)} ${r1(by + ((c[1] - by) / l2) * r)}`;
    }
    return d;
  }
  function path(p: Pane, vals: (number | null)[], from = 0, start = 0): [number, number][] {
    const out: [number, number][] = []; let cy = y(start), on = false;
    for (let d = 1; d <= p.n; d++) { const v = vals[d - 1]; if (v == null) { if (on) break; continue; } if (!on) { out.push([from ? X(p, d) : p.x0, cy]); on = true; } const ny = y(v); if (Math.abs(ny - cy) > .05 ) { out.push([X(p, d), cy], [X(p, d), ny]); cy = ny; } }
    const full = vals[p.n - 1] != null; if (on) out.push([full ? E(p) : X(p, Math.max(1, vals.reduce((a: number, v, i) => (v != null ? i + 1 : a), 1))), cy]);
    return out;
  }
  const band = (p: Pane) => (p.low && p.high ? d3area<number>().x((_, i) => (i === 0 ? p.x0 : X(p, i))).y0((_, i) => y(i === 0 ? 0 : p.low![i - 1]!)).y1((_, i) => y(i === 0 ? 0 : p.high![i - 1]!))([...Array(p.n + 1).keys()]) + '' : '');
  const bandEnd = (p: Pane) => (p.low && p.high ? `M${X(p, p.n)} ${y(p.low[p.n - 1]!)}H${E(p)}V${y(p.high[p.n - 1]!)}H${X(p, p.n)}z` : '');
  const mid = (p: Pane) => (p.median ? d3line<number>().x((_, i) => (i === 0 ? p.x0 : X(p, i))).y((_, i) => y(i === 0 ? 0 : p.median![i - 1]!))([...Array(p.n + 1).keys()]) + `H${E(p)}` : '');
  const aboveClip = (p: Pane) => (p.high ? `M${p.x0} 0V${y(0)}` + p.high.map((v, i) => `L${r1(X(p, i + 1))} ${r1(y(v))}`).join('') + `H${E(p)}V0z` : '');
  interface Note { p: Pane; row: SpendRow; x: number; y: number; tall: boolean; side: 1 | -1 }
  interface Label { x: number; y: number }
  type Box = [x0: number, y0: number, x1: number, y1: number];
  /** Width of a label's letter at this text size. */
  const em = $derived(7.5 * Math.min(1.35, layout.scale));
  /** What is drawn of a pane's lines between two x: their vertical reach, piece by piece. */
  function drawn(p: Pane, x0: number, x1: number): [number, number][] {
    const out: [number, number][] = [], add = (pts: readonly (readonly [number, number])[]) => { for (let i = 1; i < pts.length; i++) { const [ax, ay] = pts[i - 1]!, [bx, by] = pts[i]!; if (bx < x0 || ax > x1) continue; const at = (x: number) => (bx - ax < .01 ? ay : ay + ((by - ay) * (x - ax)) / (bx - ax)), c = at(Math.max(ax, x0)), d = bx - ax < .01 ? by : at(Math.min(bx, x1)); out.push([Math.min(c, d), Math.max(c, d)]); } };
    if (!p.empty) add(path(p, p.actual));
    if (p.median) add([[p.x0, y(0)], ...p.median.map((v, i): [number, number] => [X(p, i + 1), y(v)]), [E(p), y(p.median[p.n - 1]!)]]);
    if (p.bills?.total) add(path(p, p.bills.line, 1, p.value));
    const dot = p.running ? X(p, p.asOf) : p.actual[p.n - 1] != null ? E(p) : null; if (!p.empty && dot !== null && dot + 7 > x0 && dot - 7 < x1) out.push([y(p.value) - 7, y(p.value) + 7]);
    return out;
  }
  /** The first of the places that keeps off every line and every label already set; null when there is none. */
  function settle(p: Pane, tries: readonly Box[], taken: readonly Box[]): number | null {
    const i = tries.findIndex(([x0, y0, x1, y1]) => y0 > (multi ? 28 : 2) && y1 < y(0) - 2 && !taken.some((t) => x1 > t[0] && x0 < t[2] && y1 > t[1] && y0 < t[3]) && !drawn(p, x0, x1).some(([lo, hi]) => hi > y0 - 1 && lo < y1 + 1));
    return i < 0 ? null : i;
  }
  /**
   * Every label of the plot, set one after the other: known bills, usual, then the largest purchases. Each stays beside the line it
   * names, above or below it, and never on a line or another label. Where a short chart has no such place, the label is left out:
   * the hero and the readout carry the same figures.
   */
  const placed = $derived.by(() => {
    const out: Record<string, { bills: Label | null; usual: Label | null }> = {}, notes: Note[] = [];
    for (const p of panes) {
      const taken: Box[] = [], end = (text: string, x: number, at: number, offs: number[]): Label | null => {
        const w = text.length * em, tries = offs.map((o): Box => [x - w, at + o - 12, x, at + o + 4]), i = settle(p, tries, taken); if (i === null) return null;
        taken.push(tries[i]!); return { x, y: at + offs[i]! };
      };
      const bills = p.bills && p.bills.total > 0 ? end(`Known bills ≈${money(p.bills.total)}`, E(p), y(p.bills.line[p.n - 1] ?? 0), [-9, 19, -14, 24, 32]) : null;
      const usual = p.usual != null && (p.focus || !multi || p.w > 300) ? end(`Usual ${money(p.usual)}`, E(p) - 4, y(p.usual), [-9, 19, -14, 24, -22, 32, 44, 58]) ?? (multi && p.w > 250 ? { x: E(p), y: 40 } : null) : null;
      out[p.m] = { bills, usual };
      if (!p.focus || p.empty || core || labels < 1 || (layout.scale >= 1.4 && W < 520)) continue;
      const rows = spending(app.s).rows({ range: p.m, sort: 'size', limit: 8 }).filter((q) => q.out > top * .1).slice(0, height < 126 || layout.scale >= 1.4 ? Math.min(1, labels) : labels);
      for (const row of rows) {
        const after = p.actual[row.day - 1] ?? 0, x = X(p, row.day), a = y(after), b = y(after - row.out), name = maskName(row.merchant, row.person).length * em, one = name + (money(row.out).length + 1) * em;
        const side = (x - p.x0 < Math.max(64, name) + 22 ? 1 : -1) as 1 | -1, x0 = (w: number) => (side === 1 ? x + 8 : x - 10 - w), x1 = (w: number) => (side === 1 ? x + 10 + w : x - 8);
        // Right of its step a label hangs under the line, left of it above the line before; two rows where the step is high enough.
        const two = side === 1 ? [(a + b) / 2, b - 24, a + 22, a + 30] : [(a + b) / 2, a + 12, a + 2, a - 10, a - 24], single = side === 1 ? [a + 20, a + 26, a + 34, a + 44] : [a + 6, a - 4, a - 14, a - 26, a - 40];
        const spots = [...(b - a > 46 ? two.map((v) => ({ y: v, tall: true, box: [x0(name), v - 14, x1(name), v + 18] as Box })) : []), ...single.map((v) => ({ y: v, tall: false, box: [x0(one), v - 14, x1(one), v + 2] as Box }))].filter((q) => q.box[0] > p.x0 - 2 && q.box[2] < E(p) + 2);
        const i = settle(p, spots.map((q) => q.box), taken); if (i === null) continue;
        taken.push(spots[i]!.box); notes.push({ p, row, x, y: spots[i]!.y, tall: spots[i]!.tall, side });
      }
    }
    return { ends: out, notes };
  });
  const big = $derived(placed.notes);
  /** A step label wins over an axis label it would touch. */
  const hidden = (t: number) => big.some((b) => b.side === -1 && Math.abs(b.y - (y(t) - 5)) < 20 && b.x - 10 - (b.tall ? b.row.merchant.length : b.row.merchant.length + 8) * 7.6 < bleed + 40);
  const days = $derived(W < 520 ? [1, 8, 15, 22, 29] : W / months.length < 360 ? [1, 8, 15, 22] : [1, 5, 10, 15, 20, 25, 30]);
  // ---- scrub
  const at = $derived(mark ? panes.find((p) => p.m === mark!.month) ?? null : null);
  const val = (p: Pane, d: number): number | null => p.actual[d - 1] ?? null;
  function pick(px: number | null, kind: 'mouse' | 'touch' | 'key') {
    if (px === null || !panes.length) { mark = null; return; }
    let p = panes[0]!; for (const q of panes) if (px >= q.x0 - GAP / 2) p = q;
    const d = Math.max(1, Math.min(p.n, Math.round(((px - p.x0) / p.w) * p.n + .5)));
    if (mark && mark.month === p.m && mark.day === d) return;
    if (kind === 'touch' && big.some((b) => b.p.m === p.m && b.row.day === d)) haptic(7);
    mark = { month: p.m, day: d };
  }
  function step(dir: -1 | 1, far: boolean) {
    const p = at ?? panes.find((q) => q.focus) ?? panes[0]; if (!p) return; const d = mark ? mark.day + dir * (far ? 7 : 1) : p.empty ? 1 : p.asOf;
    const i = panes.indexOf(p); if (d < 1 && i > 0) mark = { month: panes[i - 1]!.m, day: panes[i - 1]!.n }; else if (d > p.n && i < panes.length - 1) mark = { month: panes[i + 1]!.m, day: 1 }; else mark = { month: p.m, day: Math.max(1, Math.min(p.n, d)) };
  }
  const iso = (m: string, d: number) => `${m}-${String(d).padStart(2, '0')}`;
  const spoken = $derived.by(() => {
    const p = at ?? panes.find((q) => q.focus) ?? panes[0]; if (!p) return ''; const d = mark?.day ?? p.asOf, v = val(p, d), u = p.median?.[d - 1];
    return `${fmtDate(iso(p.m, d), 'full')}: ${v == null ? 'nothing yet' : money(v) + ' so far'}${u != null ? `, usual ${money(u)}` : ''}`;
  });
  function enter(e: KeyboardEvent) { if (e.key === 'Enter' && mark) { e.preventDefault(); nav.show('day', iso(mark.month, mark.day)); } }
  let downAt = 0;
</script>
<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
<div class="mc" style="height:{height}px" use:size={(w) => { W = Math.max(240, w); }}>
  <svg width={W} {height} viewBox="0 0 {W} {height}" aria-hidden="true">
    <defs>{#each panes as p (p.m)}<clipPath id="{uid}a{p.m}"><path d={aboveClip(p)} /></clipPath>{/each}</defs>
    {#each ticks as t (t)}<line x1={bleed} x2={W - bleed} y1={y(t)} y2={y(t)} stroke="var(--grid)" />{#if !hidden(t)}<text class="t-axis" x={bleed} y={y(t) - 5}>{axis(t)}</text>{/if}{/each}
    {#each panes as p (p.m)}
      {@const pts = path(p, p.actual)}
      {@const d = stairs(pts, 3.5)}
      <g class="pane" class:dimmed={multi && !p.focus}>
        {#if p.low}<g opacity={multi && !p.focus && !p.running ? .55 : 1}><path d={band(p)} fill="var(--band)" /><path d={bandEnd(p)} fill="var(--band)" /></g><path d={mid(p)} fill="none" stroke="var(--band-2)" stroke-width="1.5" stroke-linejoin="round" />{/if}
        <line x1={p.x0} x2={E(p)} y1={y(0)} y2={y(0)} stroke="var(--line-2)" />
        {#if pts.length > 1 && !p.empty}
          <path d="{d}V{y(0)}H{p.x0}z" fill="var(--over)" clip-path="url(#{uid}a{p.m})" />
          <path {d} fill="none" stroke={multi && !p.focus ? 'var(--ink-3)' : 'var(--lamp-mark)'} stroke-width={multi && !p.focus ? 2 : 2.75} stroke-linecap="round" />
        {/if}
        {#if p.bills && p.bills.total > 0}
          {@const bp = path(p, p.bills.line, 1, p.value)}
          <path d={stairs(bp, 2)} fill="none" stroke="var(--lamp-mark)" stroke-width="2.25" stroke-linecap="round" stroke-dasharray="0.1 5.2" />
        {/if}
        {#if placed.ends[p.m]?.bills}{@const l = placed.ends[p.m]!.bills!}<text class="lab" x={l.x} y={l.y} text-anchor="end"><tspan class="q">Known bills</tspan> <tspan class="v">≈{money(p.bills!.total)}</tspan></text>{/if}
        {#if placed.ends[p.m]?.usual}{@const l = placed.ends[p.m]!.usual!}<text class="lab" x={l.x} y={l.y} text-anchor="end"><tspan class="q">Usual</tspan> <tspan class="v">{money(p.usual)}</tspan></text>{/if}
        {#if !p.empty}{#if p.actual[p.n - 1] != null}<circle cx={E(p)} cy={y(p.value)} r={p.focus ? 5 : 4} fill={multi && !p.focus ? 'var(--ink-3)' : 'var(--lamp-mark)'} stroke="var(--cs, var(--ground))" stroke-width="2.5" />{/if}{/if}
        {#if p.running}<circle cx={X(p, p.asOf)} cy={y(p.value)} r="5" fill="var(--lamp-mark)" stroke="var(--cs, var(--ground))" stroke-width="2.5" />{/if}
        {#each days.filter((k) => k <= p.n) as k (k)}<text class="t-axis" x={X(p, k)} y={height - 7} text-anchor={k === 1 ? 'start' : k >= 29 ? 'end' : 'middle'} dx={k === 1 ? -(p.w / p.n) / 2 : k >= 29 ? (p.w / p.n) / 2 : 0} class:today={p.running && k === p.asOf}>{k === 1 && !multi ? fmtDate(p.m + '-01') : k}</text>{/each}
        {#if multi}<text class="pm" class:on={p.focus} x={p.x0} y="23">{fmtDate(p.m + '-01', p.w > 190 ? 'mlong' : 'm')}</text>{#if !p.empty}<text class="pv" x={E(p)} y="23" text-anchor="end">{money(p.value)}</text>{/if}{/if}
      </g>
    {/each}
    {#each big as b (b.row.key)}
      <g class="note" class:off={mark !== null}><text x={b.x + b.side * 10} y={b.y - 2} text-anchor={b.side === 1 ? 'start' : 'end'}><tspan class="n">{maskName(b.row.merchant, b.row.person)}</tspan><tspan class="a" x={b.tall ? b.x + b.side * 10 : undefined} dx={b.tall ? undefined : 5} dy={b.tall ? 16 : undefined}>{money(b.row.out)}</tspan></text></g>
    {/each}
    {#if at && mark}
      {@const cx = X(at, mark.day)}
      {@const v = val(at, mark.day)}
      {@const u = at.median?.[mark.day - 1]}
      <line x1={cx} x2={cx} y1={T - 4} y2={y(0)} stroke="var(--ink)" stroke-width="1.25" />
      {#if u != null}<circle {cx} cy={y(u)} r="4" fill="var(--band-2)" stroke="var(--cs, var(--ground))" stroke-width="2" />{/if}
      {#if v != null}<circle {cx} cy={y(v)} r="6" fill="var(--lamp-mark)" stroke="var(--cs, var(--ground))" stroke-width="2.5" />{/if}
      {@const tx = Math.max(bleed + 30, Math.min(W - bleed - 30, cx))}
      <g transform="translate({tx} 0)"><rect x="-32" y="0" width="64" height="21" rx="8" fill="var(--ink)" /><text x="0" y="15" text-anchor="middle" class="tip">{fmtDate(iso(at.m, mark.day))}</text></g>
    {/if}
  </svg>
  <div class="hit" role="slider" tabindex="0" aria-label="Spending by day" aria-valuemin={1} aria-valuemax={at?.n ?? 31} aria-valuenow={mark?.day ?? 1} aria-valuetext={spoken} data-no-pull
    use:scrub={{ onmove: (x, _y, k) => pick(x, k), onkey: step }} onkeydown={enter}
    onpointerdown={(e) => { downAt = e.clientX; }} onclick={(e) => { if (!mark || Math.abs(e.clientX - downAt) > 6) return; if (multi && mark.month !== focus) onfocus?.(mark.month); else if (e.detail && (e as unknown as PointerEvent).pointerType === 'mouse') nav.show('day', iso(mark.month, mark.day)); }}></div>
</div>
<style>
  .mc { position: relative; width: 100%; min-width: 0; overflow: clip; }
  svg { position: absolute; inset: 0; overflow: visible; }
  .hit { position: absolute; inset: 0; cursor: crosshair; border-radius: 14px; } .hit:focus-visible { outline-offset: -2px; }
  text { font-family: var(--font); font-feature-settings: 'tnum'; }
  .lab { font-size: min(.8125rem, 17px); font-weight: 560; fill: var(--ink-2); } .lab .v { fill: var(--ink); font-weight: 620; }
  .pm { font-size: min(.875rem, 18px); font-weight: 600; fill: var(--ink-2); } .pm.on { fill: var(--ink); font-weight: 680; } .pv { font-size: min(.875rem, 18px); font-weight: 600; fill: var(--ink-2); }
  .note { transition: opacity var(--t2); } .note.off { opacity: .25; } .n { font-size: min(.8125rem, 17px); font-weight: 640; fill: var(--ink); } .a { font-size: min(.8125rem, 17px); font-weight: 540; fill: var(--ink-2); }
  .tip { font-size: min(.78125rem, 16px); font-weight: 640; fill: var(--ground); } .today { fill: var(--ink); font-weight: 700; }
</style>
