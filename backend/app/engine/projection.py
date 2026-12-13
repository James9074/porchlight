"""Deterministic low/base/high projections of portfolio value.

Given current allocation + assumed annual returns per asset class + optional
recurring monthly contribution, produces N years of projected value per scenario.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ProjectionPoint:
    year_offset: int  # 0 = today
    value: float
    contributions_cumulative: float
    growth_cumulative: float


@dataclass
class ProjectionScenario:
    label: str  # 'low' | 'base' | 'high'
    equity_return: float
    bond_return: float
    cash_yield: float
    points: list[ProjectionPoint] = field(default_factory=list)


@dataclass
class ProjectionInputs:
    cash: float
    equity: float
    bond: float
    other: float = 0.0
    monthly_contribution: float = 0.0
    years: int = 30
    # Where to direct recurring contributions
    contribution_allocation: dict = field(default_factory=lambda: {"equity": 1.0})


DEFAULT_ASSUMPTIONS: list[dict] = [
    {"label": "low",  "equity_return": 0.04, "bond_return": 0.02, "cash_yield": 0.02, "inflation": 0.03},
    {"label": "base", "equity_return": 0.07, "bond_return": 0.04, "cash_yield": 0.035, "inflation": 0.025},
    {"label": "high", "equity_return": 0.10, "bond_return": 0.055, "cash_yield": 0.045, "inflation": 0.02},
]


def project_scenarios(
    inputs: ProjectionInputs,
    assumptions: Optional[list[dict]] = None,
) -> list[ProjectionScenario]:
    """Project value forward for each scenario.

    Each year:
      - Multiply cash/equity/bond buckets by their assumed annual return
      - Add (monthly_contribution * 12) to the target buckets per contribution_allocation
      - Sum the buckets for total value
    """
    assumptions = assumptions or DEFAULT_ASSUMPTIONS
    out: list[ProjectionScenario] = []

    for a in assumptions:
        cash = inputs.cash
        equity = inputs.equity
        bond = inputs.bond
        other = inputs.other
        contrib_cum = 0.0
        starting_total = cash + equity + bond + other
        points = [ProjectionPoint(
            year_offset=0,
            value=starting_total,
            contributions_cumulative=0.0,
            growth_cumulative=0.0,
        )]

        for y in range(1, inputs.years + 1):
            equity *= (1 + a["equity_return"])
            bond *= (1 + a["bond_return"])
            cash *= (1 + a["cash_yield"])
            # 'other' doesn't grow — approximate it as held-flat (could be home value etc.)
            annual_contrib = inputs.monthly_contribution * 12.0
            for bucket, frac in inputs.contribution_allocation.items():
                if bucket == "equity":
                    equity += annual_contrib * frac
                elif bucket == "bond":
                    bond += annual_contrib * frac
                elif bucket == "cash":
                    cash += annual_contrib * frac
                else:
                    other += annual_contrib * frac
            contrib_cum += annual_contrib
            total = cash + equity + bond + other
            growth_cum = total - starting_total - contrib_cum
            points.append(ProjectionPoint(
                year_offset=y,
                value=total,
                contributions_cumulative=contrib_cum,
                growth_cumulative=growth_cum,
            ))
        out.append(ProjectionScenario(
            label=a["label"],
            equity_return=a["equity_return"],
            bond_return=a["bond_return"],
            cash_yield=a["cash_yield"],
            points=points,
        ))
    return out
