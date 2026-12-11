"""The application of the project: indicators, box office, critics vs audience, monitoring.

Run locally, from the folder movies-pipeline:   streamlit run app/streamlit_app.py

The application only reads files written by the pipeline and only calls functions of
src/movies_pipeline: it never collects data while a user waits, and it computes nothing
that is not tested.
"""

import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
# A copy of the repository may have the packages installed but not this project itself.
# Adding src/ to the search path makes the imports below work in both cases.
sys.path.insert(0, str(ROOT / "src"))

from movies_pipeline import kpis, monitoring
from movies_pipeline.analysis import box_office, characteristics, overview, ratings
from movies_pipeline.analysis.common import ANALYSIS_FILE
from movies_pipeline.config import load_config

CONFIG = load_config()
TABLE = CONFIG.data_dir / "merged" / ANALYSIS_FILE
BLUE, ORANGE = "#338ced", "#e76624"  # first two colours of the theme
MIN_MOVIES_PER_GENRE = 20  # genres with fewer movies are left out of the charts by genre

st.set_page_config(page_title="Movies 2019-2026", page_icon=":material/movie:", layout="wide")


@st.cache_data(ttl=3600)  # read the file again at most once an hour
def load_table() -> pd.DataFrame:
    return pd.read_csv(TABLE, low_memory=False)


@st.cache_data(ttl=3600)
def load_log() -> pd.DataFrame:
    return monitoring.read_log(CONFIG.data_dir)


def number(value: float, pattern: str = "{:,.0f}") -> str:
    """Format a number for a tile; a dash when there is nothing to show."""
    return "–" if pd.isna(value) else pattern.format(value)


if not TABLE.exists():
    st.title("Movies 2019–2026")
    st.error(
        "The analysis table does not exist yet. Build it with "
        "`python -m movies_pipeline.pipeline --source raw`.",
        icon=":material/error:",
    )
    st.stop()

movies_all = load_table()
log = load_log()

st.title("Movies 2019–2026: box office, critics and audience")
st.caption(
    "Sources: TMDB (popularity and votes), The Numbers (box office of the 100 highest-grossing "
    "films of each year) and Rotten Tomatoes (critic and audience scores). Course project. "
    "This product uses the TMDB API but is not endorsed or certified by TMDB."
)

# ------------------------------------------------------------------------- Freshness banner
fresh = monitoring.freshness(log, now=datetime.now(UTC))
limit = monitoring.max_age_hours()
if fresh["last_run"] is None:
    st.warning(
        "No live collection has been recorded yet: the data shown is the last committed table.",
        icon=":material/warning:",
    )
else:
    last_run = fresh["last_run"][:16].replace("T", " ")
    message = f"Data collected on {last_run} UTC, {fresh['age_hours']:.0f} hours ago."
    if fresh["ok"]:
        st.success(message, icon=":material/check_circle:")
    else:
        st.error(
            f"{message} Older than {limit:.0f} hours: the daily refresh may be broken.",
            icon=":material/error:",
        )

# --------------------------------------------------------------------------------- Filters
with st.sidebar:
    st.header("Filters")
    st.caption("They apply to the first three tabs.")
    first_year, last_year = st.slider(
        "Release years",
        min_value=CONFIG.start_year,
        max_value=CONFIG.end_year,
        value=(CONFIG.start_year, CONFIG.end_year),
    )
    genres = st.multiselect(
        "Genres",
        options=overview.list_genres(movies_all),
        help="Genres come from Rotten Tomatoes. A film is kept when it has at least one of "
        "the genres chosen. Leave empty to keep every film.",
    )
    found_in = st.selectbox(
        "Films found in",
        options=["Any source", *overview.SOURCE_FLAGS, overview.ALL_SOURCES],
    )

movies = overview.filter_movies(
    movies_all,
    start_year=first_year,
    end_year=last_year,
    genres=genres,
    found_in=None if found_in == "Any source" else found_in,
)

tab_indicators, tab_box_office, tab_ratings, tab_monitoring = st.tabs(
    ["Indicators", "Box office", "Critics vs audience", "Monitoring"]
)

