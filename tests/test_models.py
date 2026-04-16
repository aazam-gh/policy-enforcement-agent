import json
from datetime import date

import pytest
from pydantic import ValidationError

from policy_enforcement_agent.agent.models import (
    AuditLogEntry,
    Decision,
    DecisionAction,
    ExpenseCategory,
    LLMOutput,
    RiskLevel,
    RuleResult,
    Transaction,
)


def _valid_txn(**overrides) -> dict:
    return {
        "employee": "John Doe",
        "amount": 50.0,
        "merchant": "Starbucks",
        "category": "meals",
        "country": "US",
        "employee_country": "US",
        "date": "2025-01-15",
        **overrides,
    }


class TestTransaction:
    def test_valid(self):
        txn = Transaction.model_validate(_valid_txn())
        assert txn.employee == "John Doe"
        assert txn.amount == 50.0
        assert txn.category == ExpenseCategory.MEALS

    def test_no_category(self):
        txn = Transaction.model_validate(_valid_txn(category=None))
        assert txn.category is None

    def test_negative_amount_rejected(self):
        with pytest.raises(ValidationError):
            Transaction.model_validate(_valid_txn(amount=-10))

    def test_zero_amount_rejected(self):
        with pytest.raises(ValidationError):
            Transaction.model_validate(_valid_txn(amount=0))

    def test_date_defaults_to_today(self):
        txn = Transaction(
            employee="A", amount=1, merchant="B", country="US"
        )
        assert txn.date == date.today()

    def test_json_roundtrip(self):
        txn = Transaction.model_validate(_valid_txn())
        raw = txn.model_dump_json()
        restored = Transaction.model_validate_json(raw)
        assert restored == txn


class TestLLMOutput:
    def test_valid(self):
        out = LLMOutput(
            predicted_category=ExpenseCategory.TRAVEL,
            risk_level=RiskLevel.LOW,
            reasoning="Looks fine",
            suggested_decision=DecisionAction.APPROVE,
            confidence=0.9,
        )
        assert out.confidence == 0.9

    def test_confidence_clamped(self):
        with pytest.raises(ValidationError):
            LLMOutput(
                predicted_category=ExpenseCategory.MEALS,
                risk_level=RiskLevel.LOW,
                reasoning="",
                suggested_decision=DecisionAction.APPROVE,
                confidence=1.5,
            )


class TestRuleResult:
    def test_triggered(self):
        r = RuleResult(
            rule_name="test", triggered=True,
            action=DecisionAction.FLAG, reason="over limit", confidence=1.0,
        )
        assert r.triggered is True

    def test_not_triggered(self):
        r = RuleResult(
            rule_name="test", triggered=False,
            action=DecisionAction.APPROVE, reason="Not triggered.",
        )
        assert r.confidence == 0.0


class TestDecision:
    def test_minimal(self):
        d = Decision(
            transaction=Transaction.model_validate(_valid_txn()),
            final_action=DecisionAction.APPROVE,
            confidence=0.8,
            reasoning="All good",
        )
        assert d.fallback_mode is False
        assert d.llm_output is None
        assert d.rule_results == []
