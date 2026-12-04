"""Match the three cleaned sources and build the master table.

Matching rule (unchanged from the original project):
  1. titles are normalized (see normalize.py);
  2. two movies can only match if they have the same year;
  3. the Levenshtein similarity of the normalized titles must reach the threshold
     (100 = identical normalized titles);
  4. matching is one-to-one: a row is used at most once, best scores first.

The sources are joined in sequence, (TMDB outer Numbers) outer Rotten Tomatoes,
so every movie of every source ends up in exactly one master row.
"""

import numpy as np
import pandas as pd
from rapidfuzz import process
from rapidfuzz.distance import Levenshtein

from movies_pipeline.matching.normalize import normalize_title

DEFAULT_THRESHOLD = 100

# Name of the year column in each cleaned source.
YEAR_COLUMNS = {
    "tmdb": "release_year",
    "numbers": "year",
    "rotten": "release_date_theaters_year",
}

# Columns not carried into the master table.
DROP_COLUMNS = {
    "tmdb": ["genre_ids", "original_language"],
    "numbers": ["url"],
    "rotten": ["release_date_theaters_day"],
}

MASTER_FIRST_COLUMNS = [
    "title",
    "year",
    "title_normalized",
    "in_tmdb",
    "in_numbers",
    "in_rotten",
    "n_sources",
    "score_tmdb_numbers",
    "score_master_rotten",
]

# Columns of the master table that the analysis does not need.
ANALYSIS_DROP_COLUMNS = [
    "master_id",
    "title_normalized",
    "score_tmdb_numbers",
    "score_master_rotten",
    "tmdb_tmdb_id",
    "tmdb_title",
    "tmdb_original_title",
    "numbers_title",
    "rotten_title",
]


def prepare_source(df: pd.DataFrame, name: str) -> pd.DataFrame:
    """Add the matching keys to one cleaned source and prefix its columns with its name."""
    out = df.rename(columns={YEAR_COLUMNS[name]: "year"})
    out["year"] = pd.to_numeric(out["year"], errors="coerce")
    out["title_normalized"] = out["title"].map(normalize_title)
    out = out.drop(columns=DROP_COLUMNS[name], errors="ignore")
    return out.add_prefix(f"{name}_").reset_index(drop=True)


def match_one_to_one(
    left_title: pd.Series,
    left_year: pd.Series,
    right_title: pd.Series,
    right_year: pd.Series,
    threshold: float = DEFAULT_THRESHOLD,
) -> pd.DataFrame:
    """Return the matched pairs as a table (left_idx, right_idx, score).

    Rows with an empty normalized title or a missing year are never matched.
    """
    cutoff = threshold / 100

    left_valid = left_title.ne("") & left_year.notna()
    right_valid = right_title.ne("") & right_year.notna()
    left_groups = left_title[left_valid].groupby(left_year[left_valid]).groups
    right_groups = right_title[right_valid].groupby(right_year[right_valid]).groups

    rows = []
    for year, left_index in left_groups.items():
        right_index = right_groups.get(year)
        if right_index is None:
            continue

        left_index = np.asarray(left_index)
        right_index = np.asarray(right_index)

        similarities = process.cdist(
            left_title.loc[left_index].tolist(),
            right_title.loc[right_index].tolist(),
            scorer=Levenshtein.normalized_similarity,
            score_cutoff=cutoff,
            dtype=np.float32,
            workers=-1,
        )

        candidates = np.argwhere(similarities >= cutoff)
        if len(candidates) == 0:
            continue

        scores = similarities[candidates[:, 0], candidates[:, 1]]
        best_first = np.argsort(-scores, kind="stable")

        used_left, used_right = set(), set()
        for k in best_first:
            i, j = candidates[k]
            if i in used_left or j in used_right:
                continue
            used_left.add(i)
            used_right.add(j)
            rows.append((left_index[i], right_index[j], float(scores[k]) * 100))

    return pd.DataFrame(rows, columns=["left_idx", "right_idx", "score"])


