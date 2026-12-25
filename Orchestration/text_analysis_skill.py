"""TextAnalysisSkill: turns price, news and fundamental data of one symbol into a recommendation.

Three signals vote by fixed rules: price trend, news sentiment and valuation. No AI is involved.
Company quality does not vote; it only adds a line to the strengths or the risks.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from Orchestration.base_skill import BaseSkill
from Orchestration.skill_result import SkillResult


class TextAnalysisSkill(BaseSkill):
    """Analyses the symbol in ``context.parameters``."""

    @property
    def name(self) -> str:
        return "text_analysis"

    @property
    def description(self) -> str:
        return "Analyze textual information."

    def execute(self, context: Any) -> SkillResult:
        """Run the three Tools and combine their results into one ``analysis``.

        ``analysis["status"]`` is ``DATA_ERROR`` if a Tool reported a failure,
        ``INSUFFICIENT_DATA`` if a signal is missing or unknown, else ``SUCCESS``.
        ``recommendation`` is None unless the status is ``SUCCESS``; the other fields stay filled.
        The market Tools always report success, so a failed download ends as
        ``INSUFFICIENT_DATA``, or as neutral news. An error that a Tool raises is not caught.
        """
        price_result = self.execute_tool_result("market_price", context)
        news_result = self.execute_tool_result("market_news", context)
        fundamental_result = self.execute_tool_result("market_fundamental", context)

        evidence_symbol = None
        context_parameters = getattr(context, "parameters", None)
        if isinstance(context_parameters, Mapping):
            evidence_symbol = context_parameters.get("symbol")

        combined_success = (
            price_result.success
            and news_result.success
            and fundamental_result.success
        )

        combined_error = None
        if not combined_success:
            failures = []
            if not price_result.success:
                failures.append(f"market_price: {price_result.error}")
            if not news_result.success:
                failures.append(f"market_news: {news_result.error}")
            if not fundamental_result.success:
                failures.append(f"market_fundamental: {fundamental_result.error}")
            combined_error = "; ".join(failures)

        price_trend = None
        if isinstance(price_result.output, dict):
            price_trend = price_result.output.get("trend")

        news_sentiment = None
        if isinstance(news_result.output, dict):
            news_sentiment = news_result.output.get("overall_sentiment")

        fundamental_valuation = None
        if isinstance(fundamental_result.output, dict):
            fundamental_valuation = fundamental_result.output.get("valuation")

        fundamental_quality = None
        if isinstance(fundamental_result.output, dict):
            fundamental_quality = fundamental_result.output.get("quality")

        # Each signal votes bullish, bearish or neutral:
        #   2 or 3 bullish and no bearish vote -> BUY  (HIGH with 3, else MEDIUM)
        #   2 or 3 bearish and no bullish vote -> SELL (HIGH with 3, else MEDIUM)
        #   anything else                      -> WAIT (MEDIUM if votes conflict, else LOW)
        # Only a missing or unknown value is "insufficient data". Mixed votes must stay a WAIT:
        # when they counted as missing data, a scan of real IDX symbols found no candidate at all.
        _trend_axis = {"bullish": "bullish", "bearish": "bearish", "neutral": "neutral"}
        _sentiment_axis = {"positive": "bullish", "negative": "bearish", "neutral": "neutral"}
        _valuation_axis = {"undervalued": "bullish", "overvalued": "bearish", "fair": "neutral"}

        trend_signal = _trend_axis.get(price_trend)
        sentiment_signal = _sentiment_axis.get(news_sentiment)
        valuation_signal = _valuation_axis.get(fundamental_valuation)

        if trend_signal is None or sentiment_signal is None or valuation_signal is None:
            recommendation = "UNKNOWN"
            confidence = "LOW"
            reason = "insufficient data"
        else:
            signals = (trend_signal, sentiment_signal, valuation_signal)
            bullish_votes = signals.count("bullish")
            bearish_votes = signals.count("bearish")

            if bullish_votes >= 2 and bearish_votes == 0:
                recommendation = "BUY"
                confidence = "HIGH" if bullish_votes == 3 else "MEDIUM"
                reason = (
                    f"aligned bullish evidence: price={price_trend}, "
                    f"news={news_sentiment}, fundamental={fundamental_valuation}"
                )
            elif bearish_votes >= 2 and bullish_votes == 0:
                recommendation = "SELL"
                confidence = "HIGH" if bearish_votes == 3 else "MEDIUM"
                reason = (
                    f"aligned bearish evidence: price={price_trend}, "
                    f"news={news_sentiment}, fundamental={fundamental_valuation}"
                )
            else:
                recommendation = "WAIT"
                confidence = "MEDIUM" if bullish_votes and bearish_votes else "LOW"
                reason = (
                    f"mixed evidence: price={price_trend}, "
                    f"news={news_sentiment}, fundamental={fundamental_valuation}"
                )

        strengths = []
        if price_trend == "bullish":
            strengths.append("bullish price trend")
        if news_sentiment == "positive":
            strengths.append("positive market sentiment")
        if fundamental_valuation == "undervalued":
            strengths.append("undervalued fundamentals")
        if fundamental_quality == "strong":
            strengths.append("strong company quality")
        if not strengths:
            strengths = ["No major strength detected"]

        risks = []
        if price_trend == "bearish":
            risks.append("bearish price trend")
        if news_sentiment == "negative":
            risks.append("negative market sentiment")
        if fundamental_valuation == "overvalued":
            risks.append("overvalued valuation")
        if fundamental_quality == "weak":
            risks.append("weak company quality")
        if not risks:
            risks = ["No major risk detected"]

        summary_lines = [
            f"Recommendation: {recommendation}",
            f"Confidence: {confidence}",
            "",
            "Strengths:",
        ]
        for strength in strengths:
            summary_lines.append(f"- {strength}")
        summary_lines.append("")
        summary_lines.append("Risks:")
        for risk in risks:
            summary_lines.append(f"- {risk}")
        summary_lines.append("")
        summary_lines.append(f"Reason: {reason}")
        summary = "\n".join(summary_lines)

        # Only the "insufficient data" branch above sets these three values together.
        if not combined_success:
            status = "DATA_ERROR"
        elif (
            recommendation == "UNKNOWN"
            and confidence == "LOW"
            and reason == "insufficient data"
        ):
            status = "INSUFFICIENT_DATA"
        else:
            status = "SUCCESS"

        recommendation_for_output = recommendation if status == "SUCCESS" else None

        return SkillResult(
            success=combined_success,
            output={
                "symbol": evidence_symbol,
                "price": price_result.output,
                "news": news_result.output,
                "fundamental": fundamental_result.output,
                "analysis": {
                    "recommendation": recommendation_for_output,
                    "confidence": confidence,
                    "reason": reason,
                    "strengths": strengths,
                    "risks": risks,
                    "summary": summary,
                    "status": status,
                },
            },
            error=combined_error,
            metadata={},
        )