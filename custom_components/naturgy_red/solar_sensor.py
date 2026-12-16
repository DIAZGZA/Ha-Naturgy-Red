"""Amortización en el segundo servidor: los datos llegan del principal."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import CURRENCY_EURO, UnitOfEnergy
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MAIN_SELF
from .coordinator import NaturgyConfigEntry, NaturgyCoordinator
from .solar import CONF_COST, CONF_SELF, SolarCostSensor


def _entity_id(hass: HomeAssistant, unique_id: str) -> str | None:
    return er.async_get(hass).async_get_entity_id("sensor", DOMAIN, unique_id)


@callback
def async_setup_solar(
    hass: HomeAssistant,
    entry: NaturgyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crea y quita los sensores según lo que haya puesto en el principal."""
    coordinator = entry.runtime_data
    known: set[type[SensorEntity]] = set()

    @callback
    def sync() -> None:
        if not (data := coordinator.data):
            return
        has_cost = bool(coordinator.solar.get(CONF_COST))
        wanted = {
            MainSelfSensor: has_cost and data.get(MAIN_SELF) is not None,
            ReceivedCostSensor: has_cost,
        }
        for sensor, exists in wanted.items():
            if exists and sensor not in known:
                known.add(sensor)
                async_add_entities([sensor(coordinator)])
            elif not exists:
                known.discard(sensor)
                if entity_id := _entity_id(hass, f"{entry.entry_id}_{sensor.key}"):
                    er.async_get(hass).async_remove(entity_id)

    sync()
    entry.async_on_unload(coordinator.async_add_listener(sync))


class MainSelfSensor(CoordinatorEntity[NaturgyCoordinator], SensorEntity):
    """Lectura del sensor de autoconsumo, que solo existe en el principal."""

    key = MAIN_SELF
    _attr_has_entity_name = True
    _attr_translation_key = "main_self"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: NaturgyCoordinator) -> None:
        """Asocia el sensor al dispositivo de la cuenta."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{self.key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})

    async def async_added_to_hass(self) -> None:
        """El sensor del coste apunta a este: se le avisa de que ya existe."""
        await super().async_added_to_hass()
        self.coordinator.async_update_listeners()

    @property
    def native_value(self) -> float | None:
        """Última lectura recibida."""
        return (self.coordinator.data or {}).get(MAIN_SELF)


class ReceivedCostSensor(CoordinatorEntity[NaturgyCoordinator], SensorEntity):
    """El mismo sensor que en Ha-Naturgy, al día con lo que envía el principal."""

    key = "solar_net_cost"
    _attr_has_entity_name = True
    _attr_translation_key = "solar_net_cost"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = CURRENCY_EURO
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: NaturgyCoordinator) -> None:
        """Toma los datos actuales."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{self.key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)})

    @property
    def available(self) -> bool:
        """Son datos puestos a mano: no caducan."""
        return True

    def _source(self) -> SolarCostSensor | None:
        solar = self.coordinator.solar
        if not solar.get(CONF_COST):
            return None
        return SolarCostSensor(self.coordinator.config_entry, solar)

    @property
    def native_value(self) -> Any:
        """Coste sin las ayudas recibidas."""
        return source.native_value if (source := self._source()) else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Datos de la tarjeta, con el sensor de autoconsumo que haya aquí."""
        if not (source := self._source()):
            return None
        used = self.coordinator.solar.get(CONF_SELF)
        if not used and (self.coordinator.data or {}).get(MAIN_SELF) is not None:
            entry_id = self.coordinator.config_entry.entry_id
            used = _entity_id(self.hass, f"{entry_id}_{MAIN_SELF}")
        return {**(source.extra_state_attributes or {}), "autoconsumo": used}
