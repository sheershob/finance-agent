"""Deterministic, read-only calculations for financial-plan scenarios."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from pydantic import BaseModel, Field

from schemas.analysis import FinancialAnalysis
from tools.goal_calculator import GoalCalculator


class AdditionalMonthlySavingsInput(BaseModel):
    """Arguments accepted by the additional-savings scenario tool."""

    amount: Decimal = Field(
        ...,
        gt=Decimal("0"),
        description="Additional recurring monthly amount to save, in INR.",
    )


class SavingsSnapshot(BaseModel):
    monthly_surplus: Decimal
    savings_rate: Decimal


class GoalScenarioImpact(BaseModel):
    goal_name: str
    was_feasible: bool
    is_feasible: bool
    previous_funding_gap: Decimal
    scenario_funding_gap: Decimal
    previous_completion_date: date
    scenario_completion_date: date


class SavingsScenario(BaseModel):
    """Before/after result for a temporary additional-savings scenario."""

    additional_monthly_savings: Decimal
    before: SavingsSnapshot
    after: SavingsSnapshot
    goal_impacts: list[GoalScenarioImpact]
    assumption: str


class WhatIfCalculator:
    """Calculates hypothetical plan changes without changing the source analysis."""

    def __init__(self, goal_calculator: GoalCalculator | None = None) -> None:
        self.goal_calculator = goal_calculator or GoalCalculator()

    def simulate_additional_monthly_savings(
        self,
        analysis: FinancialAnalysis,
        amount: Decimal,
    ) -> SavingsScenario:
        """Project the outcome of saving ``amount`` more every month."""
        validated = AdditionalMonthlySavingsInput(amount=amount)
        additional = self._round(validated.amount)
        updated_surplus = self._round(analysis.monthly_surplus + additional)
        updated_rate = self._savings_rate(updated_surplus, analysis.monthly_income)

        scenario_goals = self.goal_calculator.analyze_all_goals(
            [item.goal for item in analysis.goal_analysis],
            updated_surplus,
        )
        goal_impacts = [
            GoalScenarioImpact(
                goal_name=before.goal.name,
                was_feasible=before.is_feasible,
                is_feasible=after.is_feasible,
                previous_funding_gap=before.funding_gap,
                scenario_funding_gap=after.funding_gap,
                previous_completion_date=before.projected_completion_date,
                scenario_completion_date=after.projected_completion_date,
            )
            for before, after in zip(analysis.goal_analysis, scenario_goals)
        ]

        return SavingsScenario(
            additional_monthly_savings=additional,
            before=SavingsSnapshot(
                monthly_surplus=analysis.monthly_surplus,
                savings_rate=analysis.savings_rate,
            ),
            after=SavingsSnapshot(
                monthly_surplus=updated_surplus,
                savings_rate=updated_rate,
            ),
            goal_impacts=goal_impacts,
            assumption=(
                "This is a temporary projection that assumes you can free up this "
                "amount every month through lower spending or higher income."
            ),
        )

    def _savings_rate(self, monthly_surplus: Decimal, income: Decimal) -> Decimal:
        if income <= 0:
            return Decimal("0.00")
        return self._round((monthly_surplus / income) * Decimal("100"))

    def _round(self, value: Decimal) -> Decimal:
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
