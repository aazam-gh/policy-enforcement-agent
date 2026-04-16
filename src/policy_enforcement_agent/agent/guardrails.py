from __future__ import annotations

from policy_enforcement_agent.agent.models import (
    ACTION_SEVERITY,
    DecisionAction,
    LLMOutput,
    RuleResult,
)


def validate_decision(
    action: DecisionAction,
    rule_results: list[RuleResult],
) -> DecisionAction:
    """Ensure the final action is at least as severe as any triggered rule.

    The LLM must never downgrade a rule-triggered escalation.
    """
    triggered_actions = [r.action for r in rule_results if r.triggered]
    if not triggered_actions:
        return action

    max_rule_severity = max(ACTION_SEVERITY[a] for a in triggered_actions)
    action_severity = ACTION_SEVERITY.get(action, 0)

    if action_severity < max_rule_severity:
        # Escalate to match the most severe rule.
        for act, sev in ACTION_SEVERITY.items():
            if sev == max_rule_severity:
                return act

    return action


def validate_llm_output(output: LLMOutput) -> LLMOutput:
    """Clamp and sanitize LLM output fields."""
    output.confidence = max(0.0, min(1.0, output.confidence))
    if not output.reasoning.strip():
        output.reasoning = "No reasoning provided by LLM."
    return output