# ------------------------------------------------------------------------------ Indicators
with tab_indicators:
    counts = overview.source_counts(movies)
    sample = ratings.rotten_sample(movies)
    agreement = ratings.score_agreement(sample)
    gap = ratings.gap_summary(sample)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Films", number(counts["movies"]), border=True)
    col2.metric("With a box office", number(counts["in_numbers"]), border=True)
    col3.metric("With critic and audience scores", number(counts["in_rotten"]), border=True)
    col4.metric("Found in the three sources", number(counts["in_all_sources"]), border=True)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric(
        "Median worldwide box office",
        number(kpis.median_worldwide_box_office(movies) / 1e6, "${:,.0f} M"),
        border=True,
    )
    col2.metric(
        "Votes and box office",
        number(kpis.votes_box_office_correlation(movies), "{:.2f}"),
        border=True,
    )
    col3.metric(
        "Critics and audience agreement",
        number(kpis.critics_audience_agreement(movies), "{:.2f}"),
        border=True,
    )
    col4.metric(
        "Films with a gap above 20 points",
        number(kpis.large_gap_share(movies), "{:.0f} %"),
        border=True,
    )
    st.caption(
        "**Median worldwide box office**: among the films of The Numbers, half earned more, "
        "half earned less. "
        "**Votes and box office**: Spearman correlation between the number of TMDB votes and "
        "the worldwide box office (0 = no link, 1 = same ranking). "
        "**Critics and audience agreement**: Spearman correlation between the two Rotten "
        "Tomatoes scores, for films found in TMDB and Rotten Tomatoes. "
        "**Gap**: audience score minus critic score, in points; the tile gives the share of "
        "films where they differ by more than 20."
    )

    if movies.empty:
        st.info("No film matches the filters.")
    else:
        left, right = st.columns(2)
        with left.container(border=True):
            st.subheader("Films per release year")
            per_year = overview.movies_per_year(movies).reset_index()
            per_year["year"] = per_year["year"].astype(str)
            st.bar_chart(
                per_year, x="year", y="movies", x_label="Release year", y_label="Films",
                color=BLUE, height=340,
            )  # fmt: skip
        with right.container(border=True):
            st.subheader("Most frequent genres")
            per_genre = overview.movies_per_genre(movies, top=10).reset_index()
            if per_genre.empty:
                st.info("No film with a genre matches the filters.")
            else:
                st.bar_chart(
                    per_genre, x="genre", y="movies", x_label="", y_label="Films",
                    color=BLUE, horizontal=True, sort="-movies", height=340,
                )  # fmt: skip
                st.caption("A film with several genres counts once in each of them.")

# ------------------------------------------------------------------------------ Box office
with tab_box_office:
    ranked = movies[movies["in_numbers"]]
    if len(ranked) < 3:
        st.info("Fewer than three films with a box office match the filters.")
    else:
        st.write(
            f"**{len(ranked):,} films** with a box office: The Numbers lists the 100 "
            "highest-grossing films of each release year."
        )

        left, right = st.columns([2, 3])
        with left.container(border=True):
            st.subheader("What goes with a high box office?")
            correlations = box_office.correlation_with_box_office(movies).rename(
                index={
                    "vote_average": "TMDB rating",
                    "critic_score_percentage": "Critic score",
                    "audience_score_percentage": "Audience score",
                    "vote_count": "Number of TMDB votes",
                }
            )
            st.dataframe(
                correlations.rename_axis("Compared with the box office"),
                column_config={
                    "n_films": st.column_config.NumberColumn("Films"),
                    "pearson": st.column_config.NumberColumn("Pearson", format="%.2f"),
                    "spearman": st.column_config.NumberColumn("Spearman", format="%.2f"),
                },
            )
            st.caption(
                "Correlation with the worldwide box office, from -1 to 1. Each line uses the "
                "films that have both values."
            )
        with right.container(border=True):
            st.subheader("Share of the box office made in the domestic market")
            by_year = box_office.domestic_share_by_year(movies).reset_index()
            by_year["year"] = by_year["year"].astype(int).astype(str)
            st.line_chart(
                by_year, x="year", y="median", x_label="Release year",
                y_label="Median domestic share (%)", color=BLUE, height=300,
            )  # fmt: skip

        left, right = st.columns([3, 2])
        with left.container(border=True):
            st.subheader("Median worldwide box office by genre")
            by_genre = characteristics.box_office_and_audience_by_genre(ranked)
            by_genre = by_genre.dropna(subset=["median_box_office"]).head(10).reset_index()
            if by_genre.empty:
                st.info("None of these films has a genre: genres come from Rotten Tomatoes.")
            else:
                by_genre["millions"] = by_genre["median_box_office"] / 1e6
                st.bar_chart(
                    by_genre, x="genre", y="millions", x_label="", y_label="Million US dollars",
                    color=BLUE, horizontal=True, sort="-millions", height=340,
                )  # fmt: skip
                st.caption(
                    "Films of The Numbers that were also found on Rotten Tomatoes. "
                    "Some genres hold very few films: see the table view of the chart."
                )
        with right.container(border=True):
            st.subheader("Highest-grossing films")
            top = ranked.nlargest(10, "worldwide_box_office")[
                ["title", "year", "worldwide_box_office"]
            ].assign(worldwide_box_office=lambda table: table["worldwide_box_office"] / 1e6)
            st.dataframe(
                top,
                hide_index=True,
                column_config={
                    "title": "Film",
                    "year": st.column_config.NumberColumn("Year", format="%d"),
                    "worldwide_box_office": st.column_config.NumberColumn(
                        "Worldwide box office", format="$%.0f M"
                    ),
                },
            )

