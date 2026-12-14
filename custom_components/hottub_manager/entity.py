"""Identity shared by all Hot Tub Manager entities."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from . import DOMAIN
from .version import VERSION


class HotTubEntity(Entity):
    """Group manager diagnostics separately from the physical Spa Client device."""

    _attr_has_entity_name = True

    def _set_identity(self, entry: ConfigEntry, key: str, label: str) -> None:
        # Preserve the existing registry keys and user-assigned entity IDs.
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = label
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
            sw_version=VERSION,
        )
