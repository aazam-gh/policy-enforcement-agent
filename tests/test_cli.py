import json
from unittest.mock import MagicMock, patch

from typer.testing import CliRunner

from policy_enforcement_agent.cli import app
from policy_enforcement_agent.agent.models import Decision, DecisionAction, ExpenseCategory, Transaction

runner = CliRunner()


def _mock_decision(action=DecisionAction.APPROVE, confidence=0.8) -> Decision:
    return Decision(
        transaction=Transaction(
            employee="Test", amount=50, merchant="Test",
            category=ExpenseCategory.MEALS, country="US",
        ),
        final_action=action,
        confidence=confidence,
        reasoning="Test reasoning",
        model_used="test-model",
    )


class TestSubmitCommand:
    @patch("policy_enforcement_agent.cli._get_engine")
    def test_submit_json(self, mock_get_engine):
        mock_engine = MagicMock()
        mock_engine.evaluate.return_value = _mock_decision()
        mock_engine.metrics = MagicMock()
        mock_engine.metrics.rich_table.return_value = MagicMock()
        mock_get_engine.return_value = mock_engine

        result = runner.invoke(app, [
            "submit",
            "--json",
            '{"employee":"John","amount":50,"merchant":"Starbucks","category":"meals","country":"US"}',
        ])
        assert result.exit_code == 0
        mock_engine.evaluate.assert_called_once()

    def test_submit_no_input_fails(self):
        result = runner.invoke(app, ["submit"])
        assert result.exit_code == 1

    def test_submit_invalid_json(self):
        result = runner.invoke(app, ["submit", "--json", "not-json"])
        assert result.exit_code == 1


class TestAuditCommand:
    @patch("policy_enforcement_agent.cli.AuditLogger")
    def test_audit_empty(self, mock_logger_cls):
        mock_logger = MagicMock()
        mock_logger.query.return_value = []
        mock_logger_cls.return_value = mock_logger

        result = runner.invoke(app, ["audit"])
        assert result.exit_code == 0

    @patch("policy_enforcement_agent.cli.AuditLogger")
    def test_audit_with_entries(self, mock_logger_cls):
        from policy_enforcement_agent.agent.models import AuditLogEntry
        from datetime import datetime, timezone

        mock_logger = MagicMock()
        mock_logger.query.return_value = [
            AuditLogEntry(
                id=1,
                timestamp=datetime.now(timezone.utc),
                transaction_json='{"employee":"John","amount":50,"merchant":"Test"}',
                rule_results_json="[]",
                final_action=DecisionAction.APPROVE,
                reasoning="ok",
                model_used="test",
            )
        ]
        mock_logger_cls.return_value = mock_logger

        result = runner.invoke(app, ["audit", "--limit", "5"])
        assert result.exit_code == 0


class TestWhatIfCommand:
    @patch("policy_enforcement_agent.cli._get_engine")
    def test_what_if(self, mock_get_engine):
        mock_engine = MagicMock()
        mock_engine.evaluate.return_value = _mock_decision()
        mock_engine.metrics = MagicMock()
        mock_engine.metrics.rich_table.return_value = MagicMock()
        mock_get_engine.return_value = mock_engine

        result = runner.invoke(app, [
            "what-if",
            "--json",
            '{"employee":"John","amount":50,"merchant":"Starbucks","category":"meals","country":"US"}',
        ])
        assert result.exit_code == 0
        mock_engine.evaluate.assert_called_once()
        # dry_run=True should be passed.
        _, kwargs = mock_engine.evaluate.call_args
        assert kwargs.get("dry_run") is True
