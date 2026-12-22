import tomllib
from pathlib import Path

import concilia_sql

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_installed_version_matches_pyproject():
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as file:
        project = tomllib.load(file)["project"]

    assert concilia_sql.__version__ == project["version"]
