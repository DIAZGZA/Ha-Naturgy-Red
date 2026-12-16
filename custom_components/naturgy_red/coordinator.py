"""Segundo servidor: recibe los datos del principal, sin conectarse a Naturgy."""

from __future__ import annotations

import base64
import logging
from pathlib import Path
import re
import sqlite3
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util, slugify

from .archive import (
    Archive,
    merge_invoices,
    merge_movements,
    merge_series,
    merge_supplies,
)
from .backup import async_writing
from .const import (
    CONF_HOMES,
    CONF_NAMES,
    DATABASE,
    DOMAIN,
    FAMILIES,
    LIVE,
    LIVE_INTERVAL,
    MAIN_SELF,
    MAX_SILENCE,
    NOTICE_AFTER,
    PDF_FOLDER,
    RETRY_INTERVAL,
    STORAGE_VERSION,
    UPDATE_INTERVAL,
)
from .energy import EnergyReader
from .link import LinkClient, LinkCodeError, LinkError
from .solar import CONF_COST, CONF_SOLAR

_LOGGER = logging.getLogger(__name__)

NO_CONTACT = "no_contact"

type NaturgyConfigEntry = ConfigEntry[NaturgyCoordinator]


def data_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Archivo privado con los últimos datos recibidos."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}", private=True)


