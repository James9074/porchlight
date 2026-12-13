import { describe, expect, it } from 'vitest';
import { makeServer } from '../../../fixtures/make';
import { merchantHints, useHoldings, useMerchantHints, accountName, accountNames, canonicalSymbol, categoryName, CATEGORIES, merchant, rawDescription, recurringName, symbolName, titleCase } from './names';

const gap = (s: string) => s.replace(/_/g, '      ');
describe('merchants from raw statement text', () => {
  it.each([
    ['SQ *CEDAR COFFEE Boise ID', 'Cedar Coffee', 'Boise, ID', 'Square'], ['TST* NOODLE BARN BOISE ID', 'Noodle Barn', 'Boise, ID', 'Toast'], ['AMAZON MKTPL*2K4LM9 SEATTLE WA', 'Amazon', '', ''], ['DD *DOORDASH TACOQUEEN SAN FRANCISCO CA', 'Tacoqueen', 'San Francisco, CA', 'DoorDash'], ['PURCHASE   0102 DD *DOORDASH                                CA XXX0000', 'DoorDash', '', 'DoorDash'],
    ['BLUE HERON LODGE BEND OR PHONE NUMBER: 5555550143 FOLIO NUMBER: 9912 ARRIVE: 01/02/2031 DEPART:01/04/2031', 'Blue Heron Lodge', 'Bend, OR', ''], ['AMERICAN0012345678901 DALLAS TX TXNAME:DOE/JANE DEPART BOI', 'American Airlines', '', ''], ['OSCARS GREEN APOTHEC MADISON WI', "Oscar's Green Apothecary", 'Madison, WI', ''], ['RSVP HOUSE TULSA OK', 'RSVP House', 'Tulsa, OK', ''],
    [gap('LOWFIELD POWER   DES:ELEC BILL  ID:7788990011_INDN:JANE Q SAMPLE_CO ID:1122334455 PPD'), 'Lowfield Power', '', 'ACH'], [gap('NORTHWIND CO     DES:PAYROLL    ID:0012345_INDN:DOE,JANE Q_CO ID:9988776655 PPD'), 'Northwind Co payroll', '', 'ACH'], ['DIRECT DEPOSIT NORTHWIND PAYROLL (Cash)', 'Northwind payroll', '', 'ACH'], ['DIRECT DEBIT LAKESIDE MORTGAGE SERV (Cash)', 'Mortgage', '', ''],
    [gap('PAYPAL           DES:INST XFER  ID:SPOTIFY*P3F0000_INDN:JANE DOE_CO ID:PPLEXAMPLE WEB'), 'Spotify', '', 'PayPal'], [gap('PAYPAL           DES:TRANSFER   ID:XXXXX12345678_INDN:JANE DOE_CO ID:PPLEXAMPLE PPD'), 'PayPal', '', 'PayPal'], ['Check #1042', 'Check 1042', '', ''], ['YOU BOUGHT VANGUARD TOTAL STOCK (VTI) (Cash)', 'Bought VTI', '', ''], ['TRANSFERRED TO VS 123-456789-1 (Cash)', 'Own account ··6789', '', ''],
    ['Pre-feed card spending — ONLINE PAYMENT', 'Charges before feed', '', ''], ['SLC AIRP GATE KITCHEN SALT LAKE CITY UT', 'Gate Kitchen', 'Salt Lake City, UT', ''], ['', 'Unknown', '', ''],
  ])('%s', (d, name, detail, via) => { const m = merchant(d); expect([m.name, m.detail, m.via]).toEqual([name, detail, via]); expect(m.person).toBe(false); });

  it.each([
    [gap('Zelle payment to_ALEX RIVERA_for_"12 Juniper Court deck repair";_Conf# a1b2c3d4e'), 'A R'], [gap('Zelle payment from_PRIYA Q NAIR_Conf# z9y8x7w6v'), 'P N'], ['SQ *DANA WHITLOW PHOTO Boise ID', 'D W Photo'], ['SQ *JOYCE TARN,HAIR Boise ID', 'J T Hair'], ['PAYPAL *HELEN QUILL 90010020030 GBR', 'H Q'],
  ])('a person is initials: %s', (d, name) => { const m = merchant(d); expect(m.name).toBe(name); expect(m.person).toBe(true); expect(m.detail).not.toMatch(/juniper|deck/i); expect(m.key).toMatch(/-[a-z0-9]{4,5}$/); });
  it('a business is not', () => { for (const d of ['Zelle payment to BRIGHT POOL SERVICE Conf# a1b2c3d4e', 'SQ *JOYCE QUILL COFFEE Tulsa OK', 'SQ *FERNLEYS SOAP Tulsa OK', 'SQ *THORNWELL CRAFTS Tulsa OK']) expect(merchant(d).person, d).toBe(false); });
  it('two people with the same initials are two', () => { expect(merchant('Zelle payment to ALEX RIVERA Conf# a1b2c3d4e').key).not.toBe(merchant('Zelle payment to ANN ROSS Conf# a1b2c3d4e').key); expect(merchant('Zelle payment to ALEX RIVERA Conf# a1b2c3d4e').key).toBe(merchant(gap('Zelle payment to_Alex Rivera_Conf# q1q1q1q1q')).key); });
  it('is never empty and prints no mask or long number', () => { for (const d of ['XXXX1234', '12345678', '#000', 'POS ', 'AB1234 Bern CHE', '***', 'SQ *', 'CHECKCARD 0102 ', '555-555-0199 CA', 'WWW.EXAMPLE-STORE.COM 8005550199 CA']) { const n = merchant(d).name; expect(n.trim()).not.toBe(''); expect(n).not.toMatch(/X{3,}|\d{5,}/); } });
  it('keeps the case people write', () => { expect(titleCase('BARNES AND NOBLE')).toBe('Barnes and Noble'); expect(titleCase('QRZ CARPETS')).toBe('QRZ Carpets'); expect(titleCase('MR QUILL')).toBe('Mr Quill'); });
});

