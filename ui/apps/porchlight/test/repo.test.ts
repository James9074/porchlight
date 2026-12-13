/** Rules of Porchlight's own source: nothing private, no fixed day, no account or symbol by name; and the few pure helpers. */
import { describe, expect, it } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { fitName } from '../src/places/recurring/short';

const SRC = fileURLToPath(new URL('../src', import.meta.url));
const walk = (d: string): string[] => readdirSync(d).flatMap((f) => { const p = path.join(d, f); return statSync(p).isDirectory() ? walk(p) : /\.(svelte|ts|css)$/.test(f) ? [p] : []; });
const files = walk(SRC).map((p) => ({ name: path.relative(SRC, p), text: readFileSync(p, 'utf8') }));
const code = files.filter((f) => !f.name.startsWith('dev/') && !f.name.endsWith('.css'));

describe('source', () => {
  it.each(code)('$name has no fixed day or year', ({ name, text }) => { if (name === 'places/recurring/data.ts') text = text.replace("'2000-01-01'", ''); expect(text).not.toMatch(/['"`](?:19|20)\d\d-\d\d(?:-\d\d)?['"`]|\b20(?:2[4-9]|3\d)\b/); });
  it.each(code)('$name has no figure, account or card number, address or phone', ({ text }) => { expect(text.replace(/\$\{/g, '{')).not.toMatch(/\$\d{1,3}(?:,\d{3})+|\b\d{1,3},\d{3},\d{3}\b|\bZ\d\d-\d{6}\b|\b\d{3}-\d{3}-\d{4}\b|\b\d{3,5} (?:[A-Z][a-z]+ )+(?:Rd|Road|St|Street|Ave|Lane|Dr)\b/); });
  it.each(code)('$name knows no account id', ({ text }) => expect(text).not.toMatch(/['"`](?:fid|sf|asset):\d/));
  it.each(code)('$name compares no symbol to a name', ({ text }) => expect(text).not.toMatch(/[=!]== ?'(?:VTI|SPAXX|FZROX|FDRXX)'/));
  it('syncs only where a control says so', () => { for (const f of code) if (/\bapp\.sync\(/.test(f.text)) expect(['shell/Prefs.svelte', 'shell/Palette.svelte', 'home/Home.svelte', 'lib/notice.svelte.ts', 'places/Accounts.svelte', 'places/Gate.svelte', 'places/Transactions.svelte', 'places/health/FeedRow.svelte', 'places/pages/Account.svelte', 'places/pages/Health.svelte']).toContain(f.name); });
  it('keeps demo states and made-up data out of production', () => { for (const f of code) { if (/dev\/fixture/.test(f.text)) expect(f.text).toMatch(/import\.meta\.env\.DEV \|\| import\.meta\.env\.MODE === 'fixture'/);  } });
  it('fonts are files', () => { for (const f of files) expect(f.text, f.name).not.toMatch(/data:font/); });
});
describe('short names', () => {
  it.each([['The Quiet Place', 12], ['Example Workspace Plan', 9], ['Total Something dividend', 9], ['Netlink', 4]])('%s in %s', (n, k) => { const s = fitName(n, k); expect(s.length).toBeGreaterThan(0); expect(s).not.toMatch(/^The /); });
});
