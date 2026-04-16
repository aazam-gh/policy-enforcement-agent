from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from policy_enforcement_agent.agent.decision_engine import DecisionEngine
from policy_enforcement_agent.agent.llm import LLMError
from policy_enforcement_agent.agent.models import (
    DecisionAction,
    ExpenseCategory,
    LLMOutput,
    RiskLevel,
    Transaction,
)
from policy_enforcement_agent.utils.metrics import MetricsCollector


def _txn(**overrides) -> Transaction:
    defaults = dict(
        employee="John",
        amount=50.0,
        merchant="Starbucks",
        category=ExpenseCategory.MEALS,
        country="US",
        employee_country="US",
        date=date.today(),
    )
    defaults.update(overrides)
    return Transaction(**defaults)


def _mock_llm_output(**overrides) -> LLMOutput:
    defaults = dict(
        predicted_category=ExpenseCategory.MEALS,
        risk_level=RiskLevel.LOW,
        reasoning="Looks fine",
        suggested_decision=DecisionAction.APPROVE,
        confidence=0.9,
    )
    defaults.update(overrides)
    return LLMOutput(**defaults)


class TestMergeLogic:
    def test_rule_overrides_llm(self, tmp_path):
        mock_llm = MagicMock()
        mock_llm.model = "test"
        mock_llm.classify_transaction.return_value = (
            _mock_llm_output(suggested_decision=DecisionAction.APPROVE),
            100, 50,
        )

        engine = DecisionEngine(
            llm_client=mock_llm,
            audit_logger=MagicMock(),
            metrics=MetricsCollector(),
        )
        # Meals > $100 → FLAG should override LLM APPROVE.
        decision = engine.evaluate(_txn(amount=120, category=ExpenseCategory.MEALS))
        assert decision.final_action == DecisionAction.FLAG
        assert "overridden" in decision.reasoning.lower() or "exceeds" in decision.reasoning.lower()

    def test_llm_only_when_no_rules(self, tmp_path):
        mock_llm = MagicMock()
        mock_llm.model = "test"
        mock_llm.classify_transaction.return_value = (
            _mock_llm_output(suggested_decision=DecisionAction.APPROVE, confidence=0.9),
            100, 50,
        )

        engine = DecisionEngine(
            llm_client=mock_llm,
            audit_logger=MagicMock(),
            metrics=MetricsCollector(),
        )
        # Meals $50, no rules triggered.
        decision = engine.evaluate(_txn(amount=50, category=ExpenseCategory.MEALS))
        assert decision.final_action == DecisionAction.APPROVE
        assert decision.confidence == pytest.approx(0.63, abs=0.01)  # 0.9 * 0.7

    def test_fallback_no_llm(self):
        mock_audit = MagicMock()
        engine = DecisionEngine(
            llm_client=None,
            audit_logger=mock_audit,
            metrics=MetricsCollector(),
        )
        decision = engine.evaluate(_txn(amount=50, category=ExpenseCategory.MEALS))
        assert decision.fallback_mode is True
        assert decision.final_action == DecisionAction.APPROVE
        assert decision.confidence == 0.3

    def test_llm_failure_fallback(self):
        mock_llm = MagicMock()
        mock_llm.model = "test"
        mock_llm.classify_transaction.side_effect = LLMError("API down")

        engine = DecisionEngine(
            llm_client=mock_llm,
            audit_logger=MagicMock(),
            metrics=MetricsCollector(),
        )
        decision = engine.evaluate(_txn(amount=50))
        assert decision.fallback_mode is True


class TestDryRun:
    def test_no_audit_on_dry_run(self):
        mock_audit = MagicMock()
        mock_llm = MagicMock()
        mock_llm.model = "test"
        mock_llm.classify_transaction.return_value = (
            _mock_llm_output(), 100, 50,
        )

        engine = DecisionEngine(
            llm_client=mock_llm,
            audit_logger=mock_audit,
            metrics=MetricsCollector(),
        )
        decision = engine.evaluate(_txn(), dry_run=True)
        assert decision.audit_log_id is None
        mock_audit.log.assert_not_called()

    def test_audit_on_normal_run(self):
        mock_audit = MagicMock()
        mock_audit.log.return_value = 42
        mock_llm = MagicMock()
        mock_llm.model = "test"
        mock_llm.classify_transaction.return_value = (
            _mock_llm_output(), 100, 50,
        )

        engine = DecisionEngine(
            llm_client=mock_llm,
            audit_logger=mock_audit,
            metrics=MetricsCollector(),
        )
        decision = engine.evaluate(_txn(), dry_run=False)
        mock_audit.log.assert_called_once()
        assert decision.audit_log_id == 42


class TestCrossBorderAndAmount:
    def test_cross_border_flags(self):
        engine = DecisionEngine(
            llm_client=None,
            audit_logger=MagicMock(),
            metrics=MetricsCollector(),
        )
        decision = engine.evaluate(_txn(country="AE", employee_country="US"))
        assert decision.final_action == DecisionAction.FLAG
