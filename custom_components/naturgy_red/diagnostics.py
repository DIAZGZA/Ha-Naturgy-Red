"""Diagnóstico sin datos personales: solo recuentos y fechas."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_HOMES, CONF_ROLE, CONF_SOURCE, MAIN_SELF, ROLE_SEND
from .energy import CONF_ENERGY
from .sender import source_data
from .solar import CONF_COST, CONF_SOLAR


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Resumen que se puede compartir. No incluye el código ni la dirección."""
    role = entry.data[CONF_ROLE]
    if role == ROLE_SEND:
        sent = entry.runtime_data.last_sent
        data = source_data(hass, entry.data[CONF_SOURCE])
        result: dict[str, Any] = {"ultimo_envio": sent.isoformat() if sent else None}
    else:
        data = entry.runtime_data.data
        result = {
            "ultima_recogida_correcta": entry.runtime_data.last_update_success,
            "energia_elegida": sorted(entry.options.get(CONF_ENERGY) or {}),
            "energia_recibida": {
                k: sorted(v)
                for k, v in entry.runtime_data.energy.reading.items()
                if isinstance(v, dict)
            },
            "viviendas_elegidas": len(entry.options.get(CONF_HOMES, [])),
        }
    result = {"modo": role, **result}
    if not data:
        return result | {"datos": None}
    return result | {
        "placas": {
            "propias": bool(role != ROLE_SEND and entry.options.get(CONF_SOLAR)),
            "del_principal": bool((data.get(CONF_SOLAR) or {}).get(CONF_COST)),
            "autoconsumo": data.get(MAIN_SELF) is not None,
        },
        "actualizado": data["updated"],
        "problemas": list(data["problemas"]),
        "viviendas": len(data["viviendas"]),
        "facturas": len(data["facturas"] or []),
        "facturas_leidas": len(data["detalle"]),
        "facturas_guardadas": len(data["archivos"]),
        "movimientos": len(data["movimientos"] or []),
    }
