# Policy Enforcement Agent

An autonomous expense policy enforcement CLI that combines deterministic rules with LLM classification to evaluate financial transactions against company policy.

## How It Works

Policy Enforcement Agent runs a four-stage pipeline on every transaction:

```
Transaction → LLM Classification → Rule Engine → Guardrail Validation → Decision
```

1. **LLM Classification** — An LLM predicts the expense category, assesses risk, suggests a decision, and returns a confidence score.
2. **Rule Engine** — Deterministic policy rules are evaluated against the transaction (and the LLM's predicted category). Rules execute in microseconds and are fully auditable.
3. **Merge** — Results are merged. Triggered rules always override the LLM suggestion — the LLM can never downgrade a policy violation.
4. **Guardrails** — A safety layer ensures the final action severity matches or exceeds the most severe triggered rule.

If the LLM is unavailable (missing key, API failure), the agent falls back to rules-only mode with reduced confidence scores and continues operating.

### Policy Rules

| Rule | Condition | Action |
|------|-----------|--------|
| `meals_limit` | Meals > $100 | Flag |
| `travel_limit` | Travel > $150 | Flag |
| `saas_approval` | SaaS > $500 | Require Approval |
| `cross_border` | Merchant country differs from employee country | Flag |
| `entertainment_flag` | Any entertainment expense | Flag |

### Decision Actions (severity order)

`APPROVE` → `FLAG` → `REQUIRE_APPROVAL` → `REJECT`

## Install

```bash
pip install policy-enforcement-agent
```

Or from source:

```bash
git clone <repo-url> && cd policy-enforcement-agent
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Edit `.env` and add your API key:

```bash
PEA_LLM_PROVIDER=anthropic          # or "openai"
PEA_ANTHROPIC_API_KEY=sk-ant-...    # your key here
```

Requires Python 3.11+.

## Usage

### Submit a transaction

```bash
# Via JSON
policy-enforcement-agent submit --json '{"employee":"John Doe","amount":45,"merchant":"Chipotle","category":"meals","country":"US","employee_country":"US"}'

# Interactive mode
policy-enforcement-agent submit --interactive
```

### Run a what-if (no audit log written)

```bash
policy-enforcement-agent what-if --json '{"employee":"Jane","amount":600,"merchant":"Salesforce","category":"saas","country":"US","employee_country":"US"}'
```

### View audit logs

```bash
policy-enforcement-agent audit --limit 10
policy-enforcement-agent audit --action flag --employee "John"
```

### Run tests

```bash
pytest
```

## Demo

This walkthrough demonstrates the decision pipeline across five scenarios, covering approvals, rule violations, multiple triggers, hypothetical evaluations, and fallback mode.

### Scenario 1: Legitimate meal — approved

```bash
policy-enforcement-agent submit --json '{
  "employee": "Alice Chen",
  "amount": 32.50,
  "merchant": "Panera Bread",
  "category": "meals",
  "country": "US",
  "employee_country": "US"
}'
```

```
╭─ Decision for Panera Bread — $32.50 ───────────────────────────╮
│ APPROVE                                                         │
│ Confidence: 0.63                                                │
│ Model: claude-sonnet-4-20250514                                 │
│                                                                 │
│ Meal expense within policy limits. Low risk transaction.        │
╰─────────────────────────────────────────────────────────────────╯

┌───────────────────── Observability ─────────────────────┐
│ Metric            │ Value                              │
│ LLM Calls         │ 1                                  │
│ Avg LLM Latency   │ 812 ms                             │
│ Total Tokens      │ 387                                │
│ Est. Cost         │ $0.0031                            │
│ Overall Latency   │ 820 ms                             │
└──────────────────────────────────────────────────────────┘
```

No rules triggered. LLM classifies as low risk, transaction approved at ~0.63 confidence (LLM confidence scaled by 0.7).

### Scenario 2: Oversized meal — flagged by rule

```bash
policy-enforcement-agent submit --json '{
  "employee": "Bob Martinez",
  "amount": 180.00,
  "merchant": "Nobu Restaurant",
  "category": "meals",
  "country": "US",
  "employee_country": "US"
}'
```

```
╭─ Decision for Nobu Restaurant — $180.00 ───────────────────────╮
│ FLAG                                                            │
│ Confidence: 1.00                                                │
│ Model: claude-sonnet-4-20250514                                 │
│                                                                 │
│ Meal expense of $180.00 exceeds $100 limit.                    │
╰─────────────────────────────────────────────────────────────────╯

