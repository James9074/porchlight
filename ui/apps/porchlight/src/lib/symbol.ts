/** What is held, by symbol: the funds, the sweep fund, a 529's portfolio. Nothing here knows a symbol by name. */
import { K, holdingsBySymbol, symbolName, type FinanceServer, type SymbolHolding } from '@fm/data';
const PLAN = /^[A-Z]{2}20\d\d\d{3}$/;
/** Money market funds: symbols the brokerage calls cash. */
export function cashSymbols(s: FinanceServer): Set<string> {
  const out = new Set<string>();
  for (const a of s.peek<{ positions: { symbol: string | null; cash_equivalent: boolean }[] }[]>(K.accounts) ?? []) for (const p of a.positions) if (p.cash_equivalent && p.symbol) out.add(p.symbol.toUpperCase());
  return out;
}
/** Whether a statement line or a fund's name is the sweep fund's: what it pays is interest. */
export function isSweepFund(s: FinanceServer, text: string): boolean { const t = text.toUpperCase(); if (/MONEY MARKET/.test(t)) return true; for (const c of cashSymbols(s)) if (new RegExp(`\\b${c.replace(/[^A-Z0-9]/g, '')}\\b`).test(t)) return true; return false; }
/** What fits a tag: the ticker, or what it is. */
export const symbolTag = (symbol: string): string => (PLAN.test(symbol) ? '529' : symbolName(symbol).showTicker || symbolName(symbol).short === symbol ? symbol : symbolName(symbol).short === 'Plan fund' || symbol.length > 5 ? 'Fund' : symbol);
/** The ticker as a second line, when there is one to know it by. */
export const symbolNote = (symbol: string): string => (PLAN.test(symbol) || (!symbolName(symbol).showTicker && symbolName(symbol).short === 'Plan fund') ? '' : symbol);
/** One colour per holding, in order: the cash is quiet, the rest by size. */
const ORDER = ['var(--c-home)', 'var(--c-fun)', 'var(--c-people)', 'var(--c-food)', 'var(--c-around)', 'var(--c-travel)', 'var(--c-shopping)', 'var(--c-health)'];
export function symbolColors(s: FinanceServer): Record<string, string> {
  const out: Record<string, string> = {}; let i = 0;
  for (const h of holdingsBySymbol(s)) out[h.symbol] = h.unitWord === 'dollars' || h.symbol === '' ? 'var(--band-2)' : ORDER[i++] ?? 'var(--c-money)';
  return out;
}
/** What a wide page opens on: the largest holding with a price of its own. */
export const firstHolding = (list: readonly SymbolHolding[]): string | null => { const own = list.filter((h) => h.unitWord === 'shares' && symbolName(h.symbol).showTicker && /ETF|Index/i.test(h.full)); const x = [...own].sort((a, b) => Number(/ETF/.test(b.full)) - Number(/ETF/.test(a.full)) || b.value - a.value)[0] ?? list.find((h) => h.unitWord !== 'dollars') ?? list[0]; return x?.symbol ?? null; };
