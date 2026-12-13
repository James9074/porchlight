"""Engine tests: growth decomposition, projection."""
from dataclasses import dataclass
from datetime import date
from typing import Optional
import pytest

from backend.app.engine.growth import (
    classify_activity, compute_growth, compute_growth_by_year,
)
from backend.app.engine.projection import project_scenarios, ProjectionInputs


# ----------------------------------------------------------------------
# Activity classification
# ----------------------------------------------------------------------
def test_classify_contribution():
    assert classify_activity("CONTRIBUTION", 100) == "contribution"
    assert classify_activity("DEPOSIT", 50) == "contribution"
    assert classify_activity("TRANSFER_IN", 1000) == "contribution"


def test_classify_withdrawal():
    assert classify_activity("WITHDRAWAL", -100) == "withdrawal"
    # IRA_DISTRIBUTION is a true outflow; DISTRIBUTION (mutual-fund cap gain) is income
    assert classify_activity("IRA_DISTRIBUTION", -500) == "withdrawal"


def test_classify_distribution_is_dividend():
    """Fidelity uses DISTRIBUTION for mutual-fund cap-gain distributions — income, not a withdrawal."""
    assert classify_activity("DISTRIBUTION", 500) == "dividend"


def test_classify_dividend():
    assert classify_activity("DIVIDEND", 50) == "dividend"
    assert classify_activity("INTEREST", 10) == "dividend"


def test_classify_trade():
    assert classify_activity("BUY", -1000) == "trade"
    assert classify_activity("SELL", 500) == "trade"


def test_classify_journaled_by_sign():
    """JOURNALED is signed: positive = in, negative = out."""
    assert classify_activity("JOURNALED", 500) == "contribution"
    assert classify_activity("JOURNALED", -500) == "withdrawal"


def test_classify_bare_transfer_by_sign():
    """Plain TRANSFER (no IN/OUT) uses amount sign — Fidelity emits this for
    401(k) rollovers (positive) and outgoing transfers (negative)."""
    assert classify_activity("TRANSFER", 200000.00) == "contribution"
    assert classify_activity("TRANSFER", -50000) == "withdrawal"
    # TRANSFER_IN / TRANSFER_OUT are still explicit and unambiguous
    assert classify_activity("TRANSFER_IN", 1000) == "contribution"
    assert classify_activity("TRANSFER_OUT", -1000) == "withdrawal"


def test_classify_unknown():
    # MARGIN_INTEREST_CHARGED is a fee — genuine unknowns fall into "other"
    assert classify_activity("SOMETHING_NEW", 10) == "other"
    assert classify_activity("MARGIN_INTEREST_CHARGED", -10) == "fee"


# ----------------------------------------------------------------------
# Growth decomposition
# ----------------------------------------------------------------------
@dataclass
class FakeActivity:
    trade_date: date
    type: str
    amount: Optional[float]


def test_growth_no_activity():
    r = compute_growth([], 100_000, 110_000, date(2026, 1, 1), date(2026, 12, 31))
    assert r.net_contributions == 0
    assert r.dividend_income == 0
    # All 10k change is pure appreciation
    assert r.appreciation == 10_000


def test_growth_with_contribution_only():
    acts = [FakeActivity(date(2026, 2, 1), "CONTRIBUTION", 5000)]
    r = compute_growth(acts, 100_000, 110_000, date(2026, 1, 1), date(2026, 12, 31))
    assert r.net_contributions == 5000
    assert r.dividend_income == 0
    # 10k total change - 5k contrib = 5k appreciation
    assert r.appreciation == 5000


def test_growth_with_dividend():
    acts = [FakeActivity(date(2026, 3, 15), "DIVIDEND", 250)]
    r = compute_growth(acts, 100_000, 105_000, date(2026, 1, 1), date(2026, 12, 31))
    assert r.dividend_income == 250
    assert r.appreciation == 5000 - 250  # 4,750


def test_growth_mixed():
    acts = [
        FakeActivity(date(2026, 2, 1), "CONTRIBUTION", 3000),
        FakeActivity(date(2026, 3, 15), "DIVIDEND", 200),
        FakeActivity(date(2026, 6, 1), "WITHDRAWAL", 1000),
    ]
    r = compute_growth(acts, 50_000, 58_000, date(2026, 1, 1), date(2026, 12, 31))
    assert r.net_contributions == 2000  # 3000 in - 1000 out
    assert r.dividend_income == 200
    assert r.appreciation == 8000 - 2000 - 200  # 5,800


