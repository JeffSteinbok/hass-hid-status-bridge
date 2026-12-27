"""Discover fields on every poll, including when the initial scan was empty."""

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .coordinator import DOMAIN, Coordinator
from .snapshot import Device, Field

SENSOR_ICONS = {
    "loadPercent": "mdi:gauge",
    "keyRows": "mdi:grid",
    "keyColumns": "mdi:grid",
    "keyWidthPixels": "mdi:monitor",
    "keyHeightPixels": "mdi:monitor",
    "lcdWidthPixels": "mdi:monitor",
    "lcdHeightPixels": "mdi:monitor",
}


def discover(entry, add_entities, entity_type):
    coordinator = entry.runtime_data
    seen = set()

    @callback
    def reconcile():
        if not coordinator.last_update_success:
            return
        additions = []
        for token, device in coordinator.data.devices.items():
            for key, field in device.fields.items():
                if field.binary == entity_type.binary and (token, key) not in seen:
                    seen.add((token, key))
                    additions.append(
                        entity_type(coordinator, token, key, device, field)
                    )
        if additions:
            add_entities(additions)

    entry.async_on_unload(coordinator.async_add_listener(reconcile))
    reconcile()


class BridgeEntity(CoordinatorEntity[Coordinator]):
    _attr_has_entity_name = True
    binary: bool

    def __init__(
        self,
        coordinator: Coordinator,
        token: str,
        key: str,
        device: Device,
        field: Field,
    ):
        super().__init__(coordinator)
        self.token = token
        self.key = key
        identifier = f"{coordinator.data.bridge}:{token}"
        self._attr_unique_id = f"{identifier}:{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, identifier)},
            name=device.name,
            manufacturer=device.manufacturer,
            model=device.model,
        )
        self._attr_name = field.name
        self._attr_device_class = field.device_class
        self.unit = field.unit
        if field.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def field(self) -> Field | None:
        data = self.coordinator.data
        if (
            (device := data.devices.get(self.token))
            and (field := device.fields.get(self.key))
            and field.binary == self.binary
            and field.unit == self.unit
        ):
            return field
        return None

    @property
    def available(self):
        return (
            super().available
            and self.coordinator.data.expires > dt_util.utcnow()
            and (field := self.field) is not None
            and field.value is not None
        )

    @property
    def icon(self):
        # Leave device-class icons (including battery level) to the frontend.
        if self.device_class is not None or not (field := self.field):
            return None
        base, on, off = field.icons
        if not self.binary:
            return base or SENSOR_ICONS.get(self.key)
        if self.available:
            base = (on if field.value else off) or base
        return base or ("mdi:battery" if self.key == "batteryFull" else None)
