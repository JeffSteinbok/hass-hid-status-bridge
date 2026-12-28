"""Load the integration on newer Core versions ahead of the pytest plugin."""

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from homeassistant import bootstrap, config_entries, core, loader
from homeassistant.util import dt as dt_util

from custom_components.hid_status_bridge.coordinator import DOMAIN


async def run(path):
    hass = core.HomeAssistant(path)
    hass.config.skip_pip = True
    loader.async_setup(hass)
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    assert await bootstrap.async_load_base_functionality(hass)
    await hass.config_entries.async_initialize()
    snapshot = json.loads(Path("tests/fixtures/snapshot.json").read_text())
    now = dt_util.utcnow()
    snapshot.update(
        sampledAt=now.isoformat(), expiresAt=(now + timedelta(seconds=90)).isoformat()
    )

    async def chunks(size):
        yield json.dumps(snapshot).encode()

    with patch(
        "custom_components.hid_status_bridge.coordinator.async_get_clientsession"
    ) as session:
        response = session.return_value.get.return_value.__aenter__.return_value
        response.status = 200
        response.headers = {}
        response.content.iter_chunked = chunks
        flow = hass.config_entries.flow
        form = await flow.async_init(DOMAIN, context={"source": "user"})
        result = await flow.async_configure(
            form["flow_id"], {"url": "http://bridge.example:8765"}
        )
        await hass.async_block_till_done()
        assert result["type"] == "create_entry"
        entry = result["result"]
        assert entry.state == config_entries.ConfigEntryState.LOADED
        assert len(hass.states.async_all(["binary_sensor", "sensor"])) == 18
        assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_stop(force=True)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(tmp))
