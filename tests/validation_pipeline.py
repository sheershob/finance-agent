from datetime import date
from decimal import Decimal

from schemas.budget import BudgetAllocation, MonthlyBudget
from schemas.enums import ExpenseCategory, TransactionType
from schemas.transaction import Transaction, TransactionBatch
from tools.transaction_normalizer import TransactionNormalizer
from tools.validators import TransactionValidator


def test_validation_result_can_feed_normalizer():
    batch = TransactionBatch(
        transactions=[
            Transaction(
                date=date.today(),
                description="Salary",
                amount=Decimal("1500"),
                transaction_type=TransactionType.CREDIT,
            ),
            Transaction(
                date=date.today(),
                description="Groceries",
                amount=Decimal("250"),
                transaction_type=TransactionType.DEBIT,
            ),
        ]
    )

    validation = TransactionValidator().validate_batch(batch)

    assert hasattr(validation, "transactions")
    assert validation.transactions == validation.valid_transactions

    normalized = TransactionNormalizer().normalize(validation)

    assert isinstance(normalized, TransactionBatch)
    assert len(normalized.transactions) == 2


def test_budget_string_format_is_prompt_safe():
    budget = MonthlyBudget(
        monthly_income=Decimal("164500.00"),
        total_budget=Decimal("126900.00"),
        allocations=[
            BudgetAllocation(
                category=ExpenseCategory.OTHER,
                recommended_amount=Decimal("126900.00"),
            )
        ],
        expected_savings=Decimal("37600.00"),
        recommended_investment=Decimal("22560.00"),
        emergency_fund_contribution=Decimal("7520.00"),
        remaining_balance=Decimal("7520.00"),
    )

    rendered = str(budget)

    assert "monthly_income=164500.00" in rendered
    assert "total_budget=126900.00" in rendered
    assert "category=Other" in rendered
    assert "recommended_amount=126900.00" in rendered
    assert "expected_savings=37600.00" in rendered
    assert "recommended_investment=22560.00" in rendered
    assert "emergency_fund_contribution=7520.00" in rendered
    assert "remaining_balance=7520.00" in rendered
    assert "Decimal('" not in rendered
    assert "BudgetAllocation(" not in rendered
    assert "ExpenseCategory." not in rendered
