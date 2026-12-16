"""Servidor principal: entrega los datos de Ha-Naturgy a los demás servidores."""

from __future__ import annotations

import base64
from collections.abc import Callable
from datetime import datetime
import hashlib
from http import HTTPStatus
import json
import logging
import math
from pathlib import Path
from typing import Any

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.components.http.ban import process_wrong_login
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, UnitOfEnergy
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import EnergyConverter

from .const import (
    CONF_ROLE,
    CONF_SOURCE,
    DOMAIN,
    LINK_PATH,
    LIVE,
    MAIN_SELF,
    PDF_FOLDER,
    PROTOCOL,
    ROLE_SEND,
    SOURCE_DOMAIN,
)
from .link import HEADER, LinkCodeError, seal, unseal
from .solar import CONF_SELF, CONF_SOLAR

_LOGGER = logging.getLogger(__name__)

MAX_QUESTION = 16384
# Lo que se envía. El DNI y la contraseña no están en estos datos.
FIELDS = (
    "updated",
    "viviendas",
    "facturas",
    "detalle",
    "consumo",
    "monedero",
    "movimientos",
    "problemas",
    "pendientes",
    CONF_SOLAR,
)


def account_id(entry: ConfigEntry) -> str:
    """Identificador estable de la cuenta, también si se reinstala Ha-Naturgy."""
    return entry.unique_id or entry.entry_id


def self_reading(hass: HomeAssistant, entity_id: str) -> float | None:
    """Lectura actual del sensor de autoconsumo, en kWh."""
    if not (state := hass.states.get(entity_id)):
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if not math.isfinite(value) or unit not in EnergyConverter.VALID_UNITS:
        return None
    return round(EnergyConverter.convert(value, unit, UnitOfEnergy.KILO_WATT_HOUR), 3)


def source_runtime(hass: HomeAssistant, account: str) -> Any:
    """El Ha-Naturgy en marcha de una cuenta, o None."""
    for entry in hass.config_entries.async_entries(SOURCE_DOMAIN):
        if account_id(entry) == account and entry.state is ConfigEntryState.LOADED:
            return getattr(entry, "runtime_data", None)
    return None


def source_data(hass: HomeAssistant, account: str) -> dict[str, Any] | None:
    """Últimos datos leídos por Ha-Naturgy, o None si aún no los tiene."""
    for entry in hass.config_entries.async_entries(SOURCE_DOMAIN):
        if account_id(entry) == account and entry.state is ConfigEntryState.LOADED:
            data = getattr(getattr(entry, "runtime_data", None), "data", None)
            if not data or "archivos" not in data:
                return None
            # El sensor de autoconsumo solo existe aquí: se envía su lectura.
            solar = entry.options.get(CONF_SOLAR) or {}
            result = {**data, CONF_SOLAR: {k: v for k, v in solar.items() if k != CONF_SELF}}
            if solar.get(CONF_SELF):
                result[MAIN_SELF] = self_reading(hass, solar[CONF_SELF])
            if reader := getattr(entry.runtime_data, "energy", None):
                # Desde la versión 0.5 de Ha-Naturgy hay lecturas en directo.
                result[LIVE] = reader.configured
            return result
    return None


class Sender:
    """Estado del envío."""

    def __init__(self, code: str) -> None:
        """Guarda el código ya descifrado."""
        self.code = code
        self.last_sent: datetime | None = None
        self._listeners: list[Callable[[], None]] = []

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Avisa cuando otro servidor recoge los datos."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def async_sent(self) -> None:
        """Otro servidor acaba de recoger los datos."""
        self.last_sent = dt_util.utcnow()
        for listener in self._listeners:
            listener()


def _answer(
    question: dict[str, Any], data: dict[str, Any], account: str, root: Path
) -> dict[str, Any]:
    """Respuesta a una pregunta. Bloquea: va en un hilo aparte."""
    if question["pedir"] == "pdf":
        # La ruta sale de los datos guardados, nunca de la pregunta.
        relative = data["archivos"].get(question.get("id"))
        try:
            content = (root / relative).read_bytes() if relative else None
        except OSError as err:
            _LOGGER.warning("No se pudo leer una factura: %s", type(err).__name__)
            content = None
        return {"pdf": base64.b64encode(content).decode() if content else None}
    payload = {k: data.get(k) for k in FIELDS}
    payload |= {"cuenta": account, "disponibles": sorted(data["archivos"])}
    mark = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    # La lectura cambia a todas horas: va aparte, para no reenviar todo lo demás.
    reading = {k: data[k] for k in (MAIN_SELF, LIVE) if k in data}
    if question.get("huella") == mark:
        return {"igual": True, **reading}
    return {"datos": payload, "huella": mark, **reading}


class SendView(HomeAssistantView):
    """Punto de recogida. El código de enlace hace de contraseña."""

    url = LINK_PATH
    name = f"api:{DOMAIN}:enviar"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        """Guarda Home Assistant."""
        self._hass = hass

    async def post(self, request: web.Request) -> web.Response:
        """Responde solo a quien tiene el código."""

        def refuse(mark: str, status: HTTPStatus) -> web.Response:
            return web.Response(status=status, headers={HEADER: mark})

        entry = next(
            (
                e
                for e in self._hass.config_entries.async_loaded_entries(DOMAIN)
                if e.data[CONF_ROLE] == ROLE_SEND
            ),
            None,
        )
        if entry is None:
            return refuse("espera", HTTPStatus.NOT_FOUND)
        body = bytearray()
        async for chunk in request.content.iter_chunked(MAX_QUESTION):
            body += chunk
            if len(body) > MAX_QUESTION:
                return refuse("grande", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        sender: Sender = entry.runtime_data
        try:
            question = unseal(sender.code, bytes(body))
        except LinkCodeError:
            # Queda en el registro y cuenta para el bloqueo de direcciones.
            await process_wrong_login(request)
            return refuse("codigo", HTTPStatus.UNAUTHORIZED)
        if question.get("v") != PROTOCOL:
            return refuse("version", HTTPStatus.CONFLICT)
        account = entry.data[CONF_SOURCE]
        if not (data := source_data(self._hass, account)):
            return refuse("espera", HTTPStatus.SERVICE_UNAVAILABLE)

        live: dict[str, Any] | None = None
        if question["pedir"] == LIVE:
            reader = getattr(source_runtime(self._hass, account), "energy", None)
            if reader:
                reader.async_set_remote(question.get(LIVE))
            live = {LIVE: reader.local if reader else {}}

        def build() -> bytes:
            if live is not None:
                return seal(sender.code, {**live, "n": question["n"]})
            root = Path(self._hass.config.path(PDF_FOLDER))
            answer = _answer(question, data, account, root)
            return seal(sender.code, {**answer, "n": question["n"]})

        content = await self._hass.async_add_executor_job(build)
        if question["pedir"] == "datos":
            sender.async_sent()
        return web.Response(
            body=content,
            headers={HEADER: "ok", "Cache-Control": "no-store"},
            content_type="application/octet-stream",
        )
