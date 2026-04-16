import json
import tempfile
from datetime import date
from pathlib import Path

from policy_enforcement_agent.agent.models import (
    Decision,
    DecisionAction,
    ExpenseCategory,
    LLMOutput,
    RiskLevel,
    RuleResult,
    Transaction,
)
from policy_enforcement_agent.utils.logger import AuditLogger


def _decision(**overrides) -> Decision:
    defaults = dict(
        transaction=Transaction(
            employee="Test User",
            amount=100.0,
            merchant="Test Merchant",
            category=ExpenseCategory.MEALS,
            country="US",
            date=date.today(),
        ),
        final_action=DecisionAction.FLAG,
        confidence=0.9,
        reasoning="Test reason",
        rule_results=[
            RuleResult(
                rule_name="meals_limit",
                triggered=True,
                action=DecisionAction.FLAG,
                reason="over limit",
                confidence=1.0,
            )
        ],
    )
    defaults.update(overrides)
    return Decision(**defaults)


def _logger(tmp_path: Path) -> AuditLogger:
    db = tmp_path / "test.db"
    return AuditLogger(db_path=db)


class TestAuditLogger:
    def test_insert_and_query(self, tmp_path):
        logger = _logger(tmp_path)
        d = _decision()
        row_id = logger.log(d)
        assert row_id is not None and row_id > 0

        entries = logger.query(limit=10)
        assert len(entries) == 1
        assert entries[0].final_action == DecisionAction.FLAG

    def test_query_by_action(self, tmp_path):
        logger = _logger(tmp_path)
        logger.log(_decision(final_action=DecisionAction.FLAG))
        logger.log(_decision(final_action=DecisionAction.APPROVE))

        flagged = logger.query(action=DecisionAction.FLAG)
        assert len(flagged) == 1
        assert flagged[0].final_action == DecisionAction.FLAG

    def test_query_by_employee(self, tmp_path):
        logger = _logger(tmp_path)
        logger.log(_decision())
        logger.log(
            _decision(
                transaction=Transaction(
                    employee="Jane",
                    amount=10,
                    merchant="X",
                    country="US",
                    date=date.today(),
                )
            )
        )

        results = logger.query(employee="Jane")
        assert len(results) == 1

    def test_llm_output_stored(self, tmp_path):
        logger = _logger(tmp_path)
        d = _decision(
            llm_output=LLMOutput(
                predicted_category=ExpenseCategory.MEALS,
                risk_level=RiskLevel.MEDIUM,
                reasoning="test",
                suggested_decision=DecisionAction.FLAG,
                confidence=0.8,
            ),
            model_used="test-model",
        )
        logger.log(d)
        entries = logger.query()
        assert entries[0].llm_output_json is not None
        assert entries[0].model_used == "test-model"

    def test_fallback_mode_stored(self, tmp_path):
        logger = _logger(tmp_path)
        logger.log(_decision(fallback_mode=True))
        entries = logger.query()
        assert entries[0].fallback_mode is True
