"""ForexAnalysisSkill must not recommend when data is missing or a tool failed."""

from __future__ import annotations

import pytest

from Orchestration.forex_analysis_skill import ForexAnalysisSkill
from Orchestration.skill_result import SkillResult


def _run(price: SkillResult, news: SkillResult) -> SkillResult:
    results = {"market_price": price, "market_news": news}
    skill = ForexAnalysisSkill()
    skill.execute_tool_result = lambda tool_name, context: results[tool_name]
    return skill.execute(None)


def _ok(**output) -> SkillResult:
    return SkillResult(success=True, output=output, error=None, metadata={})


@pytest.mark.parametrize(
    "trend, sentiment",
    [("bullish", "negative"), ("bearish", "positive"), (None, None)],
)
def test_conflicting_or_missing_signals_give_no_recommendation(trend, sentiment):
    result = _run(_ok(trend=trend), _ok(overall_sentiment=sentiment))

    analysis = result.output["analysis"]
    assert result.success is True
    assert analysis["status"] == "INSUFFICIENT_DATA"
    assert analysis["recommendation"] is None


def test_failed_tool_gives_data_error_and_no_recommendation():
    failed = SkillResult(success=False, output=None, error="timeout", metadata={})

    result = _run(_ok(trend="bullish"), failed)

    analysis = result.output["analysis"]
    assert result.success is False
    assert result.error == "market_news: timeout"
    assert analysis["status"] == "DATA_ERROR"
    assert analysis["recommendation"] is None
