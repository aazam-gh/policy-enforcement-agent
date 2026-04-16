from policy_enforcement_agent.utils.metrics import MetricsCollector


class TestMetricsCollector:
    def test_record_llm_call(self):
        m = MetricsCollector()
        m.record_llm_call(latency_ms=500, input_tokens=100, output_tokens=50, model="gpt-4o")
        s = m.get_summary()
        assert s.llm_calls == 1
        assert s.total_tokens == 150
        assert s.avg_llm_latency_ms == 500.0

    def test_multiple_calls_average(self):
        m = MetricsCollector()
        m.record_llm_call(100, 50, 50, "gpt-4o")
        m.record_llm_call(300, 100, 100, "gpt-4o")
        s = m.get_summary()
        assert s.llm_calls == 2
        assert s.avg_llm_latency_ms == 200.0

    def test_failure_tracking(self):
        m = MetricsCollector()
        m.record_llm_failure()
        m.record_llm_failure()
        assert m.get_summary().llm_failures == 2

    def test_overall_latency(self):
        m = MetricsCollector()
        m.record_overall_latency(42.5)
        assert m.get_summary().overall_latency_ms == 42.5

    def test_cost_estimation(self):
        m = MetricsCollector()
        # gpt-4o: input $0.0025/1k, output $0.01/1k
        m.record_llm_call(100, 1000, 500, "gpt-4o")
        s = m.get_summary()
        expected = (1000 / 1000 * 0.0025) + (500 / 1000 * 0.01)
        assert abs(s.total_cost_usd - expected) < 0.0001

    def test_unknown_model_no_cost(self):
        m = MetricsCollector()
        m.record_llm_call(100, 100, 100, "unknown-model")
        assert m.get_summary().total_cost_usd == 0.0

    def test_rich_table(self):
        m = MetricsCollector()
        m.record_llm_call(100, 50, 50, "gpt-4o")
        m.record_overall_latency(200)
        table = m.rich_table()
        assert table is not None
