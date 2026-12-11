"""Pin the calibration metrics and abstain rule used by Evaluation/run_eval.py."""
import pytest

from Evaluation.abstain_policy import abstain
from Evaluation.calibration import brier_score, ece, reliability_bins

PROBS = [0.2, 0.4, 0.9]
OUTCOMES = [0, 1, 1]


def test_brier_score_is_mean_squared_error():
    assert brier_score([0.9, 0.2], [1, 0]) == pytest.approx(0.025)


def test_ece_weights_each_bin_by_its_size():
    # bin 0: |0.3 - 0.5| * 2, bin 1: |0.9 - 1.0| * 1, divided by 3 samples
    assert ece(PROBS, OUTCOMES, n_bins=2) == pytest.approx(1 / 6)


def test_reliability_bins_report_averages_and_omit_empty_bins():
    bins = reliability_bins(PROBS, OUTCOMES, n_bins=2)

    assert len(bins) == 2
    assert bins[0] == pytest.approx((0.3, 0.5, 2))
    assert bins[1] == pytest.approx((0.9, 1.0, 1))
    assert len(reliability_bins([0.05, 0.95], [0, 1])) == 2


def test_probability_one_falls_in_the_last_bin():
    assert reliability_bins([1.0], [1]) == [(1.0, 1.0, 1)]
    assert ece([1.0], [1]) == 0.0


def test_empty_input_scores_zero():
    assert brier_score([], []) == 0.0
    assert ece([], []) == 0.0
    assert reliability_bins([], []) == []


@pytest.mark.parametrize("metric", [brier_score, ece, reliability_bins])
def test_length_mismatch_is_rejected(metric):
    with pytest.raises(ValueError):
        metric([0.5, 0.5], [1])


@pytest.mark.parametrize(
    "n_samples, confidence, expected",
    [(30, 0.7, False), (29, 0.7, True), (30, 0.69, True), (0, 0.0, True)],
)
def test_abstain_thresholds_are_inclusive(n_samples, confidence, expected):
    assert abstain(n_samples, confidence) is expected
