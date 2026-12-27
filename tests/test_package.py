"""Marketplace installs the domain directory directly from a tag."""

import json
import re
from pathlib import Path


def test_package():
    project = Path(__file__).parents[1]
    root = project / "custom_components/hid_status_bridge"
    catalog = json.loads((project / "hacs.json").read_text())
    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["domain"] == root.name
    assert catalog["name"] == manifest["name"]
    assert catalog["homeassistant"] == "2026.10.4"
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    assert manifest["config_flow"] and manifest["iot_class"] == "local_polling"
    assert json.loads((root / "strings.json").read_text()) == json.loads(
        (root / "translations/en.json").read_text()
    )
    for name in (
        "__init__.py",
        "config_flow.py",
        "sensor.py",
        "binary_sensor.py",
        "brand/icon.png",
        "brand/icon@2x.png",
    ):
        assert (root / name).stat().st_size > 0
