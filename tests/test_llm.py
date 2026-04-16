import json
from unittest.mock import MagicMock, patch

import pytest

from policy_enforcement_agent.agent.llm import LLMClient, LLMConfigError, LLMError, _parse_llm_json
from policy_enforcement_agent.agent.models import DecisionAction, ExpenseCategory, RiskLevel, Transaction


def _txn() -> Transaction:
    return Transaction(
        employee="John",
        amount=50,
        merchant="Starbucks",
        category=ExpenseCategory.MEALS,
        country="US",
    )


class TestParseLlmJson:
    def test_valid_json(self):
        raw = json.dumps({
            "predicted_category": "meals",
            "risk_level": "low",
            "reasoning": "Coffee",
            "suggested_decision": "approve",
            "confidence": 0.9,
        })
        out = _parse_llm_json(raw)
        assert out.predicted_category == ExpenseCategory.MEALS
        assert out.risk_level == RiskLevel.LOW
        assert out.confidence == 0.9

    def test_code_fence_stripped(self):
        raw = '```json\n{"predicted_category": "travel", "risk_level": "medium", "reasoning": "test", "suggested_decision": "flag", "confidence": 0.5}\n```'
        out = _parse_llm_json(raw)
        assert out.predicted_category == ExpenseCategory.TRAVEL

    def test_uppercase_normalized(self):
        raw = '{"predicted_category": "TRAVEL", "risk_level": "HIGH", "reasoning": "test", "suggested_decision": "REJECT", "confidence": 0.7}'
        out = _parse_llm_json(raw)
        assert out.predicted_category == ExpenseCategory.TRAVEL
        assert out.risk_level == RiskLevel.HIGH


class TestLLMClientConfig:
    def test_missing_key_raises(self):
        with patch.dict("os.environ", {}, clear=True):
            with pytest.raises(LLMConfigError, match="Missing API key"):
                LLMClient(provider="anthropic")

    def test_missing_openai_key(self):
        with patch.dict("os.environ", {}, clear=True):
            with pytest.raises(LLMConfigError):
                LLMClient(provider="openai")


class TestAnthropicCall:
    @patch.dict("os.environ", {"PEA_ANTHROPIC_API_KEY": "test-key"})
    def test_successful_call(self):
        mock_response = MagicMock()
        mock_response.usage.input_tokens = 100
        mock_response.usage.output_tokens = 50
        block = MagicMock()
        block.text = json.dumps({
            "predicted_category": "meals",
            "risk_level": "low",
            "reasoning": "test",
            "suggested_decision": "approve",
            "confidence": 0.9,
        })
        mock_response.content = [block]

        with patch("anthropic.Anthropic") as mock_cls:
            mock_cls.return_value.messages.create.return_value = mock_response
            client = LLMClient(provider="anthropic")
            output, in_tok, out_tok = client.classify_transaction(_txn())

        assert output.predicted_category == ExpenseCategory.MEALS
        assert in_tok == 100
        assert out_tok == 50

    @patch.dict("os.environ", {"PEA_ANTHROPIC_API_KEY": "test-key"})
    def test_api_failure(self):
        with patch("anthropic.Anthropic") as mock_cls:
            mock_cls.return_value.messages.create.side_effect = Exception("API down")
            client = LLMClient(provider="anthropic")
            with pytest.raises(LLMError, match="LLM call failed"):
                client.classify_transaction(_txn())