┌─────────────────── Triggered Rules ────────────────────┐
│ Rule          │ Action │ Reason                         │
│ meals_limit   │ flag   │ Meal expense of $180.00        │
│               │        │ exceeds $100 limit.            │
└─────────────────────────────────────────────────────────┘

┌───────────────────── Observability ─────────────────────┐
│ Metric            │ Value                              │
│ LLM Calls         │ 1                                  │
│ Avg LLM Latency   │ 790 ms                             │
│ Total Tokens      │ 402                                │
│ Est. Cost         │ $0.0034                            │
│ Overall Latency   │ 798 ms                             │
└──────────────────────────────────────────────────────────┘
```

The `meals_limit` rule fires at confidence 1.0, overriding whatever the LLM suggested. Rules are ground truth.

### Scenario 3: Cross-border travel — multiple rules triggered

```bash
policy-enforcement-agent submit --json '{
  "employee": "Sarah Kim",
  "amount": 220.00,
  "merchant": "Hilton Dubai",
  "category": "travel",
  "country": "AE",
  "employee_country": "US"
}'
```

```
╭─ Decision for Hilton Dubai — $220.00 ──────────────────────────╮
│ FLAG                                                            │
│ Confidence: 1.00                                                │
│ Model: claude-sonnet-4-20250514                                 │
│                                                                 │
│ Travel expense of $220.00 exceeds $150 limit. Cross-border     │
│ transaction: merchant in AE, employee in US.                    │
╰─────────────────────────────────────────────────────────────────╯

┌─────────────────── Triggered Rules ────────────────────┐
│ Rule            │ Action │ Reason                       │
│ travel_limit    │ flag   │ Travel expense of $220.00    │
│                 │        │ exceeds $150 limit.          │
│ cross_border    │ flag   │ Cross-border transaction:    │
│                 │        │ merchant in AE, employee US. │
└─────────────────────────────────────────────────────────┘

┌───────────────────── Observability ─────────────────────┐
│ Metric            │ Value                              │
│ LLM Calls         │ 1                                  │
│ Avg LLM Latency   │ 845 ms                             │
│ Total Tokens      │ 415                                │
│ Est. Cost         │ $0.0036                            │
│ Overall Latency   │ 852 ms                             │
└──────────────────────────────────────────────────────────┘
```

Two rules trigger simultaneously. The most severe action (`flag`) wins and both reasons are reported in the audit trail.

### Scenario 4: SaaS over $500 — requires approval

```bash
policy-enforcement-agent what-if --json '{
  "employee": "Dev Team Lead",
  "amount": 2400.00,
  "merchant": "AWS",
  "category": "saas",
  "country": "US",
  "employee_country": "US"
}'
```

```
[HYPOTHETICAL — not logged]

╭─ What-If: AWS — $2400.00 ──────────────────────────────────────╮
│ REQUIRE_APPROVAL                                                │
│ Confidence: 1.00                                                │
│ Model: claude-sonnet-4-20250514                                 │
│                                                                 │
│ SaaS expense of $2400.00 requires approval (>$500).            │
╰─────────────────────────────────────────────────────────────────╯

┌─────────────────── Triggered Rules ────────────────────┐
│ Rule            │ Action             │ Reason           │
│ saas_approval   │ require_approval   │ SaaS expense of  │
│                 │                    │ $2400.00 requires │
│                 │                    │ approval (>$500). │
└─────────────────────────────────────────────────────────┘
```

The `saas_approval` rule triggers a `require_approval` action. Using `what-if` keeps this out of the audit log — useful for testing policy impact before submitting.

### Scenario 5: Fallback mode (no API key)

```bash
# With PEA_ANTHROPIC_API_KEY unset
policy-enforcement-agent submit --json '{
  "employee": "Test User",
  "amount": 15.00,
  "merchant": "Starbucks",
  "category": "meals",
  "country": "US",
  "employee_country": "US"
}'
```

```
╭─ Decision for Starbucks — $15.00 ──────────────────────────────╮
│ APPROVE                                                         │
│ Confidence: 0.30                                                │
│ FALLBACK MODE  Model: N/A                                       │
│                                                                 │
│ No rules triggered. LLM unavailable (fallback mode).            │
│ Approved with low confidence.                                   │
╰─────────────────────────────────────────────────────────────────╯