def fuzzy_outer_join(
    left: pd.DataFrame,
    right: pd.DataFrame,
    left_keys: tuple[str, str],
    right_keys: tuple[str, str],
    score_column: str,
    threshold: float = DEFAULT_THRESHOLD,
) -> pd.DataFrame:
    """Outer join on (title, year) keys: matched rows side by side, then unmatched rows.

    left_keys and right_keys are (normalized title column, year column).
    Both tables must have a unique index.
    """
    pairs = match_one_to_one(
        left[left_keys[0]],
        left[left_keys[1]],
        right[right_keys[0]],
        right[right_keys[1]],
        threshold,
    )

    matched = pd.concat(
        [
            left.loc[pairs["left_idx"]].reset_index(drop=True),
            right.loc[pairs["right_idx"]].reset_index(drop=True),
        ],
        axis=1,
    )
    matched[score_column] = pairs["score"].round(2).to_numpy()

    left_only = left.drop(index=pairs["left_idx"])
    right_only = right.drop(index=pairs["right_idx"])

    return pd.concat([matched, left_only, right_only], ignore_index=True)


def build_master(
    tmdb: pd.DataFrame,
    numbers: pd.DataFrame,
    rotten: pd.DataFrame,
    threshold: float = DEFAULT_THRESHOLD,
) -> pd.DataFrame:
    """Build the master table: one row per movie, with the columns of every source."""
    tmdb = prepare_source(tmdb, "tmdb")
    numbers = prepare_source(numbers, "numbers")
    rotten = prepare_source(rotten, "rotten")

    # Step 1: TMDB outer The Numbers
    master = fuzzy_outer_join(
        tmdb,
        numbers,
        ("tmdb_title_normalized", "tmdb_year"),
        ("numbers_title_normalized", "numbers_year"),
        score_column="score_tmdb_numbers",
        threshold=threshold,
    )

    # Key for step 2: the TMDB value when there is one, otherwise The Numbers value.
    master["_key_title"] = master["tmdb_title_normalized"].combine_first(
        master["numbers_title_normalized"]
    )
    master["_key_year"] = master["tmdb_year"].combine_first(master["numbers_year"])

    # Step 2: (TMDB + The Numbers) outer Rotten Tomatoes
    master = fuzzy_outer_join(
        master,
        rotten,
        ("_key_title", "_key_year"),
        ("rotten_title_normalized", "rotten_year"),
        score_column="score_master_rotten",
        threshold=threshold,
    )

    # Unified identifiers
    master["title"] = (
        master["tmdb_title"]
        .combine_first(master["numbers_title"])
        .combine_first(master["rotten_title"])
    )
    master["year"] = (
        master["tmdb_year"]
        .combine_first(master["numbers_year"])
        .combine_first(master["rotten_year"])
    )
    master["title_normalized"] = master["_key_title"].combine_first(
        master["rotten_title_normalized"]
    )

    # Traceability: which sources each movie comes from
    master["in_tmdb"] = master["tmdb_title"].notna()
    master["in_numbers"] = master["numbers_title"].notna()
    master["in_rotten"] = master["rotten_title"].notna()
    master["n_sources"] = master[["in_tmdb", "in_numbers", "in_rotten"]].sum(axis=1)

    master = master.drop(
        columns=[
            "_key_title",
            "_key_year",
            "tmdb_title_normalized",
            "numbers_title_normalized",
            "rotten_title_normalized",
            "tmdb_year",
            "numbers_year",
            "rotten_year",
        ]
    )

    other_columns = [column for column in master.columns if column not in MASTER_FIRST_COLUMNS]
    master = master[MASTER_FIRST_COLUMNS + other_columns]

    master = master.sort_values(["year", "title"]).reset_index(drop=True)
    master.insert(0, "master_id", master.index)
    return master


def build_analysis_table(master: pd.DataFrame) -> pd.DataFrame:
    """Return the table used by the analysis: fewer columns, no source prefix."""
    table = master.drop(columns=ANALYSIS_DROP_COLUMNS)
    table.columns = table.columns.str.replace(r"^(tmdb_|numbers_|rotten_)", "", regex=True)
    return table
