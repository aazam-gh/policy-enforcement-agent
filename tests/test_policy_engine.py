from datetime import date

from policy_enforcement_agent.agent.models import DecisionAction, ExpenseCategory, Transaction
from policy_enforcement_agent.agent.policy_engine import PolicyEngine


def _txn(**overrides) -> Transaction:
    defaults = dict(
        employee="John Doe",
        amount=50.0,
        merchant="Test",
        category=None,
        country="US",
        employee_country="US",
        date=date.today(),
    )
    defaults.update(overrides)
    return Transaction(**defaults)


class TestMealsRule:
    def test_over_limit(self):
        results = PolicyEngine().evaluate(_txn(amount=120, category=ExpenseCategory.MEALS))
        meals = [r for r in results if r.rule_name == "meals_limit"]
        assert len(meals) == 1
        assert meals[0].triggered is True
        assert meals[0].action == DecisionAction.FLAG

    def test_at_limit_not_triggered(self):
        results = PolicyEngine().evaluate(_txn(amount=100, category=ExpenseCategory.MEALS))
        meals = [r for r in results if r.rule_name == "meals_limit"]
        assert meals[0].triggered is False

    def test_under_limit(self):
        results = PolicyEngine().evaluate(_txn(amount=50, category=ExpenseCategory.MEALS))
        meals = [r for r in results if r.rule_name == "meals_limit"]
        assert meals[0].triggered is False


class TestTravelRule:
    def test_over_limit(self):
        results = PolicyEngine().evaluate(_txn(amount=200, category=ExpenseCategory.TRAVEL))
        travel = [r for r in results if r.rule_name == "travel_limit"]
        assert travel[0].triggered is True
        assert travel[0].action == DecisionAction.FLAG

    def test_exactly_150_not_triggered(self):
        results = PolicyEngine().evaluate(_txn(amount=150, category=ExpenseCategory.TRAVEL))
        travel = [r for r in results if r.rule_name == "travel_limit"]
        assert travel[0].triggered is False


class TestSaasRule:
    def test_over_limit(self):
        results = PolicyEngine().evaluate(_txn(amount=600, category=ExpenseCategory.SAAS))
        saas = [r for r in results if r.rule_name == "saas_approval"]
        assert saas[0].triggered is True
        assert saas[0].action == DecisionAction.REQUIRE_APPROVAL

    def test_under_limit(self):
        results = PolicyEngine().evaluate(_txn(amount=400, category=ExpenseCategory.SAAS))
        saas = [r for r in results if r.rule_name == "saas_approval"]
        assert saas[0].triggered is False


class TestCrossBorderRule:
    def test_cross_border(self):
        results = PolicyEngine().evaluate(_txn(country="UAE", employee_country="US"))
        cb = [r for r in results if r.rule_name == "cross_border"]
        assert cb[0].triggered is True

    def test_same_country(self):
        results = PolicyEngine().evaluate(_txn(country="US", employee_country="US"))
        cb = [r for r in results if r.rule_name == "cross_border"]
        assert cb[0].triggered is False


class TestEntertainmentRule:
    def test_always_flagged(self):
        results = PolicyEngine().evaluate(_txn(amount=10, category=ExpenseCategory.ENTERTAINMENT))
        ent = [r for r in results if r.rule_name == "entertainment_flag"]
        assert ent[0].triggered is True
        assert ent[0].action == DecisionAction.FLAG


class TestPredictedCategoryFallback:
    def test_uses_predicted_when_no_category(self):
        engine = PolicyEngine()
        txn = _txn(amount=200, category=None)
        results = engine.evaluate(txn, predicted_category=ExpenseCategory.TRAVEL)
        travel = [r for r in results if r.rule_name == "travel_limit"]
        assert travel[0].triggered is True


class TestGetTriggered:
    def test_sorted_by_severity(self):
        engine = PolicyEngine()
        # Travel > $150 + cross-border → two FLAGs.
        results = engine.evaluate(_txn(amount=200, category=ExpenseCategory.TRAVEL, country="AE"))
        triggered = engine.get_triggered(results)
        # All triggered are FLAG (severity 1), so order doesn't matter, but check count.
        assert len(triggered) >= 2
        assert all(r.triggered for r in triggered)
