from datetime import date
from decimal import Decimal

import pytest

from schemas.analysis import FinancialAnalysis
from schemas.budget import MonthlyBudget
from schemas.goal import FinancialGoal, GoalAnalysis
from tools.what_if_calculator import WhatIfCalculator


def make_analysis(income=Decimal("100000"), surplus=Decimal("5000"), goals=True):
    goal_analysis = []
    if goals:
        goal = FinancialGoal(
            name="Emergency Fund",
            target_amount=Decimal("120000"),
            current_amount=Decimal("0"),
            time_horizon_months=12,
        )
        goal_analysis = [
            GoalAnalysis(
                goal=goal,
                required_monthly_saving=Decimal("10000"),
                projected_completion_date=date(2028, 9, 1),
                funding_gap=Decimal("5000"),
                progress_percentage=Decimal("0"),
                is_feasible=False,
            )
        ]
    return FinancialAnalysis(
        monthly_income=income,
        monthly_expenses=income - surplus,
        monthly_surplus=surplus,
        savings_rate=Decimal("5.00") if income else Decimal("0.00"),
        expense_breakdown=[],
        top_categories=[],
        budget=MonthlyBudget(
            monthly_income=income,
            total_budget=income - surplus,
            allocations=[],
            expected_savings=max(surplus, Decimal("0")),
            recommended_investment=Decimal("0"),
            emergency_fund_contribution=Decimal("0"),
            remaining_balance=Decimal("0"),
        ),
        goal_analysis=goal_analysis,
        debt_analysis=[],
        debt_to_income_ratio=Decimal("0"),
        emergency_fund_months=Decimal("0"),
        financial_health_score=50,
    )


def test_additional_monthly_savings_updates_metrics_and_goal_feasibility():
    scenario = WhatIfCalculator().simulate_additional_monthly_savings(
        make_analysis(), Decimal("5000")
    )

    assert scenario.after.monthly_surplus == Decimal("10000.00")
    assert scenario.after.savings_rate == Decimal("10.00")
    assert scenario.goal_impacts[0].was_feasible is False
    assert scenario.goal_impacts[0].is_feasible is True
    assert scenario.goal_impacts[0].scenario_funding_gap == Decimal("0.00")


@pytest.mark.parametrize("amount", [Decimal("0"), Decimal("-1")])
def test_additional_monthly_savings_requires_positive_amount(amount):
    with pytest.raises(ValueError):
        WhatIfCalculator().simulate_additional_monthly_savings(make_analysis(), amount)


def test_scenario_handles_no_income_and_no_goals():
    scenario = WhatIfCalculator().simulate_additional_monthly_savings(
        make_analysis(income=Decimal("0"), surplus=Decimal("0"), goals=False),
        Decimal("5000"),
    )

    assert scenario.after.monthly_surplus == Decimal("5000.00")
    assert scenario.after.savings_rate == Decimal("0.00")
    assert scenario.goal_impacts == []
