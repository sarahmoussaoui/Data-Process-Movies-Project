<!-- @format -->

# Movies pipeline

![tests](https://github.com/sarahmoussaoui/Data-Process-Movies-Project/actions/workflows/tests.yml/badge.svg)
![refresh data](https://github.com/sarahmoussaoui/Data-Process-Movies-Project/actions/workflows/refresh.yml/badge.svg)

A data pipeline that cleans, validates and merges movie data from three sources (TMDB, The Numbers and Rotten Tomatoes) into one table with one row per movie, used to study box-office results and critic and audience ratings for films released from 2019 to 2026.

```text
ingest -> validate -> clean -> merge -> validate -> save
```

One command builds everything, and it can be re-run safely: running it twice gives exactly the same files as running it once.

**Application online:** <https://movies-2019-2026.streamlit.app>

## Data sources

| Source                                             | What it provides                                                 | How it was collected                                            |
| -------------------------------------------------- | ---------------------------------------------------------------- | --------------------------------------------------------------- |
| [TMDB](https://www.themoviedb.org/)                | Title, release date, popularity, user rating and number of votes | Official API, up to 10,000 most popular films per release year  |
| [The Numbers](https://www.the-numbers.com/)        | Domestic, international and worldwide box office                 | Web page of the 100 highest-grossing films of each release year |
| [Rotten Tomatoes](https://www.rottentomatoes.com/) | Critic score, audience score, genre, director, runtime           | Film pages, looked up from the TMDB titles                      |

A dated copy of the collected data is stored in `data/frozen/`. The pipeline can read this copy, so the project runs without internet access and without an API key.

This product uses the TMDB API but is not endorsed or certified by TMDB.

## Install

Requires Python 3.11.1 or later and Git. Python 3.11.0 itself has a bug that stops the monitoring library (Evidently) from loading.

```text
git clone https://github.com/sarahmoussaoui/Data-Process-Movies-Project
cd Data-Process-Movies-Project/movies-pipeline
```

The project is in the folder `movies-pipeline`: every command of this README is run from there.

Windows:

```text
python -m venv venv
venv\Scripts\activate
python -m pip install --upgrade pip
pip install -e . --group dev
```

macOS / Linux:

```text
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -e . --group dev
```

`pip install -e . --group dev` installs the project, the packages it needs and the development tools (pytest, ruff, Jupyter), all listed in `pyproject.toml`.

## Run the pipeline

From the frozen copy (no internet, no API key):

```text
python -m movies_pipeline.pipeline --source frozen
```

From the live sources (needs a TMDB API key, see Settings):

```text
python -m movies_pipeline.pipeline --source api
```

A quick live run, to check that everything works (about two minutes):

```text
python -m movies_pipeline.pipeline --source api --tmdb-pages 2 --rt-requests 10
```

From what the live runs collected so far, without contacting any site:

```text
python -m movies_pipeline.pipeline --source raw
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

If the data is invalid, the pipeline lists the problems, writes no output table and exits with code 1.

### What a live run does

`--source api` adds new data to what was collected before (`data/raw/`, or the frozen copy the first time):

- **TMDB**: reads the movie lists again; a movie already known is replaced by its latest version (votes, popularity).
- **The Numbers**: reads the yearly lists again and replaces the stored ones, so the table always holds the 100 highest-grossing movies of each year, as on the site; the page of a movie is visited only the first time the movie appears.
- **Rotten Tomatoes**: looks up the most voted TMDB movies that are still missing, at most 300 requests per run (200 in the scheduled run), 2 seconds apart. Every look-up is remembered, found or not, so the same page is not requested again for 30 days. When the page found is not a film of the expected year, the address with the year (`/m/joker_2019`) is tried as well.

Every request has a timeout and is checked; a temporary failure is retried three times. The limits, the answers that are retried and the list of sources contacted (`live_sources`) are in `config.toml`.

TMDB is an API with a key: if it fails, the run fails. The two other sources are websites that can refuse automated visits: if one does, a warning is logged, its previous data is kept and the run goes on.

Both commands can be re-run safely: the same input always gives the same files, and a live run never duplicates a movie.

### Files produced

| File                                         | Content                                                                                              |
| -------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| `data/processed/tmdb_cleaned.csv`            | Cleaned TMDB data                                                                                    |
| `data/processed/the_numbers_cleaned.csv`     | Cleaned The Numbers data                                                                             |
| `data/processed/rotten_tomatoes_cleaned.csv` | Cleaned Rotten Tomatoes data                                                                         |
| `data/merged/master_dataset.csv`             | One row per movie, with the columns of every source and the matching details                         |
| `data/merged/df_for_analysis.csv`            | The same rows with only the columns used for analysis                                                |
| `data/raw/`                                  | Raw data collected by live runs, and the list of Rotten Tomatoes look-ups (only with `--source api`) |

The cleaned sources and the master table are rebuilt by the pipeline, so they are not stored in Git. Two things are stored, because the scheduled run needs them (see Automation): `data/raw/`, which is the memory of what was collected so far, and `data/merged/df_for_analysis.csv`, which the notebooks and the application read.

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

## Indicators and notebooks

**Key indicators (KPIs).** The five figures quoted in the report and shown at the top of the application are defined in `src/movies_pipeline/kpis.py`, each as a function with a test. Each docstring gives the unit, the population and what is excluded.

| KPI                                            | Function                       | Unit                                   |
| ---------------------------------------------- | ------------------------------ | -------------------------------------- |
| Median worldwide box office                    | `median_worldwide_box_office`  | US dollars                             |
| Link between TMDB votes and box office         | `votes_box_office_correlation` | Spearman correlation, -1 to 1          |
| Agreement between critics and audience         | `critics_audience_agreement`   | Spearman correlation, -1 to 1          |
| Median gap between audience and critics        | `median_gap`                   | Points (audience score - critic score) |
| Films where they differ by more than 20 points | `large_gap_share`              | %                                      |

**Detailed indicators.** The tables behind these figures (by genre, by year, by language) are functions of the package `analysis`. Each takes the analysis table and returns a table or a number; its docstring gives the population and the formula. The notebooks only call these functions, draw the figures and comment them.

| Module (`src/movies_pipeline/analysis/`) | Notebook (`notebooks/`)      | Questions                                                                                                                                     |
| ---------------------------------------- | ---------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `box_office.py`                          | `box_office.ipynb`           | What goes with a high box office; domestic and international shares; The Numbers films compared with the rest of TMDB                         |
| `ratings.py`                             | `critics_vs_audience.ipynb`  | Do critics and audience agree; which films divide them; Rotten Tomatoes compared with TMDB; effect of the number of reviews; verified ratings |
| `characteristics.py`                     | `film_characteristics.ipynb` | Ratings, durations and box office by genre; genres over time; directors; release months                                                       |

To run a notebook, build the data first, then execute it:

```text
python -m movies_pipeline.pipeline --source frozen
jupyter nbconvert --to notebook --execute --inplace notebooks/box_office.ipynb
```

In an editor, choose the kernel of the project's environment. To make it available everywhere, run once:

```text
python -m ipykernel install --user --name movies-pipeline --display-name "Python (movies-pipeline)"
```

## Tests and code quality

```text
pytest
ruff check
ruff format
```

The tests cover the cleaning rules, title normalization and matching, the validation schemas, the three collectors (against fake sources, so no internet is needed), the whole pipeline (offline, re-run, invalid input) and every indicator (on small tables where the result can be checked by hand). One group of tests rebuilds the master table from the frozen copy and compares it with the reference numbers of that copy.

## Application

A dashboard in the browser, built with Streamlit. It reads the analysis table written by the pipeline and calls the tested indicator functions: it never collects data while a user waits.

From the folder `movies-pipeline`:

```text
streamlit run app/streamlit_app.py
```

The browser opens `http://localhost:8501`. Stop the application with Ctrl+C in the terminal.

| Tab                 | Content                                                                                                               |
| ------------------- | --------------------------------------------------------------------------------------------------------------------- |
| Indicators          | Number of films in each source, four headline indicators with their definitions, films per year, most frequent genres |
| Box office          | What goes with a high box office, domestic share over time, median box office by genre, highest-grossing films        |
| Critics vs audience | Agreement between the two scores, gap by genre, films that divide them                                                |
| Monitoring          | Age of the last collection, what each source answered, drift since the frozen copy, missing values                    |

The filters on the left (release years, genres, source) apply to the first three tabs. A banner at the top gives the date of the last collection and turns red when it is older than 72 hours.

The application works from a clean copy of the repository: the analysis table is stored in Git and refreshed every day by the scheduled workflow. After a refresh, run `git pull` and start the application again.

The colours (dark theme) are set in `movies-pipeline/app/.streamlit/config.toml`, not in the Python code. The file sits next to the application so that the theme applies wherever the application is started from.

**Online version.** <https://movies-2019-2026.streamlit.app>

The application is hosted on Streamlit Community Cloud, from the branch `main` of this repository, with `movies-pipeline/app/streamlit_app.py` as its main file.

- It needs no secret: it only reads the tables stored in Git and never contacts the sources.
- It installs the packages listed in `movies-pipeline/app/requirements.txt`, a subset of `pyproject.toml` (no test tools, no Evidently). A package added to `pyproject.toml` and used by the application must be added there too; a test checks that the two files give the same version limits.
- It restarts by itself after every push to `main`, so the daily refresh also updates the online version.
- After a period without visitors the host puts it to sleep: the first visitor presses a button and waits about a minute.

## Monitoring

A broken scraper raises no error in the application: the page still loads, with figures that silently stop moving. The monitoring makes that visible. From the folder `movies-pipeline`:

```text
python -m movies_pipeline.monitoring
python -m movies_pipeline.monitoring --check
```

Both write `reports/monitoring.json` (a short summary, committed) and `reports/monitoring.html` (the full Evidently page, not committed). With `--check`, the command ends with an error when a blocking check fails.

| Check                     | What is measured                                                                                                                                                       | Threshold                                 | Stops the daily run |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------- | ------------------- |
| Freshness                 | Age of the last live collection recorded in `data/raw/collection_log.csv`                                                                                              | 72 hours                                  | Yes                 |
| Each source still answers | Age of the last collection in which the source answered. A source that is refused keeps its old data while the pipeline goes on                                        | 72 hours per source                       | Yes                 |
| Completeness              | Rows downloaded from each source by the last collection                                                                                                                | TMDB or The Numbers answering with 0 rows | Yes                 |
| Missing values            | Share of missing values per column, among the films of its source                                                                                                      | None, reported                            | No                  |
| Drift                     | Distance (Wasserstein, in standard deviations) between today's analysis table and the one rebuilt from the frozen copy, on the seven columns behind the key indicators | 0.1 per column                            | No                  |
| Key indicators            | The five KPIs on the frozen copy and today                                                                                                                             | None, reported                            | No                  |

- The 72-hour limit is `max_age_hours` in `config.toml`. It leaves room for two missed daily runs before the alert.
- Rotten Tomatoes may return no page without being broken, once every film has been looked up. It is covered by the "still answers" check instead.
- Drift does not stop the run: the table grows every day, so its distributions are expected to move. A drifted column is a reason to read the figures again, not a broken pipeline.

**What a red `refresh data` run means, and who is told.** The step "Monitor the data" failed: read its `CHECK FAILED` line in the run's log. The data collected that morning and the monitoring summary are still committed, and the full page can be downloaded from the run's **Artifacts** for 14 days. GitHub emails a failed scheduled run to one person only: the last one who edited the schedule in `refresh.yml`. So that the whole group is told, the workflow also opens an issue named `refresh data failed on <date>`, which reaches everyone who follows the repository. The same checks are shown in the **Monitoring** tab of the application, and the `refresh data` badge at the top of this page turns red.

## Automation

Two workflows run on GitHub Actions. Their files are in `.github/workflows/`, at the root of the repository, and their results are in the **Actions** tab.

| Workflow       | When                                                                | What it does                                                                                                    |
| -------------- | ------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| `tests`        | Every push and every pull request                                   | Installs the project exactly as locked in `uv.lock`, then runs `ruff check`, `ruff format --check` and `pytest` |
| `refresh data` | Every day at 05:17 UTC, or by hand with the **Run workflow** button | Runs the pipeline with `--source api`, runs the monitoring checks, then commits the refreshed data              |

The badges at the top of this page show the result of the latest run of each.

**The daily refresh** collects, in 10 to 15 minutes:

- TMDB: the 500 most popular movies of each release year (200 requests);
- The Numbers: the 8 yearly lists, and the page of each movie never seen before;
- Rotten Tomatoes: the most voted movies still missing, at most 200 requests, 2 seconds apart.

Each run adds one line to `data/raw/collection_log.csv`: when it ran, what each source answered and how many rows it gave. If the data passes validation, the monitoring checks run, then the workflow commits `data/raw/`, `data/merged/df_for_analysis.csv` and `reports/monitoring.json` as `Refresh data <date>`, signed `github-actions[bot]`. If validation fails or TMDB cannot be reached, nothing is committed. If a monitoring check fails, the data is committed anyway. In both cases the run is marked as failed and an issue is opened (see Monitoring).

The TMDB key is a repository secret named `TMDB_API_KEY` (Settings > Secrets and variables > Actions). It is never written in a file.

**Working with the repository:**

- The refresh commits to `main` every morning: pull before starting to work.
- Changes go through a branch and a pull request, merged once the `tests` check is green. Each pull request closes an issue, and issues are grouped in milestones.
- After a change to `pyproject.toml`, regenerate the lock file with `pip install uv` then `uv lock`, and commit `uv.lock`.

## Settings

`config.toml` holds the settings that are not secret: data folder, range of release years, matching threshold, sources contacted by a live run, retry rules for requests, addresses and limits of each source.

- The data folder can be changed with the `DATA_DIR` environment variable.
- The TMDB API key is not needed to run the pipeline on the frozen copy. For a live run, create a file named `.env` at the project root containing the line `TMDB_API_KEY=your_key`. This file is never committed. A free key is available from the [TMDB API settings](https://www.themoviedb.org/settings/api).

## Project structure

```text
README.md
.github/workflows/            what GitHub runs: tests.yml, refresh.yml
movies-pipeline/
  pyproject.toml              what the project needs
  uv.lock                     exact versions, used by GitHub
  config.toml                 settings
  src/movies_pipeline/
    config.py                 reads config.toml
    ingest.py                 reads the frozen copy, or collects and merges new data
    sources/                  one collector per source, and the shared request function
    validate.py               schemas for the raw sources and the master table
    cleaning/                 one module per source
    matching/                 title normalization and master table
    pipeline.py               runs every stage, in order
    kpis.py                   the key indicators (KPIs), one tested function each
    analysis/                 detailed indicators behind the notebooks and the application
    monitoring.py             collection log, freshness, completeness, drift, blocking checks
  app/streamlit_app.py        the application
  app/.streamlit/config.toml  appearance of the application (dark theme)
  app/requirements.txt        packages installed by the online version
  reports/                    monitoring summary (in Git) and full Evidently page (generated)
  tests/                      automatic checks of the code
  notebooks/                  figures and commentary, built on the indicators
  data/frozen/                dated copy of the collected data (in Git)
  data/raw/                   data collected by live runs (in Git, refreshed daily)
  data/processed/             cleaned sources (generated)
  data/merged/                merged tables (generated; the analysis table is in Git)
  docs/                       data inventory
```
