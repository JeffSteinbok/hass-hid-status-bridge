"""Exercise release arithmetic without touching the live manifest."""

import json
import runpy
from pathlib import Path

import pytest

version = runpy.run_path(
    str(Path(__file__).parents[1] / ".github/scripts/release_version.py")
)["version"]


@pytest.mark.parametrize(
    ("part", "expected"), [("patch", "1.2.10"), ("minor", "1.3.0"), ("major", "2.0.0")]
)
def test_bump(tmp_path, part, expected):
    path = tmp_path / "manifest.json"
    path.write_text('{"name":"Test","version":"1.2.9"}')
    assert version(path) == "1.2.9"
    assert version(path, part) == expected
    assert json.loads(path.read_text()) == {"name": "Test", "version": expected}


def test_refuse_unexpected_format(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text('{"version":"1.2.3-beta"}')
    with pytest.raises(ValueError):
        version(path, "patch")
    assert json.loads(path.read_text())["version"] == "1.2.3-beta"
