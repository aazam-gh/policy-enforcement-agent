from __future__ import annotations

from dataclasses import dataclass, field

from rich.table import Table

# Approximate per-1k-token pricing (USD).
_MODEL_COST_PER_1K: dict[str, dict[str, float]] = {
    "claude-sonnet-4-20250514": {"input": 0.003, "output": 0.015},
    "claude-haiku-4-5-20251001": {"input": 0.001, "output": 0.005},
    "gpt-4o": {"input": 0.0025, "output": 0.01},
    "gpt-4o-mini": {"input": 0.00015, "output": 0.0006},
}


@dataclass
class MetricsSummary:
    llm_calls: int = 0
    llm_failures: int = 0
    avg_llm_latency_ms: float = 0.0
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    overall_latency_ms: float = 0.0


class MetricsCollector:
    """Tracks latency, token usage, and cost for the decision pipeline."""

    def __init__(self) -> None:
        self._llm_calls: int = 0
        self._llm_failures: int = 0
        self._total_llm_latency_ms: float = 0.0
        self._total_tokens: int = 0
        self._total_cost_usd: float = 0.0
        self._overall_latency_ms: float = 0.0

    def record_llm_call(
        self, latency_ms: float, input_tokens: int, output_tokens: int, model: str
    ) -> None:
        self._llm_calls += 1
        self._total_llm_latency_ms += latency_ms
        total = input_tokens + output_tokens
        self._total_tokens += total

        pricing = _MODEL_COST_PER_1K.get(model)
        if pricing:
            self._total_cost_usd += (
                input_tokens / 1000 * pricing["input"]
                + output_tokens / 1000 * pricing["output"]
            )

    def record_llm_failure(self) -> None:
        self._llm_failures += 1

    def record_overall_latency(self, latency_ms: float) -> None:
        self._overall_latency_ms = latency_ms

    def get_summary(self) -> MetricsSummary:
        return MetricsSummary(
            llm_calls=self._llm_calls,
            llm_failures=self._llm_failures,
            avg_llm_latency_ms=(
                self._total_llm_latency_ms / self._llm_calls
                if self._llm_calls
                else 0.0
            ),
            total_tokens=self._total_tokens,
            total_cost_usd=self._total_cost_usd,
            overall_latency_ms=self._overall_latency_ms,
        )

    def rich_table(self) -> Table:
        s = self.get_summary()
        table = Table(title="Observability", show_header=True, header_style="bold cyan")
        table.add_column("Metric", style="dim")
        table.add_column("Value", style="bold")
        table.add_row("LLM Calls", str(s.llm_calls))
        table.add_row("LLM Failures", str(s.llm_failures))
        table.add_row("Avg LLM Latency", f"{s.avg_llm_latency_ms:.0f} ms")
        table.add_row("Total Tokens", str(s.total_tokens))
        table.add_row("Est. Cost", f"${s.total_cost_usd:.4f}")
        table.add_row("Overall Latency", f"{s.overall_latency_ms:.0f} ms")
        return table