describe('cities', () => {
  it.each([
    ['CEDAR COFFEE LAS VEGAS NV', 'Cedar Coffee', 'Las Vegas, NV'], ['CEDAR COFFEE BLUE SPRINGS MO', 'Cedar Coffee', 'Blue Springs, MO'], ['CEDAR COFFEE FORT DODGE IA', 'Cedar Coffee', 'Fort Dodge, IA'], ['CEDAR COFFEE WEST CALDWELL NJ', 'Cedar Coffee', 'West Caldwell, NJ'],
    ['CEDAR COFFEE VIRGINIA BEAC VA', 'Cedar Coffee', 'Virginia Beach, VA'], ['CEDAR COFFEE COLORADO SPRI CO', 'Cedar Coffee', 'Colorado Springs, CO'], ['CEDAR COFFEE PLAYA DEL SOL CA', 'Cedar Coffee', 'Playa Del Sol, CA'], ['CEDAR COFFEE MADISON WI', 'Cedar Coffee', 'Madison, WI'], ['CEDAR COFFEE BERN CHE', 'Cedar Coffee', 'Bern, Switzerland'],
    ['CEDAR COFFEE BLU BLUE SPRINGS MO', 'Cedar Coffee', 'Blue Springs, MO'], ['PARK PLACE DINER MADISON WI', 'Park Place Diner', 'Madison, WI'],
  ])('%s', (d, name, detail) => { const m = merchant(d); expect([m.name, m.detail]).toEqual([name, detail]); });
  it('a cut-off last word is completed when only one shop word begins so', () => { expect(merchant('OSCARS GREEN SMOKEHO MADISON WI').name).toBe("Oscar's Green Smokehouse"); expect(merchant('CEDAR COFFEE AND BREW MADISON WI').name).toBe('Cedar Coffee and Brew'); });
});
describe("a household's own hints", () => {
  it('come first, and a broken line costs itself only', () => {
    try {
      useMerchantHints({ overrides: [['ZZTOP', 'Zz Top Shop'], ['(', 'x'], 7], cities: ['Far Corner'], places: { 'far cor': 'Far Corner' }, finish: { 'Cedar Bits': 'Cedar & Bits' }, batch: [{ category: 'kids', pattern: 'cedar' }, { category: 'pets', pattern: '(' }], hints: 'nonsense' });
      expect(merchant('POS ZZTOP 12 MADISON WI').name).toBe('Zz Top Shop'); expect(merchant('CEDAR BITS FAR CORNER WI')).toMatchObject({ name: 'Cedar & Bits', detail: 'Far Corner, WI' }); expect(merchantHints().batch!.length).toBe(1); expect(merchantHints().hints).toEqual([]);
      useMerchantHints('what'); expect(merchant('POS ZZTOP 12 MADISON WI').name).not.toBe('Zz Top Shop');
    } finally { useMerchantHints({}); }
  });
});
describe('original text', () => {
  it.each([
    [gap('Zelle payment to_ALEX RIVERA_for_"12 Juniper Court deck repair";_Conf# a1b2c3d4e'), 'Zelle payment to A R'], [gap('LOWFIELD POWER   DES:ELEC BILL  ID:7788990011_INDN:JANE Q SAMPLE_CO ID:1122334455 PPD'), 'LOWFIELD POWER DES:ELEC BILL'], ['WIRE TYPE:WIRE IN DATE: 310102 TIME:0915 ET TRN:99X0077 SEQ:55/001 ORIG:JANE Q SAMPLE ID:000111 SND BK:EXAMPLE BANK', 'WIRE TYPE:WIRE IN DATE: 310102'],
    ['BLUE HERON LODGE BEND OR PHONE NUMBER: 5555550143 FOLIO NUMBER: 9912 ARRIVE: 01/02/2031', 'BLUE HERON LODGE BEND OR'], ['Online Banking transfer to CHK 4411; Doe, Jane Conf# abc12345', 'Online Banking transfer to CHK 4411'], ['Online Banking payment to CRD 4242 Confirmation# 55XX77', 'Online Banking payment to CRD 4242'], ['TRANSFERRED TO VS 123-456789-1 (Cash)', 'TRANSFERRED TO VS ··6789 (Cash)'], ['SQ *DANA WHITLOW PHOTO Boise ID', 'D W Photo'], ['PLUMBER 120 Oak Hollow Road 555-555-0143', 'PLUMBER'], ['HARBOR GROCER #0412 BOISE ID', 'HARBOR GROCER #0412 BOISE ID'],
  ])('%s', (d, t) => { expect(rawDescription(d)).toBe(t); });
});

