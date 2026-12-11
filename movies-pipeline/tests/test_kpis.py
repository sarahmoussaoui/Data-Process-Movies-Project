"""Tests for the key indicators, on a small table where each result can be checked by hand."""

import math

import pandas as pd
import pytest

from movies_pipeline import kpis


@pytest.fixture
def films():
    """Six movies. A to D have a box office; A, B, C and E have both Rotten Tomatoes scores."""
    return pd.DataFrame(
        {
            "title": ["A", "B", "C", "D", "E", "F"],
            "year": [2020] * 6,
            "in_tmdb": [True, True, True, True, True, True],
            "in_rotten": [True, True, True, False, True, False],
            "vote_average": [6.0, 7.0, 8.0, 5.0, 4.0, 3.0],
            "vote_count": [100, 200, 300, 400, 10, 0],
            "worldwide_box_office": [100.0, 200.0, 300.0, 1000.0, None, None],
            "critic_score_percentage": [50.0, 60.0, 90.0, None, 80.0, None],
            "audience_score_percentage": [80.0, 65.0, 95.0, None, 40.0, None],
            "critic_reviews_count": [10.0, 20.0, 30.0, None, 40.0, None],
            "audience_rating_count": [50.0, 100.0, 250.0, None, 500.0, None],
        }
    )


def test_median_worldwide_box_office_uses_only_movies_with_a_box_office(films):
    # 100, 200, 300, 1000 -> the median is between 200 and 300; E and F are ignored.
    assert kpis.median_worldwide_box_office(films) == 250.0


def test_votes_box_office_correlation(films):
    # Votes and box office rise together for A, B, C, D.
    assert kpis.votes_box_office_correlation(films) == pytest.approx(1.0)


def test_critics_audience_agreement(films):
    films = films.assign(audience_score_percentage=[40.0, 50.0, 95.0, None, 60.0, None])

    # Critics rank A < B < E < C, and so does the audience.
    assert kpis.critics_audience_agreement(films) == pytest.approx(1.0)


def test_median_gap_is_audience_minus_critics(films):
    # Gaps: A +30, B +5, C +5, E -40 -> median +5.
    assert kpis.median_gap(films) == 5.0


def test_large_gap_share_is_a_percentage(films):
    # Two movies out of four differ by more than 20 points (A and E).
    assert kpis.large_gap_share(films) == 50.0
    assert kpis.large_gap_share(films, threshold=35) == 25.0


def test_kpis_are_empty_not_wrong_when_there_is_no_movie(films):
    empty = films.head(0)

    for kpi in (
        kpis.median_worldwide_box_office,
        kpis.votes_box_office_correlation,
        kpis.critics_audience_agreement,
        kpis.median_gap,
        kpis.large_gap_share,
    ):
        assert math.isnan(kpi(empty)), kpi.__name__


def test_correlations_are_empty_with_fewer_than_three_movies(films):
    two = films.head(2)

    assert math.isnan(kpis.votes_box_office_correlation(two))
    assert math.isnan(kpis.critics_audience_agreement(two))
