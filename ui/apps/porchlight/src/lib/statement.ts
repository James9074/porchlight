/** What the bank wrote, without the numbers that identify anything: references, card and phone numbers, stays. Hidden whole in privacy mode. */
import type { SpendRow } from '@fm/data';
import { app } from './app.svelte';
const WIRE = /^WIRE TYPE:\s*(WIRE|BOOK)?\s*(IN|OUT)\b/i;
function clean(raw: string): string {
  const w = WIRE.exec(raw);
  if (w) { const bk = /\b(?:SND|BNF|RCV)\s*BK:\s*([A-Z .&]+?)(?:\s+(?:BANK|N\.A)|,|\s{2,}|$)/i.exec(raw)?.[1]; return `Wire ${w[2]!.toLowerCase()}${bk ? ', ' + bk.trim().toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase()).replace('Jpmorgan', 'JPMorgan') : ''}`; }
  let s = raw
    .replace(/\b(TRN|SEQ|SRF|PMT INFO|PMT DET|CO ID|INDN|ID|CONF|CONFIRMATION|REF|ARRIVE|DEPART|DATE|TIME)\s*[:#]\s*\S*/gi, ' ')
    .replace(/\b(card|claim|acct|account)\s*#?\s*[X\d][X\d-]{3,}/gi, ' ')
    .replace(/\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b/g, ' ')
    .replace(/#?\b[A-Z]{0,2}X{3,}[\dA-Z]*/g, ' ').replace(/X{4,}\w*/g, ' ')
    .replace(/#\s*\d+\b/g, ' ').replace(/\*?[A-Z]{0,3}\d{5,}[A-Z0-9]*/g, ' ')
    .replace(/\b(CHECKCARD|PURCHASE) \d{4}\b/g, '$1').replace(/\bDES:/g, '')
    .replace(/\*\s*(?=\s|$)/g, ' ').replace(/\s+[:#*|-]\s*(?=\s|$)/g, ' ').replace(/#(?=\s|$)/g, ' ');
  s = s.replace(/\s+/g, ' ').trim().replace(/[\s:,#*-]+$/, '').replace(/(\s+(card|claim|acct|account))+$/i, '');
  return s;
}
export const statementText = (r: SpendRow): string => (app.hidden ? '•••' : clean(r.description) || r.merchant);
export const memoText = (r: SpendRow): string => (app.hidden ? '•••' : clean(r.memo ?? ''));
