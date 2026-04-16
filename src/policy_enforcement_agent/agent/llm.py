from __future__ import annotations

import json
import os

from policy_enforcement_agent.agent.models import (
    DecisionAction,
    ExpenseCategory,
    LLMOutput,
    RiskLevel,
    Transaction,
)

_SYSTEM_PROMPT = """\
You are an expense policy classification agent. Given a transaction, you must:
1. Predict the most likely expense category.
2. Assess the risk level (low/medium/high).
3. Provide brief reasoning for your assessment.
4. Suggest a decision (approve/flag/require_approval/reject).
5. Provide a confidence score between 0.0 and 1.0.

Valid categories: meals, travel, saas, office_supplies, entertainment, other
Valid risk levels: low, medium, high
Valid decisions: approve, flag, require_approval, reject

Respond with ONLY valid JSON matching this exact schema:
{
  "predicted_category": "<category>",
  "risk_level": "<risk>",
  "reasoning": "<brief explanation>",
  "suggested_decision": "<decision>",
  "confidence": <float 0.0-1.0>
}"""


class LLMError(Exception):
    """Base exception for LLM failures."""


class LLMConfigError(LLMError):
    """Configuration error (missing API key, etc.)."""


class LLMClient:
    """Unified client supporting Anthropic and OpenAI providers."""

    def __init__(self, provider: str | None = None) -> None:
        self.provider = provider or os.getenv("PEA_LLM_PROVIDER", "anthropic")
        self.api_key = self._load_api_key()
        self.model = os.getenv(
            "PEA_MODEL",
            "claude-sonnet-4-20250514" if self.provider == "anthropic" else "gpt-4o",
        )
        self._client = self._init_client()

    def _load_api_key(self) -> str:
        if self.provider == "anthropic":
            key = os.getenv("PEA_ANTHROPIC_API_KEY")
        else:
            key = os.getenv("PEA_OPENAI_API_KEY")
        if not key:
            raise LLMConfigError(
                f"Missing API key. Set PEA_{self.provider.upper()}_API_KEY."
            )
        return key

    def _init_client(self) -> object:
        if self.provider == "anthropic":
            import anthropic

            return anthropic.Anthropic(api_key=self.api_key)
        else:
            import openai

            return openai.OpenAI(api_key=self.api_key)

    def classify_transaction(self, transaction: Transaction) -> tuple[LLMOutput, int, int]:
        """Classify a transaction using the LLM.

        Returns (LLMOutput, input_tokens, output_tokens).
        Raises LLMError on any failure.
        """
        user_message = (
            f"Employee: {transaction.employee}\n"
            f"Amount: ${transaction.amount:.2f}\n"
            f"Merchant: {transaction.merchant}\n"
            f"Category: {transaction.category.value if transaction.category else 'unknown'}\n"
            f"Country: {transaction.country}\n"
            f"Employee Country: {transaction.employee_country}\n"
            f"Description: {transaction.description or 'N/A'}"
        )

        try:
            if self.provider == "anthropic":
                return self._call_anthropic(user_message)
            return self._call_openai(user_message)
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError(f"LLM call failed: {exc}") from exc

    def _call_anthropic(self, user_message: str) -> tuple[LLMOutput, int, int]:
        import anthropic

        client: anthropic.Anthropic = self._client  # type: ignore[assignment]
        response = client.messages.create(
            model=self.model,
            max_tokens=512,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )

        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens

        # Extract text from response content blocks.
        text = ""
        for block in response.content:
            if hasattr(block, "text"):
                text += block.text

        llm_output = _parse_llm_json(text)
        return llm_output, input_tokens, output_tokens

    def _call_openai(self, user_message: str) -> tuple[LLMOutput, int, int]:
        from openai import OpenAI

        client: OpenAI = self._client  # type: ignore[assignment]
        response = client.chat.completions.create(
            model=self.model,
            max_tokens=512,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
        )

        input_tokens = response.usage.prompt_tokens if response.usage else 0
        output_tokens = response.usage.completion_tokens if response.usage else 0

        text = response.choices[0].message.content or ""
        llm_output = _parse_llm_json(text)
        return llm_output, input_tokens, output_tokens


def _parse_llm_json(raw: str) -> LLMOutput:
    """Parse LLM response text into a validated LLMOutput."""
    # Strip markdown code fences if present.
    text = raw.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        # Remove first and last lines (code fence markers).
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines)

    data = json.loads(text)

    # Normalize string values to match enum names.
    data["predicted_category"] = data.get("predicted_category", "other").lower()
    data["risk_level"] = data.get("risk_level", "medium").lower()
    data["suggested_decision"] = data.get("suggested_decision", "flag").lower()

    return LLMOutput.model_validate(data)
