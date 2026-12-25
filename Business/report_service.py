"""ReportService: puts the recommendations of one scan into a report object."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from Business.recommendation_service import Recommendation


@dataclass
class Report:
    """The recommendations of one scan. ``generated_at`` comes from the caller."""

    generated_at: str
    recommendations: List[Recommendation]
    total_symbols: int


class ReportService:
    """Builds the report in memory. Stores and prints nothing."""

    def build_report(
        self,
        recommendations: List[Recommendation],
        generated_at: str,
    ) -> Report:
        return Report(
            generated_at=generated_at,
            recommendations=recommendations,
            total_symbols=len(recommendations),
        )