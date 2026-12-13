/** Month figures that explain themselves: month.spent.YYYY-MM, month.usual.YYYY-MM, month.gap.YYYY-MM, each also with .core. Values are read when opened. */
import { registerMeasures, spending, type Measure, type MockServer } from '@fm/data';
import { fmtDate } from './fmt';
export type MonthFigure = 'spent' | 'usual' | 'gap';
export const monthMeasure = (f: MonthFigure, m: string, core: boolean): string => `month.${f}.${m}${core ? '.core' : ''}`;
const lazy = (o: Omit<Measure, 'value' | 'terms'>, value: () => number | null, terms: () => Measure['terms']): Measure => ({ ...o, get value() { return value(); }, get terms() { return terms(); } }) as Measure;
const r2 = (n: number) => Math.round(n * 100) / 100;
registerMeasures((s: MockServer) => {
  const sp = spending(s), out: Measure[] = [];
  for (const mo of sp.months()) {
    if (mo.status === 'history') continue;
    const m = mo.month, name = fmtDate(m + '-01', 'mylong'), asOf = m === s.today.slice(0, 7) ? s.today : mo.end;
    for (const core of [false, true]) {
      const pace = () => sp.pace(m, { coreOnly: core }), usual = () => { const p = pace(); return p.median ? p.median[p.days - 1]! : null; };
      const tag = core ? ', without one-offs' : '', base = { unit: 'usd' as const, asOf, source: ['/cashflow/ledger'] };
      const parts = () => sp.compare(m).total;
      out.push(lazy({ ...base, id: monthMeasure('spent', m, core), label: `Spent, ${name}`, basis: core ? 'Purchases and bills, one-offs left out' : 'Purchases and bills, refunds taken off' }, () => pace().value, () => {
        const t = parts(), one = t.oneOff; if (!one) return [];
        return core ? [{ label: 'Everything', value: t.total, op: '+', unit: 'usd' }, { label: 'One-offs', value: one, op: '−', unit: 'usd' }] : [{ label: 'Without one-offs', value: r2(t.total - one), op: '+', unit: 'usd', measureId: monthMeasure('spent', m, true) }, { label: 'One-offs', value: one, op: '+', unit: 'usd' }];
      }));
      out.push(lazy({ ...base, id: monthMeasure('usual', m, core), label: `Usual month${tag}`, basis: 'Middle of the complete months before it' }, usual, () => []));
      out.push(lazy({ ...base, id: monthMeasure('gap', m, core), label: `Against usual, ${name}`, basis: 'Spent against the usual whole month' + tag }, () => { const u = usual(), v = pace().value; return u === null ? null : r2(Math.abs(v - u)); }, () => {
        const u = usual(), v = pace().value; if (u === null) return [];
        const a = { label: 'Spent', value: v, unit: 'usd' as const, measureId: monthMeasure('spent', m, core) }, b = { label: 'Usual', value: u, unit: 'usd' as const, measureId: monthMeasure('usual', m, core) };
        return v >= u ? [{ ...a, op: '+' }, { ...b, op: '−' }] : [{ ...b, op: '+' }, { ...a, op: '−' }];
      }));
    }
  }
  return out;
});