# --------------------------------------------------------------------- Critics vs audience
with tab_ratings:
    if len(sample) < 3:
        st.info("Fewer than three films with both Rotten Tomatoes scores match the filters.")
    else:
        st.write(
            f"**{len(sample):,} films** found in TMDB and Rotten Tomatoes, with a critic score "
            "and an audience score. Gap = audience score minus critic score, in points."
        )
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Agreement (Spearman)", number(agreement["spearman"], "{:.2f}"), border=True)
        col2.metric("Median gap", number(gap["median_gap"], "{:+.0f} points"), border=True)
        col3.metric(
            "Audience rates higher", number(gap["pct_audience_higher"], "{:.0f} %"), border=True
        )
        col4.metric("Gap above 20 points", number(gap["pct_large_gap"], "{:.0f} %"), border=True)

        left, right = st.columns(2)
        with left.container(border=True):
            st.subheader("Critic score against audience score")
            st.scatter_chart(
                sample, x="critic_score_percentage", y="audience_score_percentage",
                x_label="Critic score (%)", y_label="Audience score (%)",
                color=BLUE + "99", size=30, height=560,
            )  # fmt: skip
            st.caption("One point per film. Top right: films that both sides rate highly.")
        with right.container(border=True):
            st.subheader("Median gap by genre")
            genre_gap = ratings.gap_by_genre(sample, min_films=MIN_MOVIES_PER_GENRE).reset_index()
            if genre_gap.empty:
                st.info(f"No genre has at least {MIN_MOVIES_PER_GENRE} films with these filters.")
            else:
                genre_gap["Who rates higher"] = genre_gap["median_gap"].map(
                    lambda value: "Audience" if value > 0 else "Critics" if value < 0 else "Equal"
                )
                st.bar_chart(
                    genre_gap, x="genre", y="median_gap", color="Who rates higher",
                    x_label="", y_label="Median gap (points)", horizontal=True,
                    sort="-median_gap", height=560,
                )  # fmt: skip
                st.caption(
                    f"Genres with at least {MIN_MOVIES_PER_GENRE} films. Right of zero: the "
                    "audience rates the genre higher than the critics."
                )

        columns = {
            "title": "Film",
            "year": st.column_config.NumberColumn("Year", format="%d"),
            "critic_score_percentage": st.column_config.NumberColumn("Critics", format="%d %%"),
            "audience_score_percentage": st.column_config.NumberColumn("Audience", format="%d %%"),
            "gap": st.column_config.NumberColumn("Gap", format="%+d"),
        }
        left, right = st.columns(2)
        with left.container(border=True):
            st.subheader("Loved by the audience, rejected by critics")
            loved = ratings.divisive_films(sample, "audience")
            st.caption(f"{len(loved)} films: audience at least 70 %, critics at most 40 %.")
            st.dataframe(loved[list(columns)].head(10), hide_index=True, column_config=columns)
        with right.container(border=True):
            st.subheader("Loved by critics, rejected by the audience")
            loved = ratings.divisive_films(sample, "critics")
            st.caption(f"{len(loved)} films: critics at least 70 %, audience at most 40 %.")
            st.dataframe(loved[list(columns)].head(10), hide_index=True, column_config=columns)