def test_growth_activities_outside_range_ignored():
    """Activities outside the range are not counted."""
    acts = [
        FakeActivity(date(2025, 12, 15), "CONTRIBUTION", 5000),  # before range
        FakeActivity(date(2026, 6, 1), "CONTRIBUTION", 2000),  # inside
        FakeActivity(date(2027, 1, 15), "CONTRIBUTION", 3000),  # after
    ]
    r = compute_growth(acts, 100_000, 120_000, date(2026, 1, 1), date(2026, 12, 31))
    assert r.net_contributions == 2000


def test_growth_fees_reduce_unaccounted():
    """Fees show separately; they shift appreciation by the fee amount."""
    # Fees are stored negative (money out), as SnapTrade sends them.
    acts = [FakeActivity(date(2026, 3, 1), "FEE", -50)]
    r = compute_growth(acts, 100_000, 99_950, date(2026, 1, 1), date(2026, 12, 31))
    assert r.fees == 50
    # change = -50, minus 0 contrib, minus 0 div, plus 50 fees = 0 appreciation
    assert r.appreciation == 0


def test_growth_fee_and_dividend_reversals_net_out():
    """A positive FEE and a negative DIVIDEND are reversals: they offset
    the original instead of adding to it (abs() booked fees=40)."""
    acts = [
        FakeActivity(date(2026, 3, 1), "FEE", -20),
        FakeActivity(date(2026, 3, 5), "FEE", 20),
        FakeActivity(date(2026, 4, 1), "DIVIDEND", 30),
        FakeActivity(date(2026, 4, 2), "DIVIDEND", -5),
    ]
    r = compute_growth(acts, 100_000, 100_025, date(2026, 1, 1), date(2026, 12, 31))
    assert r.fees == 0
    assert r.dividend_income == 25
    assert r.appreciation == 0


def test_growth_by_year():
    acts = [
        FakeActivity(date(2025, 6, 1), "CONTRIBUTION", 1000),
        FakeActivity(date(2026, 6, 1), "CONTRIBUTION", 2000),
    ]
    snapshots = {
        date(2025, 1, 1): 10_000,
        date(2025, 12, 31): 13_000,
        date(2026, 12, 31): 18_000,
    }
    def value_on(d):
        known = [k for k in snapshots if k <= d]
        return snapshots[max(known)] if known else None

    years = compute_growth_by_year(
        acts, value_on, date(2025, 1, 1), date(2026, 12, 31)
    )
    assert len(years) == 2
    assert years[0].year == 2025
    assert years[0].net_contributions == 1000
    assert years[1].year == 2026
    assert years[1].net_contributions == 2000


# ----------------------------------------------------------------------
# Projection
# ----------------------------------------------------------------------
def test_projection_basic():
    inputs = ProjectionInputs(
        cash=10_000, equity=50_000, bond=0, other=0,
        monthly_contribution=500, years=10,
    )
    scenarios = project_scenarios(inputs)
    assert len(scenarios) == 3
    labels = {s.label for s in scenarios}
    assert labels == {"low", "base", "high"}
    # All scenarios start at 60k total
    for s in scenarios:
        assert s.points[0].value == pytest.approx(60_000)
        # 10 years of growth should produce > starting
        assert s.points[-1].value > 60_000
    # Base should be > low, high > base
    by_label = {s.label: s.points[-1].value for s in scenarios}
    assert by_label["low"] < by_label["base"] < by_label["high"]


def test_projection_zero_contribution_still_grows():
    inputs = ProjectionInputs(
        cash=0, equity=100_000, bond=0, other=0, monthly_contribution=0, years=10
    )
    scenarios = project_scenarios(inputs)
    base = next(s for s in scenarios if s.label == "base")
    # With 7% for 10 years, ~1.07^10 ≈ 1.97 → ~197k
    assert base.points[-1].value == pytest.approx(196_715, rel=0.01)


def test_projection_custom_horizon():
    inputs = ProjectionInputs(
        cash=0, equity=10_000, bond=0, monthly_contribution=0, years=1
    )
    scenarios = project_scenarios(inputs)
    assert len(scenarios[0].points) == 2  # year 0 + year 1
