/** Every assumption that is not in the data. */

/** Share of taxable funds the API leaves out of liquid money, when a response does not say. */
export const HAIRCUT_PCT = 25;
/** Account types whose money the API counts as liquid. */
export const LIQUID_TYPES: ReadonlySet<string> = new Set(['taxable', 'other', '']);
/** Refresh pace, in milliseconds. */
export const PACE = {
  /** Prices while the market is pre, open or post. */
  open: 60_000,
  /** Prices while it is closed. */
  closed: 600_000,
  /** Everything else, on focus. */
  all: 600_000,
  /** Longest wait between tries when requests fail. */
  backoffMax: 600_000,
  get: 30_000,
  write: 60_000,
  sync: 300_000,
  /** Quiet time after the last saved edit before what it touched is read again. */
  settle: 1_200,
} as const;
/** A bank sync this soon after the last one needs a second press (SimpleFIN allows about 24 requests a day). */
export const SYNC_GUARD_MINUTES = 60;
