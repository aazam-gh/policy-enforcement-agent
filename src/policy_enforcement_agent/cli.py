from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, Optional

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from policy_enforcement_agent.agent.decision_engine import DecisionEngine
from policy_enforcement_agent.agent.models import DecisionAction, Transaction
from policy_enforcement_agent.utils.logger import AuditLogger

load_dotenv()

app = typer.Typer(
    name="policy-enforcement-agent",
    help="Autonomous Expense Policy Enforcement Agent",
    no_args_is_help=True,
)
console = Console()

_ACTION_COLORS = {
    DecisionAction.APPROVE: "green",
    DecisionAction.FLAG: "yellow",
    DecisionAction.REQUIRE_APPROVAL: "dark_orange",
    DecisionAction.REJECT: "red",
}


def _parse_transaction(json_str: str) -> Transaction:
    """Parse and validate a transaction from JSON string."""
    data = json.loads(json_str)
    # Normalize category to lowercase for enum matching.
    if "category" in data and isinstance(data["category"], str):
        data["category"] = data["category"].lower()
    return Transaction.model_validate(data)


def _interactive_transaction() -> Transaction:
    """Prompt user for each transaction field."""
    employee = typer.prompt("Employee name")
    amount = float(typer.prompt("Amount"))
    merchant = typer.prompt("Merchant")
    category = typer.prompt("Category (meals/travel/saas/office_supplies/entertainment/other)", default="other")
    country = typer.prompt("Transaction country (ISO code)", default="US")
    employee_country = typer.prompt("Employee home country (ISO code)", default="US")
    description = typer.prompt("Description (optional)", default="")

    return Transaction(
        employee=employee,
        amount=amount,
        merchant=merchant,
        category=category if category else None,
        country=country,
        employee_country=employee_country,
        description=description or None,
    )


def _print_decision(result) -> None:
    """Render the decision result as a Rich panel + tables."""
    from policy_enforcement_agent.agent.models import Decision

    d: Decision = result
    color = _ACTION_COLORS.get(d.final_action, "white")

    # Decision panel.
    panel = Panel(
        f"[bold {color}]{d.final_action.value.upper()}[/]\n"
        f"Confidence: {d.confidence:.2f}\n"
        f"{'[dim]FALLBACK MODE[/]  ' if d.fallback_mode else ''}"
        f"Model: {d.model_used or 'N/A'}\n\n"
        f"{d.reasoning}",
        title=f"Decision for {d.transaction.merchant} — ${d.transaction.amount:.2f}",
        border_style=color,
    )
    console.print(panel)

    # Triggered rules table.
    triggered = [r for r in d.rule_results if r.triggered]
    if triggered:
        rules_table = Table(title="Triggered Rules", show_header=True, header_style="bold")
        rules_table.add_column("Rule")
        rules_table.add_column("Action")
        rules_table.add_column("Reason")
        for r in triggered:
            rules_table.add_row(r.rule_name, r.action.value, r.reason)
        console.print(rules_table)

    # Metrics table.
    engine = _get_engine()
    console.print(engine.metrics.rich_table())


def _get_engine() -> DecisionEngine:
    """Create or retrieve the decision engine."""
    return DecisionEngine()


@app.command()
def submit(
    json_data: Annotated[Optional[str], typer.Option("--json", "-j", help="Transaction as JSON string")] = None,
    interactive: Annotated[bool, typer.Option("--interactive", "-i", help="Prompt for fields")] = False,
) -> None:
    """Evaluate a transaction against expense policies."""
    try:
        if json_data:
            txn = _parse_transaction(json_data)
        elif interactive:
            txn = _interactive_transaction()
        else:
            console.print("[red]Provide --json or --interactive[/]")
            raise typer.Exit(code=1)
    except (json.JSONDecodeError, Exception) as exc:
        console.print(f"[red]Invalid input: {exc}[/]")
        raise typer.Exit(code=1) from exc

    engine = _get_engine()
    decision = engine.evaluate(txn)
    _print_decision(decision)


@app.command()
def audit(
    limit: Annotated[int, typer.Option("--limit", "-l", help="Max rows")] = 20,
    action: Annotated[Optional[str], typer.Option("--action", "-a", help="Filter by action")] = None,
    employee: Annotated[Optional[str], typer.Option("--employee", "-e", help="Filter by employee")] = None,
) -> None:
    """View recent audit log entries."""
    logger = AuditLogger()
    action_filter = DecisionAction(action.lower()) if action else None
    entries = logger.query(limit=limit, action=action_filter, employee=employee)

    if not entries:
        console.print("[dim]No audit log entries found.[/]")
        return

    table = Table(title="Audit Log", show_header=True, header_style="bold cyan")
    table.add_column("ID", justify="right")
    table.add_column("Timestamp")
    table.add_column("Employee")
    table.add_column("Merchant")
    table.add_column("Amount", justify="right")
    table.add_column("Action")
    table.add_column("Model")
    table.add_column("Fallback")

    for entry in entries:
        try:
            txn_data = json.loads(entry.transaction_json)
            employee_name = txn_data.get("employee", "?")
            merchant = txn_data.get("merchant", "?")
            amount = f"${txn_data.get('amount', 0):.2f}"
        except (json.JSONDecodeError, KeyError):
            employee_name = "?"
            merchant = "?"
            amount = "?"

        color = _ACTION_COLORS.get(entry.final_action, "white")
        table.add_row(
            str(entry.id),
            entry.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            employee_name,
            merchant,
            amount,
            f"[{color}]{entry.final_action.value}[/]",
            entry.model_used or "N/A",
            "Yes" if entry.fallback_mode else "No",
        )

    console.print(table)


@app.command(name="what-if")
def what_if(
    json_data: Annotated[Optional[str], typer.Option("--json", "-j", help="Transaction as JSON string")] = None,
    interactive: Annotated[bool, typer.Option("--interactive", "-i", help="Prompt for fields")] = False,
) -> None:
    """Hypothetical evaluation — no audit log written."""
    try:
        if json_data:
            txn = _parse_transaction(json_data)
        elif interactive:
            txn = _interactive_transaction()
        else:
            console.print("[red]Provide --json or --interactive[/]")
            raise typer.Exit(code=1)
    except (json.JSONDecodeError, Exception) as exc:
        console.print(f"[red]Invalid input: {exc}[/]")
        raise typer.Exit(code=1) from exc

    engine = _get_engine()
    decision = engine.evaluate(txn, dry_run=True)

    console.print("[bold yellow][HYPOTHETICAL — not logged][/]")

    color = _ACTION_COLORS.get(decision.final_action, "white")
    panel = Panel(
        f"[bold {color}]{decision.final_action.value.upper()}[/]\n"
        f"Confidence: {decision.confidence:.2f}\n"
        f"Model: {decision.model_used or 'N/A'}\n\n"
        f"{decision.reasoning}",
        title=f"What-If: {decision.transaction.merchant} — ${decision.transaction.amount:.2f}",
        border_style=color,
    )
    console.print(panel)

    triggered = [r for r in decision.rule_results if r.triggered]
    if triggered:
        rules_table = Table(title="Triggered Rules", show_header=True, header_style="bold")
        rules_table.add_column("Rule")
        rules_table.add_column("Action")
        rules_table.add_column("Reason")
        for r in triggered:
            rules_table.add_row(r.rule_name, r.action.value, r.reason)
        console.print(rules_table)

    console.print(engine.metrics.rich_table())


if __name__ == "__main__":
    app()
