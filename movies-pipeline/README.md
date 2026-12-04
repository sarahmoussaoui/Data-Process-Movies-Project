<!-- @format -->

# Movies pipeline

A data pipeline that cleans, validates and merges movie data from three sources (TMDB, The Numbers and Rotten Tomatoes) into one table with one row per movie, used to study box-office results and critic and audience ratings for films released from 2019 to 2026.

```text
ingest -> validate -> clean -> merge -> validate -> save
```

One command builds everything, and it can be re-run safely: running it twice gives exactly the same files as running it once.

## Data sources

| Source                                             | What it provides                                                 | How it was collected                                            |
| -------------------------------------------------- | ---------------------------------------------------------------- | --------------------------------------------------------------- |
| [TMDB](https://www.themoviedb.org/)                | Title, release date, popularity, user rating and number of votes | Official API, up to 10,000 most popular films per release year  |
| [The Numbers](https://www.the-numbers.com/)        | Domestic, international and worldwide box office                 | Web page of the 100 highest-grossing films of each release year |
| [Rotten Tomatoes](https://www.rottentomatoes.com/) | Critic score, audience score, genre, director, runtime           | Film pages, looked up from the TMDB titles                      |

A dated copy of the collected data is stored in `data/frozen/`. The pipeline reads this copy, so the project runs without internet access and without an API key.

## Install

Requires Python 3.11 or later and Git.

```text
git clone https://github.com/sarahmoussaoui/Data-Process-Movies-Project
cd movies-pipeline
```

Windows:

```text
python -m venv venv
venv\Scripts\activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

macOS / Linux:

```text
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -e . --group dev
```

`pip install -e ".[dev]` installs the project, the packages it needs and the development tools (pytest, ruff, Jupyter), all listed in `pyproject.toml`.

## Run the pipeline

```text
python -m movies_pipeline.pipeline --source frozen
```

Expected output (times and paths differ):

```text
INFO ingest: 80000 TMDB rows, 800 The Numbers rows, 79130 Rotten Tomatoes rows (source=frozen)
INFO validate: the three raw sources are valid
INFO clean: 76714 TMDB rows, 800 The Numbers rows, 3311 Rotten Tomatoes rows
INFO merge: 78546 movies, 1905 found in two sources, 187 found in all three
INFO validate: the master table is valid
INFO save: 78546 rows written to .../data/merged/master_dataset.csv
```

| Stage    | What it does                                         | Code          |
| -------- | ---------------------------------------------------- | ------------- |
| ingest   | Reads the three raw files                            | `ingest.py`   |
| validate | Checks each raw source against a schema              | `validate.py` |
| clean    | Converts types, removes duplicates and unusable rows | `cleaning/`   |
| merge    | Matches the movies of the three sources              | `matching/`   |
| validate | Checks the master table against a schema             | `validate.py` |
| save     | Writes the cleaned sources and the merged tables     | `pipeline.py` |

If the data is invalid, the pipeline lists the problems, writes nothing and exits with code 1.

### Files produced

| File                                         | Content                                                                      |
| -------------------------------------------- | ---------------------------------------------------------------------------- |
| `data/processed/tmdb_cleaned.csv`            | Cleaned TMDB data                                                            |
| `data/processed/the_numbers_cleaned.csv`     | Cleaned The Numbers data                                                     |
| `data/processed/rotten_tomatoes_cleaned.csv` | Cleaned Rotten Tomatoes data                                                 |
| `data/merged/master_dataset.csv`             | One row per movie, with the columns of every source and the matching details |
| `data/merged/df_for_analysis.csv`            | The same rows with only the columns used for analysis                        |

These files are rebuilt by the pipeline, so they are not stored in Git.

## How movies are matched

Two rows from different sources are the same movie when:

1. their normalized titles are identical (lowercase, no accents, no punctuation, digits kept);
2. they have the same year.

Matching is one-to-one: a row is matched at most once. The sources are joined in sequence, (TMDB + The Numbers) then Rotten Tomatoes, and unmatched movies are kept, so every movie of every source appears in exactly one row.

The required similarity between titles is set by `similarity_threshold` in `config.toml` (100 = identical normalized titles).

Known limits:

- A title with no Latin letter or digit cannot be compared and is never matched.
- The same film listed under two different titles, or under two different years, is not matched.

## Columns of `df_for_analysis.csv`

A value is empty when the movie is not in the source that provides it.

| Column                               | Source          | Meaning                                                                                                      |
| ------------------------------------ | --------------- | ------------------------------------------------------------------------------------------------------------ |
| `title`                              | all             | Title, taken from TMDB, otherwise The Numbers, otherwise Rotten Tomatoes                                     |
| `year`                               | all             | Release year, taken in the same order                                                                        |
| `in_tmdb`, `in_numbers`, `in_rotten` | all             | Whether the movie was found in each source                                                                   |
| `n_sources`                          | all             | Number of sources the movie was found in (1 to 3)                                                            |
| `release_date`                       | TMDB            | Release date                                                                                                 |
| `popularity`                         | TMDB            | TMDB popularity score                                                                                        |
| `vote_average`                       | TMDB            | Average user rating, from 0 to 10                                                                            |
| `vote_count`                         | TMDB            | Number of user votes                                                                                         |
| `rank`                               | The Numbers     | Rank among the films of its release year, by worldwide box office (1 to 100)                                 |
| `domestic_box_office`                | The Numbers     | Box office in the domestic market, in US dollars                                                             |
| `international_box_office`           | The Numbers     | Box office outside the domestic market, in US dollars                                                        |
| `worldwide_box_office`               | The Numbers     | Total box office, in US dollars                                                                              |
| `domestic_share`                     | The Numbers     | Share of the worldwide box office made in the domestic market, in %                                          |
| `genre`                              | Rotten Tomatoes | Genres, separated by commas                                                                                  |
| `director`                           | Rotten Tomatoes | Director(s)                                                                                                  |
| `original_language`                  | Rotten Tomatoes | Original language                                                                                            |
| `summary`                            | Rotten Tomatoes | Synopsis                                                                                                     |
| `critic_reviews_count`               | Rotten Tomatoes | Number of critic reviews                                                                                     |
| `critic_score_percentage`            | Rotten Tomatoes | Critic score, from 0 to 100                                                                                  |
| `audience_score_percentage`          | Rotten Tomatoes | Audience score, from 0 to 100                                                                                |
| `is_audience_rating_verified`        | Rotten Tomatoes | Whether the site labels the audience ratings as "Verified"                                                   |
| `audience_rating_count`              | Rotten Tomatoes | Number of audience ratings, as the bracket shown by the site ("1,000+" gives 1000, "Fewer than 50" gives 50) |
| `release_date_theaters_month`        | Rotten Tomatoes | Month of the theatrical release (1 to 12)                                                                    |
| `runtime_hour`, `runtime_minutes`    | Rotten Tomatoes | Runtime; total minutes = `runtime_hour` x 60 + `runtime_minutes`                                             |

`master_dataset.csv` has the same rows. Its source columns are prefixed (`tmdb_`, `numbers_`, `rotten_`) and it adds `master_id`, `title_normalized`, the title of the movie in each source, the TMDB id and the two matching scores (`score_tmdb_numbers`, `score_master_rotten`).

## Tests and code quality

```text
pytest
ruff check
ruff format
```

The tests cover the cleaning rules, title normalization and matching, the validation schemas, and the whole pipeline (offline, re-run, invalid input). One group of tests rebuilds the master table from the frozen copy and compares it with the reference numbers of that copy.

## Settings

`config.toml` holds the settings that are not secret: data folder, range of release years, matching threshold, addresses of the sources.

- The data folder can be changed with the `DATA_DIR` environment variable.
- The TMDB API key is not needed to run the pipeline on the frozen copy. It is only used to collect new data and is read from a `.env` file that is never committed.

## Project structure

```text
movies-pipeline/
  pyproject.toml              what the project needs
  config.toml                 settings
  README.md
  src/movies_pipeline/
    config.py                 reads config.toml
    ingest.py                 reads the raw data
    validate.py               schemas for the raw sources and the master table
    cleaning/                 one module per source
    matching/                 title normalization and master table
    pipeline.py               runs every stage, in order
  tests/                      automatic checks of the code
  data/frozen/                dated copy of the collected data (in Git)
  data/processed/             cleaned sources (generated)
  data/merged/                merged tables (generated)
  docs/                       data inventory
```