describe('accounts, symbols, categories, bills', () => {
  it('accounts', () => { const s = makeServer({ busy: true }); expect(accountNames(s).map((a) => a.key)).toEqual(['fid:12', 'fid:11', 'fid:15', 'fid:14', 'fid:13', 'sf:21', 'sf:24', 'sf:25', 'sf:22', 'sf:23', 'asset:1', 'asset:2']); expect(accountName(s, 'fid:15')).toMatchObject({ short: 'Oldco', full: 'Oldco plan', kind: 'old-plan' }); expect(accountName(s, 'fid:14').full).toBe('College 529'); expect(accountName(s, 'sf:24').replaced).toBe(true); expect(accountName(s, 'zzz').full).toBe('Account'); });
  it('symbols', () => { expect(canonicalSymbol('2328')).toBe('FXAIX'); expect(symbolName('NH2042123').short).toBe('NH Portfolio 2042'); expect(symbolName('OX7Q').short).toBe('Plan fund'); expect(symbolName(null).short).toBe('Other'); expect(symbolName('QZZQ').showTicker).toBe(false); });
  it('a symbol nobody listed goes by what the brokerage calls it', () => {
    const pos = (symbol: string, description: string, cash_equivalent = false) => ({ symbol, description, cash_equivalent });
    try {
      useHoldings([{ positions: [pos('QZZX', 'CEDAR TARGET RETIREMENT 2055 FUND INVESTOR SHARES'), pos('QZZA', 'Mossy Oak Inc'), pos('PLAN2040', 'College Portfolio 2040'), pos('QZZC', 'CEDAR MONEY MARKET', true), pos('VTI', 'whatever')] }]);
      expect(symbolName('QZZX')).toMatchObject({ short: 'Cedar Target Retirement 2055', full: 'Cedar Target Retirement 2055 Fund Investor Shares', showTicker: true });
      expect(symbolName('QZZA').short).toBe('Mossy Oak'); expect(symbolName('PLAN2040')).toMatchObject({ short: 'College Portfolio 2040', showTicker: false }); expect(symbolName('QZZC')).toMatchObject({ short: 'Cash', unit: 'dollars' }); expect(symbolName('VTI').short).toBe('Total US Market');
    } finally { useHoldings([]); }
    expect(symbolName('QZZX').short).toBe('QZZX');
  });
  it('categories', () => { expect(categoryName('').label).toBe('Uncategorized'); expect(categoryName('work_travel').label).toBe('Work travel'); expect(new Set(CATEGORIES.map((c) => c.key)).size).toBe(CATEGORIES.length); for (const c of CATEGORIES) expect(c.short.length).toBeLessThanOrEqual(11); });
  it('bills', () => { expect(recurringName('DIRECT DEBIT LAKESIDE MORTGAGE SERV').name).toBe('Mortgage'); expect(recurringName('Starbucks', 5).subscription).toBe(false); try { useMerchantHints({ recurring: [{ rx: '^Phone Co', min: 80, name: 'Phone Co', detail: 'main' }, { rx: '^Phone Co', name: 'Phone Co, second line' }], symbols: { ZZZZ: { short: 'Zed', full: 'Zed Inc' } } }); expect(recurringName('Phone Co Wireless', 100).key).not.toBe(recurringName('Phone Co Wireless', 30).key); expect(symbolName('ZZZZ')).toMatchObject({ short: 'Zed', full: 'Zed Inc' }); } finally { useMerchantHints({}); } expect(recurringName('Netflix').subscription).toBe(true); });
});
