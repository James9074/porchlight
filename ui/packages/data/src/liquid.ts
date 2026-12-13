/** Liquid money as the API counts it. One function, used by spending (burn), ahead (runway, coverage) and tested against canon's spendable. */
import { HAIRCUT_PCT, LIQUID_TYPES } from './config';
import { burnKey } from './keys';
import { api, fidAccounts, once, round, sfAccounts } from './canon-base';
import type { FinanceServer } from './server';
import type * as T from './types';

/** Brokerage cash + checking + taxable funds (at the last close on file) less a haircut. */
export interface LiquidAssets { total: number; brokerageCash: number; checking: number; funds: number; haircutPct: number; fundsAfterHaircut: number }
/** Follows archiving and edits. All zero in empty mode. */
export function liquidAssets(s: FinanceServer): LiquidAssets {
  return once(s, 'liquid', () => {
    const haircutPct = api<T.Burn>(s, burnKey(6))?.breakdown.haircut_pct ?? HAIRCUT_PCT;
    const pos = fidAccounts(s).filter((a) => LIQUID_TYPES.has((a.type ?? '').toLowerCase())).flatMap((a) => a.positions);
    const value = (f: (c: string) => boolean) => pos.filter((p) => f(p.cash_equivalent ? 'cash' : p.category ?? '')).reduce((n, p) => n + p.units * p.price, 0);
    const cash = value((c) => c === 'cash'), funds = value((c) => c === 'equity' || c === 'bond'), checking = sfAccounts(s).filter((a) => a.kind === 'bank').reduce((n, a) => n + a.balance, 0), after = funds * (1 - haircutPct / 100);
    return { total: round(cash + checking + after), brokerageCash: round(cash), checking: round(checking), funds: round(funds), haircutPct, fundsAfterHaircut: round(after) };
  });
}
