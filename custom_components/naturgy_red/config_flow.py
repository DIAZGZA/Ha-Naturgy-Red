"""Configuración desde la interfaz: enviar o recibir."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_CODE,
    CONF_HOMES,
    CONF_NAMES,
    CONF_NEW_CODE,
    CONF_ROLE,
    CONF_SOURCE,
    DOMAIN,
    FAMILIES,
    MAX_NAMES,
    ROLE_RECEIVE,
    ROLE_SEND,
    SOURCE_DOMAIN,
)
from .link import (
    LinkClient,
    LinkCodeError,
    LinkError,
    LinkNotReadyError,
    LinkVersionError,
    clean_url,
    new_code,
    valid_code,
)
from .secret import async_decrypt, async_encrypt
from .sender import account_id, source_data
from .solar import CONF_SOLAR, solar_errors, solar_schema

_LOGGER = logging.getLogger(__name__)

SECRET = TextSelector(
    TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="off")
)
CODE_SCHEMA = vol.Schema({vol.Required(CONF_CODE): SECRET})
EXAMPLES = {
    "example_cloud": "https://ejemplo.ui.nabu.casa",
    "example_vpn": "http://10.0.0.2:8123",
}
RECEIVE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): TextSelector(),
        vol.Required(CONF_CODE): SECRET,
        vol.Required(CONF_VERIFY_SSL, default=True): BooleanSelector(),
    }
)


def _services(supply: dict[str, Any]) -> str:
    families = {p["family"] for p in supply["products"] if p["active"]}
    found = ", ".join(f for f in FAMILIES if f in families)
    return f" ({found})" if found else ""


def homes_list(supplies: list[dict[str, Any]]) -> dict[str, str]:
    """Qué dirección es cada número del formulario, para no cruzar los nombres."""
    lines = [
        f"{number}. {(s['street'] or s['city'] or s['name']).title()}{_services(s)}"
        for number, s in enumerate(supplies[:MAX_NAMES], 1)
    ]
    return {"homes_list": "\n".join(lines)}


def homes_schema(
    supplies: list[dict[str, Any]], chosen: list[str] | None = None
) -> vol.Schema:
    """Viviendas que guardan sus facturas aquí, y sus nombres."""
    options = [
        SelectOptionDict(value=s["id"], label=f"{s['name']}{_services(s)}") for s in supplies
    ]
    ids = [o["value"] for o in options]
    default = ids if chosen is None else [i for i in ids if i in chosen]
    fields: dict[Any, Any] = {
        vol.Required(CONF_HOMES, default=default): SelectSelector(
            SelectSelectorConfig(
                options=options, multiple=True, mode=SelectSelectorMode.LIST
            )
        )
    }
    for number, supply in enumerate(supplies[:MAX_NAMES], 1):
        key = vol.Optional(
            f"name_{number}", description={"suggested_value": supply["name"]}
        )
        fields[key] = TextSelector()
    return vol.Schema(fields)


def homes_options(
    supplies: list[dict[str, Any]], user_input: dict[str, Any]
) -> dict[str, Any]:
    """Opciones a partir del formulario."""
    names = {
        supply["id"]: name
        for number, supply in enumerate(supplies[:MAX_NAMES], 1)
        if (name := user_input.get(f"name_{number}", "").strip())
    }
    return {CONF_HOMES: user_input[CONF_HOMES], CONF_NAMES: names}


def send_placeholders(hass: HomeAssistant, account: str, code: str) -> dict[str, str]:
    """Lo que hay que copiar en el otro servidor, y qué facturas se enviarán."""
    try:
        url = get_url(hass, allow_internal=False, prefer_external=True)
    except NoURLAvailableError:
        url = "–"
    data = source_data(hass, account) or {"viviendas": [], "archivos": {}, "facturas": []}
    saved = {f["supply"] for f in data["facturas"] or [] if f["id"] in data["archivos"]}
    names = [s["name"] for s in data["viviendas"] if s["id"] in saved]
    return {"code": code, "url": url, "homes": ", ".join(names) or "–"}


class NaturgyRedConfigFlow(ConfigFlow, domain=DOMAIN):
    """Alta del envío o de la recepción."""

    VERSION = 1

    def __init__(self) -> None:
        """Datos que pasan de una pantalla a la siguiente."""
        self._code = ""
        self._data: dict[str, Any] = {}
        self._received: dict[str, Any] = {}
        self._options: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Qué hace este servidor."""
        return self.async_show_menu(step_id="user", menu_options=[ROLE_SEND, ROLE_RECEIVE])

    async def async_step_send(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Muestra el código que hay que copiar en el otro servidor."""
        entries = self.hass.config_entries.async_loaded_entries(SOURCE_DOMAIN)
        if not entries:
            return self.async_abort(reason="no_source")
        await self.async_set_unique_id(ROLE_SEND)
        self._abort_if_unique_id_configured()
        accounts = [account_id(e) for e in entries]
        if user_input is not None:
            return self.async_create_entry(
                title="Enviar a otro Home Assistant",
                data={
                    CONF_ROLE: ROLE_SEND,
                    CONF_SOURCE: user_input.get(CONF_SOURCE, accounts[0]),
                    CONF_CODE: await async_encrypt(self.hass, self._code),
                },
            )
        self._code = self._code or new_code()
        fields: dict[Any, Any] = {}
        if len(entries) > 1:
            fields[vol.Required(CONF_SOURCE, default=accounts[0])] = SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(value=a, label=e.title)
                        for a, e in zip(accounts, entries, strict=True)
                    ]
                )
            )
        return self.async_show_form(
            step_id=ROLE_SEND,
            data_schema=vol.Schema(fields),
            description_placeholders=send_placeholders(self.hass, accounts[0], self._code),
        )

    async def _check(self, url: str, code: str, verify_ssl: bool) -> dict[str, str]:
        """Pide los datos al servidor principal para comprobar el enlace."""
        try:
            url = clean_url(url)
        except ValueError:
            return {CONF_URL: "invalid_url"}
        code = code.strip()
        if not valid_code(code):
            return {CONF_CODE: "invalid_code"}
        try:
            answer = await LinkClient(self.hass, url, code, verify_ssl).async_ask("datos")
        except LinkCodeError:
            return {CONF_CODE: "invalid_code"}
        except LinkNotReadyError:
            return {"base": "not_ready"}
        except LinkVersionError:
            return {"base": "version"}
        except LinkError as err:
            _LOGGER.warning("No hay enlace con el servidor principal: %s", err)
            return {"base": "cannot_connect"}
        self._received = answer["datos"]
        self._data = {
            CONF_ROLE: ROLE_RECEIVE,
            CONF_URL: url,
            CONF_CODE: await async_encrypt(self.hass, code),
            CONF_VERIFY_SSL: verify_ssl,
        }
        return {}

    async def async_step_receive(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pide la dirección y el código del servidor principal."""
        if self.hass.config_entries.async_entries(SOURCE_DOMAIN):
            return self.async_abort(reason="has_source")
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._check(
                user_input[CONF_URL], user_input[CONF_CODE], user_input[CONF_VERIFY_SSL]
            )
            if not errors:
                await self.async_set_unique_id(self._received["cuenta"])
                self._abort_if_unique_id_configured()
                return await self.async_step_homes()
        return self.async_show_form(
            step_id=ROLE_RECEIVE,
            data_schema=self.add_suggested_values_to_schema(RECEIVE_SCHEMA, user_input),
            description_placeholders=EXAMPLES,
            errors=errors,
        )

    async def async_step_homes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Qué viviendas guardan sus facturas en este servidor."""
        supplies = self._received["viviendas"]
        if user_input is not None:
            self._options = homes_options(supplies, user_input)
            return await self.async_step_solar()
        return self.async_show_form(
            step_id="homes",
            data_schema=homes_schema(supplies),
            description_placeholders=homes_list(supplies),
        )

    async def async_step_solar(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Coste y ayudas de las placas, empezando por lo puesto en el principal."""
        errors = solar_errors(user_input or {})
        if user_input is not None and not errors:
            return self.async_create_entry(
                title="Recibir de otro Home Assistant",
                data=self._data,
                options={**self._options, CONF_SOLAR: user_input},
            )
        saved = self._received.get(CONF_SOLAR) or {} if user_input is None else user_input
        return self.async_show_form(
            step_id="solar", data_schema=solar_schema(saved), errors=errors
        )

    async def _async_relink(self, entry: ConfigEntry) -> ConfigFlowResult:
        """Guarda el enlace nuevo, si es de la misma cuenta."""
        await self.async_set_unique_id(self._received["cuenta"])
        self._abort_if_unique_id_mismatch(reason="other_account")
        return self.async_update_reload_and_abort(entry, data_updates=self._data)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Cambiar la dirección o el código del servidor principal."""
        entry = self._get_reconfigure_entry()
        if entry.data[CONF_ROLE] == ROLE_SEND:
            return self.async_abort(reason="use_options")
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._check(
                user_input[CONF_URL], user_input[CONF_CODE], user_input[CONF_VERIFY_SSL]
            )
            if not errors:
                return await self._async_relink(entry)
        current = user_input or {
            CONF_URL: entry.data[CONF_URL],
            CONF_VERIFY_SSL: entry.data[CONF_VERIFY_SSL],
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(RECEIVE_SCHEMA, current),
            description_placeholders=EXAMPLES,
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """El servidor principal ya no acepta el código."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pide el código nuevo."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._check(
                entry.data[CONF_URL], user_input[CONF_CODE], entry.data[CONF_VERIFY_SSL]
            )
            if not errors:
                return await self._async_relink(entry)
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=CODE_SCHEMA, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> NaturgyRedOptionsFlow:
        """Opciones de cada modo."""
        return NaturgyRedOptionsFlow()


class NaturgyRedOptionsFlow(OptionsFlowWithReload):
    """En el principal, el código. En el segundo, las viviendas y las placas."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Elige la pantalla según el modo."""
        if self.config_entry.data[CONF_ROLE] == ROLE_SEND:
            return await self.async_step_code()
        return self.async_show_menu(step_id="init", menu_options=["homes", "solar"])

    async def async_step_solar(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Coste y ayudas de las placas."""
        options = self.config_entry.options
        errors = solar_errors(user_input or {})
        if user_input is not None and not errors:
            return self.async_create_entry(data={**options, CONF_SOLAR: user_input})
        saved = options.get(CONF_SOLAR, {}) if user_input is None else user_input
        return self.async_show_form(
            step_id="solar", data_schema=solar_schema(saved), errors=errors
        )

    async def async_step_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Muestra el código, y lo cambia si se pide."""
        entry = self.config_entry
        code = await async_decrypt(self.hass, entry.data[CONF_CODE])
        if user_input is not None and not user_input[CONF_NEW_CODE]:
            return self.async_create_entry(data={})
        if user_input is not None or code is None:
            code = new_code()
            self.hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_CODE: await async_encrypt(self.hass, code)}
            )
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_show_form(
            step_id="code",
            data_schema=vol.Schema(
                {vol.Required(CONF_NEW_CODE, default=False): BooleanSelector()}
            ),
            description_placeholders=send_placeholders(
                self.hass, entry.data[CONF_SOURCE], code
            ),
        )

    async def async_step_homes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Viviendas que guardan sus facturas aquí, y sus nombres."""
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if not coordinator or not coordinator.data:
            return self.async_abort(reason="no_data")
        supplies = coordinator.data["viviendas"]
        if user_input is not None:
            return self.async_create_entry(
                data={**self.config_entry.options, **homes_options(supplies, user_input)}
            )
        return self.async_show_form(
            step_id="homes",
            data_schema=homes_schema(supplies, self.config_entry.options.get(CONF_HOMES)),
            description_placeholders=homes_list(supplies),
        )
