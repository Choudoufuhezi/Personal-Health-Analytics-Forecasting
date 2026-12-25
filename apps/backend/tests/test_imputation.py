from datetime import date, timedelta

import pytest

from app.imputation import Inputs, build_features


def days(n):
    return [Inputs(date=date(2024, 2, 1) + timedelta(days=i)) for i in range(n)]


def test_gap_limits_zeros_and_observed_counts():
    rows = days(8)
    for row, value in zip(rows[:4], [0, 2, 6, 100], strict=True):
        row.steps = value
        row.expenditure = value
    rows[4].intake = 0
    rows[4].nutrition_logging_status = "complete"
    rows[5].intake = 500
    rows[5].nutrition_logging_status = "partial"
    result = build_features(rows)
    steps = [r.signals["steps"] for r in result]
    assert [s.value for s in steps] == [0, 2, 6, 100, 4, 4, None, None]
    assert steps[5].observations_7d == 4 and steps[5].days_since_observed == 2
    assert steps[5].is_missing and steps[5].is_imputed
    assert result[4].balance_kcal == -4 and result[4].balance_is_imputed
    assert result[5].balance_kcal is None and result[5].signals["intake"].observed == 500
    assert result[5].logging_completion_rate_7d == 1 / 6
    assert build_features(rows, "none")[4].signals["steps"].value is None
    rows[0].steps = None
    assert build_features(rows)[4].signals["steps"].value is None


def test_sleep_weekdays_invalid_sessions_and_causality():
    rows = days(30)
    for row in rows[:28]:
        row.sleep = 6
    for i in (0, 7, 14):
        rows[i].sleep = 9
    rows[21].sleep = None
    result = build_features(rows)
    assert result[28].signals["sleep"].value == 9
    rows[29].sleep = 8
    assert build_features(rows)[:29] == result[:29]
    rows[0].sleep = None
    assert build_features(rows)[28].signals["sleep"].value == 6
    rows[28].has_overlap = True
    assert build_features(rows)[28].signals["sleep"].reason == "overlap"
    assert build_features(rows)[28].signals["sleep"].value is None


def test_weight_is_never_filled_for_forecasting():
    rows = days(10)
    rows[1].weight, rows[4].weight, rows[8].weight = 100, 97, 90
    assert not any(r.retrospective_weight_kg for r in build_features(rows))
    result = build_features(rows, retrospective=True)
    assert [r.retrospective_weight_kg for r in result] == [
        None,
        None,
        99,
        98,
        None,
        None,
        None,
        None,
        None,
        None,
    ]
    assert result[2].signals["weight"].value is None
    assert not result[2].regression_eligible
    with pytest.raises(ValueError):
        build_features(rows[::2])
