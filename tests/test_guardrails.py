from policy_enforcement_agent.agent.guardrails import validate_decision, validate_llm_output
from policy_enforcement_agent.agent.models import (
    ACTION_SEVERITY,
    DecisionAction,
    ExpenseCategory,
    LLMOutput,
    RiskLevel,
    RuleResult,
)


class TestValidateDecision:
    def test_no_triggered_rules_passes_through(self):
        action = validate_decision(
            DecisionAction.APPROVE,
            [RuleResult(rule_name="x", triggered=False, action=DecisionAction.APPROVE, reason="no")],
        )
        assert action == DecisionAction.APPROVE

    def test_cannot_downgrade_flagged_rule(self):
        action = validate_decision(
            DecisionAction.APPROVE,
            [RuleResult(rule_name="travel", triggered=True, action=DecisionAction.FLAG, reason="over")],
        )
        assert action == DecisionAction.FLAG

    def test_cannot_downgrade_require_approval(self):
        action = validate_decision(
            DecisionAction.FLAG,
            [RuleResult(rule_name="saas", triggered=True, action=DecisionAction.REQUIRE_APPROVAL, reason="over")],
        )
        assert action == DecisionAction.REQUIRE_APPROVAL

    def test_equal_severity_passes(self):
        action = validate_decision(
            DecisionAction.FLAG,
            [RuleResult(rule_name="x", triggered=True, action=DecisionAction.FLAG, reason="ok")],
        )
        assert action == DecisionAction.FLAG


class TestValidateLLMOutput:
    def test_clamps_high_confidence(self):
        out = LLMOutput(
            predicted_category=ExpenseCategory.MEALS,
            risk_level=RiskLevel.LOW,
            reasoning="test",
            suggested_decision=DecisionAction.APPROVE,
            confidence=0.9,
        )
        out.confidence = 1.5  # simulate out-of-range from raw parse
        result = validate_llm_output(out)
        assert result.confidence == 1.0

    def test_fills_empty_reasoning(self):
        out = LLMOutput(
            predicted_category=ExpenseCategory.TRAVEL,
            risk_level=RiskLevel.LOW,
            reasoning="  ",
            suggested_decision=DecisionAction.APPROVE,
            confidence=0.5,
        )
        result = validate_llm_output(out)
        assert result.reasoning == "No reasoning provided by LLM."