┌───────────────────── Observability ─────────────────────┐
│ Metric            │ Value                              │
│ LLM Calls         │ 0                                  │
│ LLM Failures      │ 0                                  │
│ Overall Latency   │ 0 ms                               │
└──────────────────────────────────────────────────────────┘
```

Without an LLM, the agent falls back to rules-only mode. No rules are triggered, so the transaction is approved — but at reduced confidence (0.30 instead of ~0.70). The system never crashes due to a missing API key.

### Review the audit trail

After submitting the transactions above:

```bash
policy-enforcement-agent audit --limit 5
```

```
┌─────────────────────────────── Audit Log ───────────────────────────────────────────┐
│ ID │ Timestamp          │ Employee      │ Merchant         │ Amount   │ Action      │
│ 3  │ 2026-04-16 14:32:01 │ Sarah Kim    │ Hilton Dubai     │ $220.00  │ flag        │
│ 2  │ 2026-04-16 14:31:45 │ Bob Martinez │ Nobu Restaurant  │ $180.00  │ flag        │
│ 1  │ 2026-04-16 14:31:22 │ Alice Chen   │ Panera Bread     │ $32.50   │ approve     │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

Every decision is recorded to a SQLite audit log with full context — transaction details, LLM output, triggered rules, and the final reasoning chain. Filter by action or employee to drill down.

## Architecture

```
src/policy_enforcement_agent/
  cli.py                   CLI entry point (Typer)
  agent/
    models.py               Pydantic models (Transaction, Decision, enums)
    policy_engine.py        Deterministic rule engine
    llm.py                  LLM client (Anthropic / OpenAI)
    decision_engine.py      Hybrid orchestrator (LLM + rules + guardrails)
    guardrails.py           Safety validation layer
  utils/
    logger.py               SQLite audit logging
    metrics.py              Latency, token, and cost tracking
tests/                      61 unit tests
```

```
Transaction Input (CLI)
        │
        ▼
┌─ DecisionEngine ─────────────────────────┐
│  1. LLMClient → LLMOutput               │
│     (classify, assess risk, suggest)     │
│                                          │
│  2. PolicyEngine → list[RuleResult]      │
│     (deterministic rules)                │
│                                          │
│  3. _merge() → rules override LLM        │
│                                          │
│  4. Guardrails validation                │
│                                          │
│  5. AuditLogger → SQLite (skip if dry)   │
│  6. MetricsCollector → latency/cost      │
└──────────────────────────────────────────┘
        │
        ▼
   Decision output (Rich formatted)
```

### Key design properties

- **Rule supremacy** — deterministic rules are ground truth; the LLM cannot downgrade a violation
- **Graceful degradation** — operates in rules-only mode if the LLM is unavailable
- **Audit-first** — every decision is logged with full context for compliance
- **Cost-aware** — tracks token usage and estimated cost per LLM call
- **Provider-agnostic** — works with Anthropic Claude or OpenAI GPT models

## Configuration

All settings are via environment variables (`.env` file supported):

| Variable | Default | Description |
|----------|---------|-------------|
| `PEA_LLM_PROVIDER` | `anthropic` | LLM provider (`anthropic` or `openai`) |
| `PEA_ANTHROPIC_API_KEY` | — | Anthropic API key |
| `PEA_OPENAI_API_KEY` | — | OpenAI API key |
| `PEA_MODEL` | `claude-sonnet-4-20250514` | Model to use |
| `PEA_DB_PATH` | `data/audit_logs.db` | Audit database path |

## License

MIT
# policy-enforcement-agent
