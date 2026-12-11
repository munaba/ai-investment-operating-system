"""CopilotIntentClassifier: keyword routing, and UNSUPPORTED whenever unsure."""

import pytest

from Orchestration.copilot_intent import CopilotIntent
from Orchestration.copilot_intent_classifier import CopilotIntentClassifier


@pytest.mark.parametrize(
    "utterance, expected",
    [
        ("Why did you buy BBCA?", CopilotIntent.EXPLAIN_DECISION),
        ("kenapa BBCA ditolak", CopilotIntent.EXPLAIN_DECISION),
        ("Give me a portfolio summary", CopilotIntent.SUMMARIZE_PORTFOLIO),
        ("ringkasan portofolio dong", CopilotIntent.SUMMARIZE_PORTFOLIO),
        ("What did I tell you about banks?", CopilotIntent.RECALL_PREFERENCE),
        ("preferensi saya apa", CopilotIntent.RECALL_PREFERENCE),
        ("Is the scheduler running?", CopilotIntent.ASK_STATUS),
        ("status sistem", CopilotIntent.ASK_STATUS),
        ("  WHAT'S   the\n\tSTATUS  ", CopilotIntent.ASK_STATUS),
    ],
)
def test_single_category_is_recognised(utterance, expected):
    assert CopilotIntentClassifier().classify(utterance) is expected


@pytest.mark.parametrize(
    "utterance",
    [
        "why is my portfolio summary empty",  # two categories: never guess
        "buy 100 lots of BBCA now",  # no financial-action fallback
        "",
        "   ",
        None,
        123,
    ],
)
def test_ambiguous_unknown_or_malformed_is_unsupported(utterance):
    assert CopilotIntentClassifier().classify(utterance) is CopilotIntent.UNSUPPORTED