# ------------------------------------------------------------------------------ Monitoring
with tab_monitoring:
    st.caption("These checks describe the whole table: the filters do not apply here.")
    if log.empty:
        st.info(
            "No live collection has been recorded yet. The next run of "
            "`python -m movies_pipeline.pipeline --source api` writes the first line of the log."
        )
    else:
        complete = monitoring.completeness(log)
        last = log.iloc[-1]

        def downloaded(source: str, column: str) -> str:
            """Rows of the last collection, or the reason why there are none."""
            status = last[f"{source}_status"]
            return number(last[column]) if status == "ok" else status.capitalize()

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Age of the last collection", f"{fresh['age_hours']:.0f} h", border=True)
        col2.metric("TMDB rows downloaded", downloaded("tmdb", "tmdb_downloaded"), border=True)
        col3.metric(
            "The Numbers rows downloaded",
            downloaded("the_numbers", "the_numbers_downloaded"),
            border=True,
        )
        col4.metric(
            "Rotten Tomatoes pages found",
            downloaded("rotten_tomatoes", "rotten_tomatoes_found"),
            border=True,
        )
        refused = [
            monitoring.SOURCE_NAMES[source]
            for source in monitoring.SOURCES
            if last[f"{source}_status"] == "refused"
        ]
        if refused:
            st.warning(
                f"{', '.join(refused)} refused the last collection: the previous data was kept.",
                icon=":material/warning:",
            )
        if not complete["ok"]:
            names = ", ".join(monitoring.SOURCE_NAMES[source] for source in complete["empty"])
            st.error(
                f"{names} answered with no row in the last collection: its page layout may "
                "have changed.",
                icon=":material/error:",
            )

        st.subheader("Does each source still answer?")
        sources = monitoring.source_freshness(log, now=datetime.now(UTC)).reset_index()
        sources["source"] = sources["source"].map(monitoring.SOURCE_NAMES)
        sources["last_answer"] = sources["last_answer"].str[:16].str.replace("T", " ")
        sources["state"] = sources["ok"].map({True: "Up to date", False: "Stale"})
        st.dataframe(
            sources[["source", "last_answer", "age_hours", "state"]],
            hide_index=True,
            column_config={
                "source": "Source",
                "last_answer": "Last collection that succeeded (UTC)",
                "age_hours": st.column_config.NumberColumn("Age (hours)", format="%.0f"),
                "state": "State",
            },
        )
        st.caption(
            f"A source is stale when it has not answered for more than {limit:.0f} hours, "
            "even if the pipeline itself keeps running."
        )

        st.subheader("Last collections")
        history = (
            log.tail(10)
            .iloc[::-1]
            .assign(run=lambda table: table["run_at"].dt.strftime("%Y-%m-%d %H:%M"))
        )
        st.dataframe(
            history[
                [
                    "run",
                    "tmdb_downloaded",
                    "the_numbers_downloaded",
                    "rotten_tomatoes_looked_up",
                    "rotten_tomatoes_found",
                    "master_rows",
                    "movies_in_all_sources",
                ]
            ],
            hide_index=True,
            column_config={
                "run": "Collection (UTC)",
                "tmdb_downloaded": "TMDB rows",
                "the_numbers_downloaded": "The Numbers rows",
                "rotten_tomatoes_looked_up": "Rotten Tomatoes films looked up",
                "rotten_tomatoes_found": "Rotten Tomatoes pages found",
                "master_rows": "Films in the table",
                "movies_in_all_sources": "Films in the three sources",
            },
        )

    st.subheader("Drift since the reference copy")
    report = monitoring.read_summary()
    if report is None:
        st.info(
            "The monitoring has not run yet. `python -m movies_pipeline.monitoring` writes "
            "the summary read here."
        )
    else:
        drift = pd.DataFrame(report["drift"]).T.rename_axis("column").reset_index()
        drift["state"] = drift["drifted"].map({True: "Drifted", False: "Stable"})
        left, right = st.columns(2)
        with left:
            st.dataframe(
                drift[["column", "score", "threshold", "state"]],
                hide_index=True,
                column_config={
                    "column": "Column",
                    "score": st.column_config.NumberColumn("Distance", format="%.3f"),
                    "threshold": st.column_config.NumberColumn("Alert above", format="%.2f"),
                    "state": "State",
                },
            )
            st.caption(
                "Distance between today's values and those of the frozen copy "
                f"({report['reference']['movies']:,} films against "
                f"{report['current']['movies']:,} today), in standard deviations of the "
                "frozen copy. Drift is reported, it does not stop the daily refresh."
            )
        with right:
            indicators = pd.DataFrame(report["kpis"]).T.rename_axis("kpi").reset_index()
            indicators["kpi"] = indicators["kpi"].str.replace("_", " ").str.capitalize()
            st.dataframe(
                indicators,
                hide_index=True,
                column_config={
                    "kpi": "Key indicator",
                    "reference": st.column_config.NumberColumn("Frozen copy", format="compact"),
                    "current": st.column_config.NumberColumn("Today", format="compact"),
                },
            )
            st.caption(
                f"The key indicators on both tables, films of {CONFIG.start_year} to "
                f"{CONFIG.end_year}. Computed on {report['generated_at'][:16].replace('T', ' ')} "
                "UTC."
            )

    st.subheader("Missing values")
    missing = monitoring.missing_values(movies_all).reset_index()
    st.dataframe(
        missing,
        hide_index=True,
        column_config={
            "column": "Column",
            "source": "Source",
            "movies": st.column_config.NumberColumn("Films of that source"),
            "missing": st.column_config.NumberColumn("Missing"),
            "missing_share": st.column_config.ProgressColumn(
                "Share missing (%)", format="%.1f", min_value=0, max_value=100
            ),
        },
    )
    st.caption(
        "Each column is measured among the films of the source that provides it: a box-office "
        "value is only expected for the films of The Numbers."
    )