class NaturgyCoordinator(DataUpdateCoordinator[dict[str, Any] | None]):
    """Pregunta al servidor principal si hay algo nuevo."""

    config_entry: NaturgyConfigEntry
    energy: EnergyReader

    def __init__(self, hass: HomeAssistant, entry: NaturgyConfigEntry, code: str) -> None:
        """Prepara el coordinador."""
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=UPDATE_INTERVAL
        )
        self._link = LinkClient(
            hass, entry.data[CONF_URL], code, entry.data[CONF_VERIFY_SSL]
        )
        self._root = Path(hass.config.path(PDF_FOLDER))
        self._archive = Archive(self._root / DATABASE, entry.unique_id or entry.entry_id)
        self._store = data_store(hass, entry.entry_id)
        self._last_contact = dt_util.utcnow()
        # None: el principal no tiene lecturas en directo o no acepta el código.
        self._live: bool | None = None
        self._asking = False

    @callback
    def async_start_live(self) -> None:
        """Intercambia las lecturas mientras la integración esté cargada."""
        self.config_entry.async_on_unload(
            async_track_time_interval(self.hass, self.async_ask_live, LIVE_INTERVAL)
        )

    async def async_ask_live(self, _now: Any = None) -> None:
        """Envía las lecturas de aquí y recibe las del principal."""
        if self._asking or self._live is None:
            return
        if not (self._live or self.energy.configured):
            return
        self._asking = True
        try:
            answer = await self._link.async_ask(LIVE, lecturas=self.energy.local)
            self.energy.async_set_remote(answer.get(LIVE))
        except LinkCodeError:
            # No se insiste: muchos intentos bloquearían la dirección en el principal.
            self._live = None
        except LinkError as err:
            _LOGGER.debug("Sin lecturas en directo: %s", err)
        finally:
            self._asking = False

    async def async_load(self) -> None:
        """Recupera lo guardado, para tener datos aunque el principal esté apagado."""
        self.data = await self._store.async_load()
        if self.data:
            self._apply_names(self.data)

    @property
    def solar(self) -> dict[str, Any]:
        """Datos de las placas: los puestos aquí o, si no hay, los del principal."""
        own = self.config_entry.options.get(CONF_SOLAR) or {}
        return own if own.get(CONF_COST) else (self.data or {}).get(CONF_SOLAR) or {}

    def _apply_names(self, data: dict[str, Any]) -> None:
        """Los nombres de este servidor mandan sobre los del principal."""
        names = self.config_entry.options.get(CONF_NAMES, {})
        for supply in data["viviendas"]:
            supply["name"] = names.get(supply["id"]) or supply["name"]

    async def async_force_refresh(self) -> None:
        """Pregunta ahora al servidor principal. No consulta Naturgy."""
        await self.async_refresh()
        await self.async_ask_live()

    async def _async_update_data(self) -> dict[str, Any]:
        previous = self.data
        try:
            answer = await self._link.async_ask(
                "datos", huella=(previous or {}).get("huella")
            )
        except LinkCodeError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_code"
            ) from err
        except LinkError as err:
            return self._without_contact(err)
        self._last_contact = dt_util.utcnow()
        ir.async_delete_issue(self.hass, DOMAIN, NO_CONTACT)
        self.update_interval = UPDATE_INTERVAL

        if "datos" in answer:
            data = await self._merge(answer["datos"])
            data["huella"] = answer["huella"]
        elif previous:
            data = {**previous, "problemas": dict(previous["problemas"])}
        else:
            raise self._failure("respuesta vacía")
        self._apply_names(data)
        data["archivos"] = await self._sync_pdfs(
            data, (previous or {}).get("archivos", {})
        )
        self._live = answer.get(LIVE)
        before = (previous or {}).get(MAIN_SELF)
        data.pop(MAIN_SELF, None)
        if MAIN_SELF in answer:
            # Sin lectura en este momento, vale la última.
            reading = answer[MAIN_SELF]
            data[MAIN_SELF] = before if reading is None else reading
        # La lectura sola no merece escribir en el disco cada hora.
        if {**data, MAIN_SELF: before} != {**(previous or {}), MAIN_SELF: before}:
            await self._save(data)
        return data

    @staticmethod
    def _failure(reason: str) -> UpdateFailed:
        return UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="update_failed",
            translation_placeholders={"error": reason},
        )

    def _without_contact(self, err: LinkError) -> dict[str, Any]:
        """Mantiene los últimos datos unos días, y avisa si el silencio se alarga."""
        self.update_interval = RETRY_INTERVAL
        silence = dt_util.utcnow() - self._last_contact
        if silence >= NOTICE_AFTER:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                NO_CONTACT,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=NO_CONTACT,
            )
        if self.data and silence < MAX_SILENCE:
            _LOGGER.debug("Sin contacto con el servidor principal: %s", err)
            return self.data
        raise self._failure(str(err)) from err

    async def _merge(self, received: dict[str, Any]) -> dict[str, Any]:
        """Une lo recibido al histórico de este servidor, que nunca se recorta."""
        data = {**received, "cuenta": self.config_entry.entry_id}
        data["problemas"] = dict(received["problemas"] or {})
        data["pendientes"] = received["pendientes"] or 0
        try:
            old = await self.hass.async_add_executor_job(self._archive.load)
        except (sqlite3.Error, OSError, ValueError) as err:
            _LOGGER.error("No se pudo leer la base de datos: %s", err)
            data["problemas"]["base_datos"] = str(err)
            return data
        data["viviendas"] = merge_supplies(old["viviendas"], received["viviendas"])
        data["facturas"] = merge_invoices(old["facturas"], received["facturas"])
        data["detalle"] = {**old["detalle"], **received["detalle"]}
        data["consumo"] = {
            key: merge_series(old["consumo"].get(key) or [], received["consumo"].get(key))
            for key in {**old["consumo"], **received["consumo"]}
        }
        data["movimientos"] = merge_movements(old["movimientos"], received["movimientos"])
        return data

    async def _save(self, data: dict[str, Any]) -> None:
        if "base_datos" not in data["problemas"]:
            try:
                async with async_writing(self.hass):
                    await self.hass.async_add_executor_job(self._archive.save, data)
            except (sqlite3.Error, OSError) as err:
                _LOGGER.error("No se pudo guardar en la base de datos: %s", err)
                data["problemas"]["base_datos"] = str(err)
        if "base_datos" in data["problemas"]:
            # Sin huella, la próxima vez se pide todo y se vuelve a intentar.
            data["huella"] = None
        await self._store.async_save(data)

    async def _sync_pdfs(
        self, data: dict[str, Any], before: dict[str, str]
    ) -> dict[str, str]:
        """Recoge las facturas que faltan de las viviendas elegidas."""
        paths = self._paths(data)
        run = self.hass.async_add_executor_job
        await run(_move_renamed, self._root, before, paths)
        missing = await run(_missing, paths)
        available = set(data["disponibles"])
        data["problemas"].pop("pdf", None)
        for key in [k for k in paths if k in missing and k in available]:
            try:
                answer = await self._link.async_ask("pdf", id=key)
                content = base64.b64decode(answer.get("pdf") or "")
                if not content.startswith(b"%PDF"):
                    raise LinkError("el servidor principal no encuentra una factura")
                await run(_write, paths[key], content)
                missing.discard(key)
            except (LinkError, OSError) as err:
                # Los datos ya recibidos valen: las facturas se piden otra vez después.
                reason = str(err) if isinstance(err, LinkError) else type(err).__name__
                _LOGGER.warning("No se pudo recibir una factura: %s", reason)
                data["problemas"]["pdf"] = reason
        return {
            key: path.relative_to(self._root).as_posix()
            for key, path in paths.items()
            if key not in missing
        }

    def _paths(self, data: dict[str, Any]) -> dict[str, Path]:
        """Dónde va cada factura: vivienda/año de emisión/servicio/mes_factura.pdf."""
        names = {s["id"]: s["name"] for s in data["viviendas"]}
        chosen = self.config_entry.options.get(CONF_HOMES, list(names))
        paths = {}
        for invoice in data["facturas"] or []:
            if not invoice["pdf"] or invoice["supply"] not in chosen:
                continue
            issued = invoice["date"] or "sin-fecha"
            safe_id = re.sub(r"[^A-Za-z0-9_-]+", "_", invoice["id"])[:60]
            paths[invoice["id"]] = (
                self._root
                / slugify(names.get(invoice["supply"], "vivienda"))
                / (issued[:4] if invoice["date"] else issued)
                / (invoice["family"] if invoice["family"] in FAMILIES else "otros")
                / f"{issued[:7]}_{safe_id}.pdf"
            )
        return paths


def _missing(paths: dict[str, Path]) -> set[str]:
    return {key for key, path in paths.items() if not path.is_file()}


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".part")
    temporary.write_bytes(content)
    temporary.replace(path)


def _move_renamed(root: Path, before: dict[str, str], paths: dict[str, Path]) -> None:
    """Lleva los PDF a la carpeta con el nombre actual y quita las que queden vacías."""
    for key, relative in before.items():
        old, new = root / relative, paths.get(key)
        if new is None or old == new or new.exists() or not old.is_file():
            continue
        try:
            new.parent.mkdir(parents=True, exist_ok=True)
            old.replace(new)
            for folder in list(old.parents)[:3]:
                folder.rmdir()
        except OSError as err:
            # rmdir falla si la carpeta aún tiene algo, y es lo normal.
            _LOGGER.debug("Al mover una factura: %s", type(err).__name__)
