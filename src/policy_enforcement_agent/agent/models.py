import datetime as _dt
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class ExpenseCategory(str, Enum):
    MEALS = "meals"
    TRAVEL = "travel"
    SAAS = "saas"
    OFFICE_SUPPLIES = "office_supplies"
    ENTERTAINMENT = "entertainment"
    OTHER = "other"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class DecisionAction(str, Enum):
    APPROVE = "approve"
    FLAG = "flag"
    REQUIRE_APPROVAL = "require_approval"
    REJECT = "reject"


# Severity ordering for escalation logic.
ACTION_SEVERITY: dict[DecisionAction, int] = {
    DecisionAction.APPROVE: 0,
    DecisionAction.FLAG: 1,
    DecisionAction.REQUIRE_APPROVAL: 2,
    DecisionAction.REJECT: 3,
}


class Transaction(BaseModel):
    employee: str
    amount: float = Field(gt=0)
    merchant: str
    category: ExpenseCategory | None = None
    country: str = Field(description="Transaction country (ISO 3166-1 alpha-2)")
    employee_country: str = Field(
        default="US", description="Employee's home country (ISO 3166-1 alpha-2)"
    )
    description: str | None = None
    date: _dt.date = Field(default_factory=_dt.date.today)


class LLMOutput(BaseModel):
    predicted_category: ExpenseCategory
    risk_level: RiskLevel
    reasoning: str
    suggested_decision: DecisionAction
    confidence: float = Field(ge=0.0, le=1.0)


class RuleResult(BaseModel):
    rule_name: str
    triggered: bool
    action: DecisionAction
    reason: str
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)


class Decision(BaseModel):
    transaction: Transaction
    llm_output: LLMOutput | None = None
    rule_results: list[RuleResult] = []
    final_action: DecisionAction
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str
    audit_log_id: int | None = None
    fallback_mode: bool = False
    model_used: str | None = None


class AuditLogEntry(BaseModel):
    id: int | None = None
    timestamp: _dt.datetime
    transaction_json: str
    llm_output_json: str | None = None
    rule_results_json: str
    final_action: DecisionAction
    reasoning: str
    model_used: str | None = None
    fallback_mode: bool = False
