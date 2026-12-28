"""One rate-limited snapshot stream per configured bridge."""

import asyncio
import json
import logging
import random
from datetime import timedelta
from email.utils import parsedate_to_datetime
from time import monotonic

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .snapshot import InvalidSnapshot, Snapshot, parse

DOMAIN = "hid_status_bridge"
LIMIT = 1024 * 1024


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def served_at(value: str | None):
    """Bridge-clock time of the response, if the Date header is usable."""
    try:
        served = parsedate_to_datetime(value) if isinstance(value, str) else None
    except TypeError, ValueError, IndexError:
        return None
    return served if served and served.tzinfo else None


class Client:
    """Share a probe and cooldown across flow, setup, manual updates and reloads."""

    def __init__(self, hass: HomeAssistant, url: str):
        self.session = async_get_clientsession(hass)
        self.url = url
        self.lock = asyncio.Lock()
        self.sample: Snapshot | None = None
        self.last: Snapshot | None = None
        self.interval = 30
        self.backoff = 0
        self.next_poll = 0.0
        self.error = "cannot_connect"

    async def read(self) -> Snapshot:
        async with self.lock:
            if monotonic() < self.next_poll:
                if self.sample and self.sample.expires > dt_util.utcnow():
                    return self.sample
                raise InvalidSnapshot("stale" if self.sample else self.error)
            self.sample = None
            delay = self.interval
            try:
                async with (
                    asyncio.timeout(10),
                    self.session.get(
                        self.url + "/v1/snapshot",
                        allow_redirects=False,
                        headers={"Accept-Encoding": "identity"},
                        auto_decompress=False,
                    ) as response,
                ):
                    if response.status == 429:
                        retry = response.headers.get("Retry-After", "")
                        if retry.isascii() and retry.isdigit() and len(retry) <= 9:
                            delay = max(delay, int(retry))
                        delay += random.uniform(1, 5)
                        raise InvalidSnapshot("busy")
                    if response.status == 404:
                        raise InvalidSnapshot("unsupported")
                    if response.status != 200:
                        raise InvalidSnapshot("cannot_connect")
                    data = bytearray()
                    async for chunk in response.content.iter_chunked(16384):
                        data.extend(chunk)
                        if len(data) > LIMIT:
                            raise InvalidSnapshot("invalid_snapshot")
                    sample = parse(
                        json.loads(data, object_pairs_hook=unique_object),
                        dt_util.utcnow(),
                        served_at(response.headers.get("Date")),
                        self.last,
                    )
            except InvalidSnapshot as err:
                self.error = str(err)
            except aiohttp.ClientError, TimeoutError:
                self.error = "cannot_connect"
            except ValueError, RecursionError, OverflowError:
                self.error = "invalid_snapshot"
            else:
                self.sample = self.last = sample
                self.interval = sample.interval
                self.next_poll = monotonic() + self.interval
                self.backoff = 0
                return sample
            if self.error == "cannot_connect":
                self.backoff = min(600, max(60, self.backoff * 2))
                delay = max(delay, self.backoff)
            self.next_poll = monotonic() + delay
            raise InvalidSnapshot(self.error)


def client_for(hass: HomeAssistant, url: str) -> Client:
    clients = hass.data.setdefault(DOMAIN, {})
    for key, client in list(clients.items()):
        if key != url and not client.lock.locked() and client.next_poll <= monotonic():
            del clients[key]
    if url not in clients:
        clients[url] = Client(hass, url)
    return clients[url]


class Coordinator(DataUpdateCoordinator[Snapshot]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        super().__init__(
            hass,
            logging.getLogger(__name__),
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(seconds=31),
        )
        self.cancel_expiry = None
        entry.async_on_unload(self.cancel_timer)

    @callback
    def cancel_timer(self):
        if self.cancel_expiry:
            self.cancel_expiry()
            self.cancel_expiry = None

    @callback
    def expire(self, now):
        self.cancel_expiry = None
        self.async_update_listeners()

    async def _async_update_data(self) -> Snapshot:
        client = client_for(self.hass, self.config_entry.data[CONF_URL])
        try:
            sample = await client.read()
            if sample.bridge != self.config_entry.unique_id:
                raise InvalidSnapshot("wrong_bridge")
        except InvalidSnapshot as err:
            raise UpdateFailed(
                str(err), retry_after=max(1, client.next_poll - monotonic() + 1)
            ) from None
        # HA rounds the scheduled time down to a whole second.
        self.update_interval = timedelta(
            seconds=max(1, client.next_poll - monotonic() + 1)
        )
        self.cancel_timer()
        self.cancel_expiry = async_track_point_in_utc_time(
            self.hass, self.expire, sample.expires
        )
        return sample
