"""Boolean HID readings."""

from homeassistant.components.binary_sensor import BinarySensorEntity

from .entity import BridgeEntity, discover

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    discover(entry, async_add_entities, Flag)


class Flag(BridgeEntity, BinarySensorEntity):
    binary = True

    @property
    def is_on(self):
        return field.value if (field := self.field) else None
