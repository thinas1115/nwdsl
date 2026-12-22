"""版番号は pyproject.toml と nwdsl.__version__ の2か所にあるので、ずれを検出する。"""

import tomllib
from pathlib import Path

import nwdsl

ROOT = Path(__file__).resolve().parent.parent


def test_version_matches_pyproject():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert nwdsl.__version__ == project["version"]
