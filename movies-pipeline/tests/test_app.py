"""Smoke test: the application starts and draws its four tabs, without a browser."""

import tomllib
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from movies_pipeline.analysis.common import ANALYSIS_FILE
from movies_pipeline.config import load_config

APP = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"
TABLE = load_config().data_dir / "merged" / ANALYSIS_FILE
REQUIREMENTS = APP.parent / "requirements.txt"
PYPROJECT = APP.parents[1] / "pyproject.toml"


@pytest.mark.skipif(not TABLE.exists(), reason="the analysis table has not been built")
def test_app_starts_without_error():
    app = AppTest.from_file(str(APP), default_timeout=60).run()

    assert not app.exception
    assert app.title[0].value.startswith("Movies")
    assert len(app.tabs) == 4


@pytest.mark.skipif(not TABLE.exists(), reason="the analysis table has not been built")
def test_app_survives_filters_that_match_no_film():
    app = AppTest.from_file(str(APP), default_timeout=60).run()

    app.sidebar.selectbox[0].set_value("The Numbers")
    app.sidebar.multiselect[0].set_value(["Anime"])
    app.sidebar.slider[0].set_value((2021, 2021))
    app.run()

    assert not app.exception


def test_the_online_version_installs_packages_declared_by_the_project():
    """app/requirements.txt (read by the host) must not drift away from pyproject.toml."""
    lines = REQUIREMENTS.read_text(encoding="utf-8").splitlines()
    wanted = {line.strip() for line in lines if line.strip() and not line.startswith("#")}
    declared = set(tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["dependencies"])

    assert "streamlit" in wanted
    assert wanted <= declared, f"not in pyproject.toml: {sorted(wanted - declared)}"
