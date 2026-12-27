"""Isolated Home Assistant fixtures."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.util import dt as dt_util

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def enable(enable_custom_integrations):
    pass


@pytest.fixture
def snapshot():
    data = json.loads((Path(__file__).parent / "fixtures/snapshot.json").read_text())
    now = dt_util.utcnow()
    data.update(
        sampledAt=now.isoformat(), expiresAt=(now + timedelta(seconds=90)).isoformat()
    )
    return data
