"""Numeric HID readings and diagnostics."""

from homeassistant.components.sensor import SensorEntity, SensorStateClass

from .entity import BridgeEntity, discover

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    discover(entry, async_add_entities, Reading)


class Reading(BridgeEntity, SensorEntity):
    binary = False

    def __init__(self, coordinator, token, key, device, field):
        super().__init__(coordinator, token, key, device, field)
        self._attr_native_unit_of_measurement = field.unit
        if field.measurement:
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        return field.value if (field := self.field) else None

    @property
    def extra_state_attributes(self):
        if self.available and (field := self.field) and field.zero_disabled:
            return {"disabled": field.value == 0}
        return None
