from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


import unittest

from Orchestration.instrument_extractor import IDXTickerExtractor
from Agents.market_analysis_agent import MarketAnalysisAgent


# ---------------------------------------------------------------------------
# 1. IDXTickerExtractor — implemented (regex + stopword filter + .JK suffix)
# ---------------------------------------------------------------------------

class TestIDXTickerExtractorPlaceholder(unittest.TestCase):
    """The extractor is no longer a placeholder.

    ``Orchestration.instrument_extractor.IDXTickerExtractor.extract`` is
    implemented (regex ``\\b([A-Z]{4})(\\.JK)?\\b`` plus a stopword
    filter). This class previously asserted ``NotImplementedError``, which
    has not been raised since the implementation landed -- the test, not
    the code, was stale.
    """

    def setUp(self):
        self.extractor = IDXTickerExtractor()

    def test_extract_returns_normalized_ticker(self):
        self.assertEqual(self.extractor.extract("BBCA"), "BBCA.JK")

    def test_extract_passes_through_existing_jk_suffix(self):
        self.assertEqual(self.extractor.extract("BBCA.JK"), "BBCA.JK")

    def test_extract_ignores_stopwords(self):
        self.assertEqual(self.extractor.extract("BELI BBCA"), "BBCA.JK")

    def test_extract_raises_value_error_when_no_ticker(self):
        with self.assertRaises(ValueError):
            self.extractor.extract("harga saham hari ini")

    def test_extract_raises_value_error_when_ambiguous(self):
        with self.assertRaises(ValueError):
            self.extractor.extract("BBCA atau TLKM")


# ---------------------------------------------------------------------------
# 2. MarketAnalysisAgent — construction / exact dependency wiring
# ---------------------------------------------------------------------------

class FakePlanner:
    pass


class FakeMemory:
    pass


class FakeExecutor:
    pass


class DummyAgent(MarketAnalysisAgent):
    """Minimal concrete subclass. Only `name` is overridden, per the
    requirement that we do not exercise run/chat/health_check here."""

    @property
    def name(self):
        return "dummy"


class TestMarketAnalysisAgentConstruction(unittest.TestCase):
    def setUp(self):
        self.planner = FakePlanner()
        self.memory = FakeMemory()
        self.executor = FakeExecutor()
        self.provider_manager = object()
        self.tool_context_builder = object()
        self.instrument_extractor = object()
        self.service_pipeline = object()

        self.agent = DummyAgent(
            self.planner,
            self.memory,
            self.executor,
            self.provider_manager,
            self.tool_context_builder,
            self.instrument_extractor,
            self.service_pipeline,
            "default",
        )

    def test_construction_succeeds(self):
        self.assertIsInstance(self.agent, DummyAgent)
        self.assertEqual(self.agent.name, "dummy")

    def test_base_agent_dependencies_stored_on_exact_attributes(self):
        self.assertIs(self.agent._planner, self.planner)
        self.assertIs(self.agent._memory, self.memory)
        self.assertIs(self.agent._executor, self.executor)

    def test_market_analysis_agent_dependencies_stored_on_exact_attributes(self):
        self.assertIs(self.agent._provider_manager, self.provider_manager)
        self.assertIs(self.agent._tool_context_builder, self.tool_context_builder)
        self.assertIs(self.agent._instrument_extractor, self.instrument_extractor)
        self.assertIs(self.agent._service_pipeline, self.service_pipeline)
        self.assertEqual(self.agent._default_provider_name, "default")

    def test_run_is_not_called_during_construction(self):
        # Sanity check: constructing the agent must not touch run/chat, since
        # our fakes implement nothing beyond object identity.
        try:
            DummyAgent(
                self.planner,
                self.memory,
                self.executor,
                self.provider_manager,
                self.tool_context_builder,
                self.instrument_extractor,
                self.service_pipeline,
                "default",
            )
        except Exception as exc:  # pragma: no cover - diagnostic only
            self.fail(f"Construction unexpectedly raised: {exc}")


if __name__ == "__main__":
    unittest.main()