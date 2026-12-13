"""Mutual-fund → ETF intraday-proxy map.

Mutual funds (40 Act funds) only price once per day at 4pm ET, so during
the session yfinance returns yesterday's NAV as both `price` and
`previous_close` and the apparent change is $0. For funds that track a
public index, the corresponding ETF moves intraday on the same basket of
holdings — using the ETF's percent change as a stand-in for the fund's
intraday move is a close approximation (same underlying index, same
basket; only fund-level tracking error and expense ratio differ).

Add an entry only when the ETF and the fund track the same index. SPY-
style "diversified equity" mappings are too lossy on rotation days.
"""

# Map: mutual-fund ticker → ETF that tracks the same index.
MUTUAL_FUND_PROXIES: dict[str, str] = {
    # Fidelity Large Cap Growth Index → iShares Russell 1000 Growth
    # (both track the Russell 1000 Growth Index)
    "FSPGX": "IWF",
}


def proxy_for(symbol: str | None) -> str | None:
    """Return the ETF proxy ticker for `symbol`, or None if not mapped."""
    if not symbol:
        return None
    return MUTUAL_FUND_PROXIES.get(symbol.upper())
