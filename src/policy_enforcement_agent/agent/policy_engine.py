from __future__ import annotations

from collections.abc import Callable

from policy_enforcement_agent.agent.models import (
    ACTION_SEVERITY,
    DecisionAction,
    ExpenseCategory,
    RuleResult,
    Transaction,
)


class Rule:
    """A single deterministic policy rule."""

    def __init__(
        self,
        name: str,
        condition: Callable[[Transaction, ExpenseCategory | None], bool],
        action: DecisionAction,
        reason_template: str,
    ):
        self.name = name
        self.condition = condition
        self.action = action
        self.reason_template = reason_template

    def evaluate(
        self, transaction: Transaction, predicted_category: ExpenseCategory | None = None
    ) -> RuleResult:
        triggered = self.condition(transaction, predicted_category)
        return RuleResult(
            rule_name=self.name,
            triggered=triggered,
            action=self.action if triggered else DecisionAction.APPROVE,
            reason=self.reason_template.format(t=transaction) if triggered else "Not triggered.",
            confidence=1.0 if triggered else 0.0,
        )


class PolicyEngine:
    """Evaluates transactions against a set of deterministic rules."""

    def __init__(self) -> None:
        self.rules: list[Rule] = self._default_rules()

    def evaluate(
        self,
        transaction: Transaction,
        predicted_category: ExpenseCategory | None = None,
    ) -> list[RuleResult]:
        return [rule.evaluate(transaction, predicted_category) for rule in self.rules]

    @staticmethod
    def get_triggered(results: list[RuleResult]) -> list[RuleResult]:
        """Return triggered results sorted by severity (most severe first)."""
        triggered = [r for r in results if r.triggered]
        return sorted(triggered, key=lambda r: ACTION_SEVERITY.get(r.action, 0), reverse=True)

    @staticmethod
    def _default_rules() -> list[Rule]:
        def _effective_category(
            txn: Transaction, predicted: ExpenseCategory | None
        ) -> ExpenseCategory | None:
            return txn.category or predicted

        return [
            Rule(
                name="meals_limit",
                condition=lambda txn, pred: _effective_category(txn, pred)
                == ExpenseCategory.MEALS
                and txn.amount > 100,
                action=DecisionAction.FLAG,
                reason_template="Meal expense of ${t.amount:.2f} exceeds $100 limit.",
            ),
            Rule(
                name="travel_limit",
                condition=lambda txn, pred: _effective_category(txn, pred)
                == ExpenseCategory.TRAVEL
                and txn.amount > 150,
                action=DecisionAction.FLAG,
                reason_template="Travel expense of ${t.amount:.2f} exceeds $150 limit.",
            ),
            Rule(
                name="saas_approval",
                condition=lambda txn, pred: _effective_category(txn, pred)
                == ExpenseCategory.SAAS
                and txn.amount > 500,
                action=DecisionAction.REQUIRE_APPROVAL,
                reason_template="SaaS expense of ${t.amount:.2f} requires approval (>$500).",
            ),
            Rule(
                name="cross_border",
                condition=lambda txn, _: txn.country != txn.employee_country,
                action=DecisionAction.FLAG,
                reason_template="Cross-border transaction: merchant in {t.country}, employee in {t.employee_country}.",
            ),
            Rule(
                name="entertainment_flag",
                condition=lambda txn, pred: _effective_category(txn, pred)
                == ExpenseCategory.ENTERTAINMENT,
                action=DecisionAction.FLAG,
                reason_template="Entertainment expenses are always flagged for review.",
            ),
        ]
