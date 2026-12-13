/** Rules of the repository itself: no fixed dates, nothing private. */
import { describe, expect, it } from 'vitest';
import { readdirSync, readFileSync } from 'node:fs';

const here = new URL('./', import.meta.url), read = (u: string) => readFileSync(new URL(u, here), 'utf8');
const sources = readdirSync(here).filter((f) => f.endsWith('.ts') && !f.endsWith('.test.ts') && f !== 'openapi.d.ts');

describe('keyed lists', () => {
  // A list keyed by words breaks as soon as two things have the same ones. These are written out in the source, or come from a map by that very word.
  const FIXED: readonly string[] = [
    'shell/Keys i.label', 'shell/Palette g.name', 'ui/ReviewStack st.label', 'places/review/Queue p.label', 'places/review/Bulk p.label', 'places/plan/Drift r.l', 'places/recurring/PaidFrom l.label', 'places/recurring/Changes f.k', 'places/transactions/Filters p.label', 
  ];
  const files = (dir: URL): URL[] => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? files(new URL(e.name + '/', dir)) : e.name.endsWith('.svelte') ? [new URL(e.name, dir)] : []));
  it('every list has a key, and none goes by a name', () => {
    const root = new URL('../../../apps/porchlight/src/', here), bad: string[] = [], used = new Set<string>();
    for (const f of files(root)) {
      const at = f.pathname.slice(root.pathname.length).replace('.svelte', '');
      for (const [, head] of readFileSync(f, 'utf8').matchAll(/\{#each ((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}/g)) {
        const m = / as [^]*?(?:, *(\w+))? *\(([^]*)\)$/.exec(head!); if (!m) { bad.push(`${at}: ${head}`); continue; }
        const word = `${at} ${m[2]}`;
        if (/\.(?:label|name|title|text|l|k|short)$/.test(m[2]!) && !(FIXED.includes(word) ? used.add(word) : false)) bad.push(word);
      }
    }
    expect(bad).toEqual([]); expect(FIXED.filter((w) => !used.has(w))).toEqual([]);
  });
});
describe('sources', () => {
  it.each(sources.filter((f) => f !== 'config.ts'))('%s has no fixed date', (f) => { expect(read('./' + f)).not.toMatch(/['"`](?:19|20)\d\d-\d\d(?:-\d\d)?['"`]/); });
  it.each(sources)('%s has no money figure, account number or address in its text', (f) => { const t = read('./' + f).replace(/\$\{/g, '{'); expect(t).not.toMatch(/\$\d{1,3}(?:,\d{3})+\.\d\d|\b\d{1,3}(?:,\d{3}){2,}(?:\.\d\d)?\b|\bZ\d\d-\d{6}\b|\b\d{3,5} (?:[A-Z][a-z]+ )+(?:Rd|Road|St|Street|Ave|Lane|Dr)\b/); });
});
