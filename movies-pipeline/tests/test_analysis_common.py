"""Tests for the helpers shared by the indicators."""

import pandas as pd
import pytest

from movies_pipeline.analysis.common import (
    explode_genres,
    load_analysis_table,
    summarize,
    top_with_other,
)


def test_explode_genres_gives_one_row_per_movie_and_genre():
    films = pd.DataFrame({"title": ["A", "B", "C"], "genre": ["Action, Adventure", "Drama", None]})

    exploded = explode_genres(films)

    assert exploded[["title", "genre"]].values.tolist() == [
        ["A", "Action"],
        ["A", "Adventure"],
        ["B", "Drama"],
    ]
    assert films["genre"].tolist()[0] == "Action, Adventure"  # the input is not modified


def test_summarize_counts_and_averages_each_group():
    films = pd.DataFrame(
        {"language": ["en", "en", "en", "fr", None], "share": [10.0, 20.0, 60.0, 50.0, 99.0]}
    )

    result = summarize(films, by="language", value="share")

    assert result.index.tolist() == ["en", "fr"]  # largest group first, missing group ignored
    assert result.loc["en"].tolist() == [3, 30.0, 20.0]
    assert result.loc["fr"].tolist() == [1, 50.0, 50.0]


def test_summarize_ignores_missing_values_and_accepts_an_empty_table():
    films = pd.DataFrame({"language": ["en", "en"], "share": [10.0, None]})

    assert summarize(films, by="language", value="share").loc["en", "n_films"] == 1
    assert summarize(films.head(0), by="language", value="share").empty


def test_top_with_other_groups_the_small_categories():
    counts = pd.Series({"en": 10, "fr": 5, "es": 2, "it": 1})

    assert top_with_other(counts, 2).to_dict() == {"en": 10, "fr": 5, "Other": 3}
    assert top_with_other(counts, 10).to_dict() == counts.to_dict()  # nothing left: no "Other"


def test_load_analysis_table_explains_what_to_do_when_the_file_is_missing(tmp_path):
    with pytest.raises(FileNotFoundError, match="Run the pipeline first"):
        load_analysis_table(tmp_path)


def test_load_analysis_table_reads_the_file_written_by_the_pipeline(tmp_path):
    (tmp_path / "merged").mkdir()
    pd.DataFrame({"title": ["A"], "year": [2020]}).to_csv(
        tmp_path / "merged" / "df_for_analysis.csv", index=False
    )

    assert load_analysis_table(tmp_path)["title"].tolist() == ["A"]
