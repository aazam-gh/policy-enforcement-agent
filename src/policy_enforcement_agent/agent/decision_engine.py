from __future__ import annotations

import time

from policy_enforcement_agent.agent.guardrails import validate_decision, validate_llm_output
from policy_enforcement_agent.agent.llm import LLMClient, LLMConfigError, LLMError
from policy_enforcement_agent.agent.models import (
    ACTION_SEVERITY,
    Decision,
    DecisionAction,
    ExpenseCategory,
    LLMOutput,
    RuleResult,
    Transaction,
)
from policy_enforcement_agent.agent.policy_engine import PolicyEngine
from policy_enforcement_agent.utils.logger import AuditLogger
from policy_enforcement_agent.utils.metrics import MetricsCollector


class DecisionEngine:
    """Orchestrates the hybrid decision pipeline: LLM + rules + guardrails."""

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        policy_engine: PolicyEngine | None = None,
        audit_logger: AuditLogger | None = None,
        metrics: MetricsCollector | None = None,
        allow_no_llm: bool = True,
    ) -> None:
        self.metrics = metrics or MetricsCollector()
        self.policy_engine = policy_engine or PolicyEngine()
        self.audit_logger = audit_logger or AuditLogger()
        self.allow_no_llm = allow_no_llm

        # LLM client is optional — may fail to configure (missing key).
        self.llm_client: LLMClient | None = None
        if llm_client:
            self.llm_client = llm_client
        else:
            try:
                self.llm_client = LLMClient()
            except LLMConfigError:
                if not allow_no_llm:
                    raise
                self.llm_client = None

    def evaluate(
        self, transaction: Transaction, dry_run: bool = False
    ) -> Decision:
        """Run the full decision pipeline and return a Decision."""
        overall_start = time.monotonic()

        # Step 1: LLM classification.
        llm_output: LLMOutput | None = None
        fallback_mode = False
        model_used: str | None = None

        if self.llm_client:
            try:
                llm_start = time.monotonic()
                llm_output, input_tokens, output_tokens = (
                    self.llm_client.classify_transaction(transaction)
                )
                llm_latency = (time.monotonic() - llm_start) * 1000
                llm_output = validate_llm_output(llm_output)
                model_used = self.llm_client.model
                self.metrics.record_llm_call(
                    llm_latency, input_tokens, output_tokens, model_used
                )
            except LLMError:
                fallback_mode = True
                self.metrics.record_llm_failure()
        else:
            fallback_mode = True

        # Step 2: Rule engine.
        predicted_category = (
            llm_output.predicted_category if llm_output else transaction.category
        )
        rule_results = self.policy_engine.evaluate(transaction, predicted_category)
        triggered = PolicyEngine.get_triggered(rule_results)

        # Step 3: Merge — rules override LLM.
        final_action, confidence, reasoning = self._merge(llm_output, triggered)

        # Step 4: Guardrail validation.
        validated_action = validate_decision(final_action, rule_results)
        if validated_action != final_action:
            reasoning += " [GUARDRAIL ADJUSTED: escalated to match rule severity]"
            final_action = validated_action

        # Step 5: Record overall latency.
        overall_latency = (time.monotonic() - overall_start) * 1000
        self.metrics.record_overall_latency(overall_latency)

        decision = Decision(
            transaction=transaction,
            llm_output=llm_output,
            rule_results=rule_results,
            final_action=final_action,
            confidence=confidence,
            reasoning=reasoning,
            fallback_mode=fallback_mode,
            model_used=model_used,
        )

        # Step 6: Audit log (skip for dry runs).
        if not dry_run:
            try:
                decision.audit_log_id = self.audit_logger.log(decision)
            except Exception:
                # Audit failure must not crash the pipeline.
                pass

        return decision

    @staticmethod
    def _merge(
        llm_output: LLMOutput | None, triggered: list[RuleResult]
    ) -> tuple[DecisionAction, float, str]:
        """Merge LLM suggestion with triggered rules. Rules always win."""
        if triggered:
            top = triggered[0]  # most severe
            llm_conf = llm_output.confidence if llm_output else 0.0
            confidence = max(top.confidence, llm_conf * 0.7)
            parts = [top.reason]
            if llm_output and llm_output.suggested_decision != top.action:
                parts.append(
                    f"LLM suggested '{llm_output.suggested_decision.value}' but "
                    f"overridden by rule '{top.rule_name}'."
                )
            elif llm_output:
                parts.append(f"LLM reasoning: {llm_output.reasoning}")
            return top.action, confidence, " ".join(parts)

        if llm_output:
            confidence = llm_output.confidence * 0.7
            return (
                llm_output.suggested_decision,
                confidence,
                llm_output.reasoning,
            )

        return (
            DecisionAction.APPROVE,
            0.3,
            "No rules triggered. LLM unavailable (fallback mode). Approved with low confidence.",
        )
