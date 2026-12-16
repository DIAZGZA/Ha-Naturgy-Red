"""Naturgy Red: un solo Home Assistant consulta Naturgy y comparte los datos."""

from __future__ import annotations

from datetime import timedelta
from functools import partial

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from .backup import async_check_backups, async_clear_issues
from .const import CONF_CODE, CONF_ROLE, DOMAIN, ROLE_SEND
from .coordinator import NO_CONTACT, NaturgyCoordinator, data_store
from .energy import EnergyReader
from .frontend import async_register_frontend
from .secret import async_decrypt, key_store
from .sender import Sender, SendView

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _platforms(entry: ConfigEntry) -> list[Platform]:
    if entry.data[CONF_ROLE] == ROLE_SEND:
        return [Platform.SENSOR]
    return [Platform.BUTTON, Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Prepara el punto de recogida. No responde hasta que se configura el envío."""
    hass.http.register_view(SendView(hass))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Prepara el envío o la recepción."""
    code = await async_decrypt(hass, entry.data[CONF_CODE])
    if entry.data[CONF_ROLE] == ROLE_SEND:
        if code is None:
            raise ConfigEntryError(translation_domain=DOMAIN, translation_key="lost_code")
        entry.runtime_data = Sender(code)
        await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))
        return True

    if code is None:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_code"
        )
    await async_register_frontend(hass)
    coordinator = NaturgyCoordinator(hass, entry, code)
    await coordinator.async_load()
    coordinator.energy = EnergyReader(hass, entry, coordinator)
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))
    coordinator.energy.async_start(entry)
    coordinator.async_start_live()
    entry.async_on_unload(async_at_started(hass, async_check_backups))
    entry.async_on_unload(
        async_track_time_interval(
            hass, partial(async_check_backups, hass), timedelta(days=1)
        )
    )
    # La primera vez trae todas las facturas y puede tardar: va en segundo plano.
    entry.async_create_background_task(
        hass, coordinator.async_force_refresh(), f"{DOMAIN}_primera_recogida"
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Detiene el envío o la recepción."""
    return await hass.config_entries.async_unload_platforms(entry, _platforms(entry))


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Borra el enlace. Los PDF y la base de datos se conservan."""
    await data_store(hass, entry.entry_id).async_remove()
    if not hass.config_entries.async_entries(DOMAIN):
        await key_store(hass).async_remove()
        async_clear_issues(hass)
        ir.async_delete_issue(hass, DOMAIN, NO_CONTACT)
