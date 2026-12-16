"""Sensores del segundo servidor, y el último envío en el principal."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import home_sensor
from .const import CONF_ROLE, DOMAIN, ROLE_SEND
from .sender import Sender
from .solar_sensor import async_setup_solar

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crea los sensores de cada modo."""
    if entry.data[CONF_ROLE] == ROLE_SEND:
        async_add_entities([LastSentSensor(entry)])
    else:
        await home_sensor.async_setup_entry(hass, entry, async_add_entities)
        async_setup_solar(hass, entry, async_add_entities)


class LastSentSensor(SensorEntity):
    """Cuándo preguntó por última vez el otro servidor."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "last_sent"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: ConfigEntry[Sender]) -> None:
        """Asocia el sensor al dispositivo del envío."""
        self._sender = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_last_sent"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Naturgy Red",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Se actualiza con cada recogida."""
        self.async_on_remove(self._sender.async_add_listener(self.async_write_ha_state))

    @property
    def native_value(self) -> datetime | None:
        """Momento de la última recogida."""
        return self._sender.last_sent
