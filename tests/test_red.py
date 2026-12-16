"""Pruebas del enlace, con un Ha-Naturgy simulado. Todos los datos son inventados."""

import copy
from datetime import timedelta
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

import aiohttp
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from yarl import URL

from custom_components.naturgy_red import link, sender
from custom_components.naturgy_red.const import DOMAIN
from custom_components.naturgy_red.energy import EnergyReader
from custom_components.naturgy_red.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

COMPONENT = Path(link.__file__).parent
PDF = b"%PDF-1.4 inventado"
URL_MAIN = "http://principal.example:8123"


def home(number, name, *families):
    return {
        "id": number, "name": name, "street": f"CALLE {name}", "city": "TERUEL", "aliases": [],
        "products": [
            {"family": f, "active": True, "contract": f"{number}{f}", "cups": f"ES-{number}{f}", "end": None}
            for f in families
        ],
    }


def invoice(number, supply, family, amount, date="2026-01-03"):
    return {
        "id": number, "supply": supply, "family": family, "date": date, "amount": amount,
        "start": None, "end": None, "pending": None, "pdf": f"doc{number}",
    }


SOURCE = {
    "updated": "2026-01-10T10:00:00+00:00",
    "viviendas": [home("S1", "Piso", "luz", "gas"), home("S2", "Campo", "luz")],
    "facturas": [invoice("F1", "S1", "luz", 50.5), invoice("F2", "S1", "gas", 80), invoice("F3", "S2", "luz", 5)],
    "detalle": {"F3": {"valoracion": 18.0, "ahorro_excedentes": 20.0}},
    "archivos": {"F1": "piso/F1.pdf", "F3": "campo/F3.pdf"},
    "consumo": {"S1_luz": [{"date": "2026-01-01", "total": 120, "punta": None, "llano": None, "valle": 60}]},
    "monedero": {"balance": 33.4, "automatic": True},
    "movimientos": [],
    "problemas": {},
    "pendientes": 0,
    "cuenta": "x",
    "formas": {},
}


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    """Permite cargar la integración."""


class Main:
    """El servidor principal: responde con la vista real, sin pasar por la red."""

    def __init__(self, hass, tmp_path):
        self.code = link.new_code()
        self.data = copy.deepcopy(SOURCE)
        self.root = tmp_path / "principal"
        for relative in self.data["archivos"].values():
            (self.root / relative).parent.mkdir(parents=True, exist_ok=True)
            (self.root / relative).write_bytes(PDF)
        self.asked = []
        self.down = None
        self.solar = {"solar_cost": 5000}
        self.extra = {}
        self.live = {}
        self.received = None

    async def ask(self, client, request, **details):
        if self.down:
            raise self.down
        if client._code != self.code:
            raise link.LinkCodeError("no")
        self.asked.append(request)
        if request == "lecturas":
            self.received = details["lecturas"]
            return {"lecturas": self.live}
        data = {**self.data, "solar": self.solar, **self.extra}
        answer = sender._answer({"pedir": request, **details}, data, "cuenta", self.root)
        return json.loads(json.dumps(answer))


@pytest.fixture
def main(hass, tmp_path):
    server = Main(hass, tmp_path)

    async def ask(self, request, **details):
        return await server.ask(self, request, **details)

    with (
        patch.object(link.LinkClient, "async_ask", ask),
        patch.object(hass.config, "path", lambda *p: str(tmp_path.joinpath("segundo", *p))),
    ):
        server.folder = tmp_path / "segundo/naturgy_facturas"
        yield server


async def receive(hass, main, homes=("S2",), **names):
    """Configura el segundo servidor como lo haría el usuario."""
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "receive"})
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "vpn"})
    result = await flow.async_configure(result["flow_id"], {"url": URL_MAIN, "code": main.code})
    assert result["step_id"] == "homes", result
    result = await flow.async_configure(result["flow_id"], {"homes": list(homes), **names})
    # Los datos de las placas no se preguntan.
    assert result["type"] == "create_entry"
    await hass.async_block_till_done(wait_background_tasks=True)
    return result["result"]


def value(hass, entry, key, supply=""):
    unique = "_".join(p for p in (entry.entry_id, supply, key) if p)
    entity = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, unique)
    assert entity, unique
    return hass.states.get(entity)


def saved(main):
    return sorted(p.relative_to(main.folder).as_posix() for p in main.folder.rglob("*.pdf"))


async def refresh(hass, entry):
    await entry.runtime_data.async_force_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_receives_everything(hass, main):
    entry = await receive(hass, main, name_2="La Casita")
    assert entry.state is ConfigEntryState.LOADED
    assert float(value(hass, entry, "luz_last_invoice", "S1").state) == 50.5
    assert "La Casita" in value(hass, entry, "luz_last_invoice", "S2").name
    assert float(value(hass, entry, "wallet_balance").state) == 33.4
    assert float(value(hass, entry, "solar_net_cost").state) == 5000
    # Solo guarda los PDF de su vivienda, con sus nombres.
    assert saved(main) == ["la_casita/2026/luz/2026-01_F3.pdf"]
    with sqlite3.connect(main.folder / "naturgy_energia.db") as db:
        assert db.execute("SELECT count(*) FROM facturas").fetchone() == (3,)
    # El código no queda a la vista.
    assert main.code not in json.dumps(dict(entry.data))


async def test_only_asks_for_news(hass, main):
    entry = await receive(hass, main)
    main.asked.clear()
    await refresh(hass, entry)
    assert main.asked == ["datos"]
    main.data["facturas"].insert(0, invoice("F4", "S2", "luz", 7, "2026-02-03"))
    main.data["archivos"]["F4"] = "campo/F3.pdf"
    await refresh(hass, entry)
    assert main.asked == ["datos", "datos", "pdf"]
    assert float(value(hass, entry, "luz_last_invoice", "S2").state) == 7
    assert len(saved(main)) == 2


async def test_history_is_never_shortened(hass, main):
    """Aunque el principal se quede sin datos antiguos, aquí se conservan."""
    entry = await receive(hass, main)
    main.data["facturas"] = [invoice("F9", "S2", "luz", 9, "2026-03-03")]
    main.data["viviendas"] = main.data["viviendas"][1:]
    await refresh(hass, entry)
    assert float(value(hass, entry, "luz_last_invoice", "S1").state) == 50.5
    rows = value(hass, entry, "luz_last_invoice", "S2").attributes["facturas"]
    assert [r["importe"] for r in rows] == [9, 5]
    assert len(saved(main)) == 1


async def test_failed_invoice_is_asked_again(hass, main):
    (main.root / "campo/F3.pdf").rename(main.root / "campo/otro.pdf")
    entry = await receive(hass, main)
    assert saved(main) == []
    assert "pdf" in entry.runtime_data.data["problemas"]
    (main.root / "campo/otro.pdf").rename(main.root / "campo/F3.pdf")
    await refresh(hass, entry)
    assert len(saved(main)) == 1
    assert entry.runtime_data.data["problemas"] == {}


async def test_main_server_off(hass, main, freezer):
    """Mantiene los datos, avisa al día y los da por caducados a la semana."""
    entry = await receive(hass, main)
    main.down = link.LinkError("sin conexión")

    def noticed():
        return (DOMAIN, "no_contact") in ir.async_get(hass).issues

    await refresh(hass, entry)
    assert value(hass, entry, "luz_last_invoice", "S2").state == "5"
    assert not noticed()
    freezer.tick(timedelta(days=2))
    await refresh(hass, entry)
    assert value(hass, entry, "luz_last_invoice", "S2").state == "5"
    assert noticed()
    freezer.tick(timedelta(days=6))
    await refresh(hass, entry)
    assert value(hass, entry, "luz_last_invoice", "S2").state == "unavailable"
    main.down = None
    await refresh(hass, entry)
    assert value(hass, entry, "luz_last_invoice", "S2").state == "5"
    assert not noticed()
    # Al reiniciar con el principal apagado, se ven los últimos datos.
    main.down = link.LinkError("sin conexión")
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert value(hass, entry, "luz_last_invoice", "S2").state == "5"


async def test_changed_code_asks_for_the_new_one(hass, main):
    entry = await receive(hass, main)
    main.code = link.new_code()
    await refresh(hass, entry)
    flow = hass.config_entries.flow.async_progress()[0]
    assert flow["context"]["source"] == "reauth"
    configure = hass.config_entries.flow.async_configure
    result = await configure(flow["flow_id"], {"code": "mal"})
    assert result["errors"] == {"code": "invalid_code"}
    result = await configure(flow["flow_id"], {"code": f" {main.code} "})
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data.last_update_success


async def test_options_and_errors(hass, main):
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "receive"})
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "vpn"})
    for error, expected in (
        (link.LinkError("x"), "cannot_connect"),
        (link.LinkNotReadyError("x"), "not_ready"),
        (link.LinkVersionError("x"), "version"),
    ):
        main.down = error
        result = await flow.async_configure(result["flow_id"], {"url": URL_MAIN, "code": main.code})
        assert result["errors"] == {"base": expected}
    main.down = None
    result = await flow.async_configure(result["flow_id"], {"url": "ftp://x", "code": main.code})
    assert result["errors"] == {"url": "invalid_url"}

    entry = await receive(hass, main)
    options = hass.config_entries.options
    menu = await options.async_init(entry.entry_id)
    form = await options.async_configure(menu["flow_id"], {"next_step_id": "homes"})
    await options.async_configure(form["flow_id"], {"homes": ["S1", "S2"], "name_2": "Huerta"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "solar" not in entry.options
    assert saved(main) == ["huerta/2026/luz/2026-01_F3.pdf", "piso/2026/luz/2026-01_F1.pdf"]
    text = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    for private in ("principal.example", main.code, "ES-", "TERUEL", "33.4", "50.5", "Huerta"):
        assert private not in text, private


@pytest.mark.parametrize(("mode", "typed", "stored"), [
    ("cloud", {"url": "abc.ui.nabu.casa"}, "https://abc.ui.nabu.casa"),
    ("domain", {"url": "casa.example/lovelace"}, "https://casa.example"),
    ("domain", {"url": "casa.example", "port": 8443}, "https://casa.example:8443"),
    ("domain", {"url": "https://casa.example:8443", "port": 8443}, "https://casa.example:8443"),
    ("vpn", {"url": "10.0.0.2:8123"}, "http://10.0.0.2:8123"),
])
async def test_each_user_chooses_the_connection(hass, main, mode, typed, stored):
    entry = await receive(hass, main)
    result = await reconfigure(hass, entry, mode)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**typed, "code": main.code}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.data["url"] == stored
    assert entry.options["homes"] == ["S2"]


async def reconfigure(hass, entry, mode):
    flow = hass.config_entries.flow
    result = await flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    assert result["menu_options"] == ["cloud", "domain", "vpn"]
    result = await flow.async_configure(result["flow_id"], {"next_step_id": mode})
    assert result["step_id"] == mode
    return result


def suggested(result):
    return {
        str(k): k.description["suggested_value"]
        for k in result["data_schema"].schema
        if k.description and "suggested_value" in k.description
    }


async def test_warns_without_https(hass, main):
    """Con dominio propio avisa antes de conectar; con Nabu Casa no se admite."""
    entry = await receive(hass, main)
    configure = hass.config_entries.flow.async_configure
    result = await reconfigure(hass, entry, "cloud")
    result = await configure(result["flow_id"], {"url": "http://abc.ui.nabu.casa", "code": main.code})
    assert result["errors"] == {"url": "needs_https"}

    result = await reconfigure(hass, entry, "domain")
    flow_id = result["flow_id"]
    result = await configure(flow_id, {"url": "http://casa.example:80", "port": 8123, "code": main.code})
    assert result["errors"] == {"port": "port_mismatch"}
    main.asked.clear()
    typed = {"url": "http://casa.example", "port": 8123, "code": main.code}
    result = await configure(flow_id, typed)
    assert (result["step_id"], main.asked) == ("insecure", [])
    assert result["description_placeholders"] == {"url": "http://casa.example:8123"}
    # Al volver, no hay que escribir todo otra vez.
    result = await configure(flow_id, {"next_step_id": "domain"})
    assert suggested(result)["url"] == "http://casa.example"
    await configure(flow_id, typed)
    result = await configure(flow_id, {"next_step_id": "insecure_ok"})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.data["url"] == "http://casa.example:8123"
    result = await reconfigure(hass, entry, "domain")
    assert suggested(result)["port"] == 8123


def solar_state(hass, entry):
    cost = value(hass, entry, "solar_net_cost")
    used = cost.attributes["autoconsumo"]
    return float(cost.state), used and hass.states.get(used).state


def has(hass, entry, key):
    return er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{key}")


async def test_payback_follows_the_main_server(hass, main):
    """La amortización llega sola, cambia con el principal y desaparece con él."""
    main.solar = {}
    entry = await receive(hass, main)
    assert not has(hass, entry, "solar_net_cost")

    main.solar = {"solar_cost": 8000, "solar_tax": 1500, "solar_start": "2025-07-01"}
    main.extra = {"autoconsumo": 4120.5}
    await refresh(hass, entry)
    assert solar_state(hass, entry) == (6500, "4120.5")
    assert value(hass, entry, "solar_net_cost").attributes["fecha_inicio"] == "2025-07-01"

    # Una lectura nueva se ve, pero no escribe en el disco.
    with patch.object(entry.runtime_data, "_save") as save:
        main.extra = {"autoconsumo": 4130}
        await refresh(hass, entry)
        assert solar_state(hass, entry) == (6500, "4130")
        # Si el sensor del principal no responde, vale la última.
        main.extra = {"autoconsumo": None}
        await refresh(hass, entry)
        assert solar_state(hass, entry) == (6500, "4130")
    save.assert_not_called()

    main.solar = {**main.solar, "solar_grant": 500, "solar_grant_state": "paid"}
    await refresh(hass, entry)
    assert solar_state(hass, entry) == (6000, "4130")

    # Al reiniciar con el principal apagado, siguen ahí.
    main.down = link.LinkError("sin conexión")
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert solar_state(hass, entry) == (6000, "4130")
    main.down = None

    # Un principal sin sensor de autoconsumo, y después sin placas.
    main.extra = {}
    await refresh(hass, entry)
    assert solar_state(hass, entry) == (6000, None)
    assert not has(hass, entry, "autoconsumo")
    main.solar = {}
    await refresh(hass, entry)
    assert not has(hass, entry, "solar_net_cost")


async def test_live_readings(hass, main):
    """Recibe las del principal y envía las suyas, solo si el principal sabe."""
    entry = await receive(hass, main)
    ask = entry.runtime_data.async_ask_live
    await ask()
    assert "lecturas" not in main.asked
    main.extra = {"lecturas": True}
    main.live = {"ahora": {"solar": 2500, "red": -900}, "periodo": {"exportado": 90, "importado": 30}, "desde": "2026-01-04"}
    await refresh(hass, entry)
    now = value(hass, entry, "energy_now")
    assert (now.state, now.attributes["ahora"]["red"]) == ("2500.0", -900)
    assert float(value(hass, entry, "virtual_battery_kwh").state) == 60
    assert main.received == {}
    # El consumo de esta vivienda solo se mide aquí.
    hass.states.async_set("sensor.casa", "0.4", {"unit_of_measurement": "kW"})
    options = hass.config_entries.options
    menu = await options.async_init(entry.entry_id)
    form = await options.async_configure(menu["flow_id"], {"next_step_id": "energy"})
    groups = dict.fromkeys(("sun", "grid", "battery", "car"), {})
    await options.async_configure(form["flow_id"], {**groups, "house": {"other_power": "sensor.casa"}})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert main.received == {"ahora": {"otra": 400}}
    assert value(hass, entry, "energy_now").attributes["ahora"] == {"solar": 2500, "red": -900, "otra": 400}
    # Si cambia el código, deja de preguntar hasta que se ponga el nuevo.
    main.code = link.new_code()
    await ask()
    main.code = entry.runtime_data._link._code
    main.asked.clear()
    await ask()
    assert main.asked == []
    await refresh(hass, entry)
    assert main.asked == ["datos", "lecturas"]


async def test_own_payback_data(hass, main):
    """Se pueden poner datos distintos aquí, y volver a los del principal."""
    main.extra = {"autoconsumo": 10}
    entry = await receive(hass, main)
    options = hass.config_entries.options

    async def choose(step, expected):
        menu = await options.async_init(entry.entry_id)
        assert menu["menu_options"] == expected
        return await options.async_configure(menu["flow_id"], {"next_step_id": step})

    form = await choose("solar", ["homes", "energy", "solar"])
    assert suggested(form)["solar_cost"] == 5000
    await options.async_configure(form["flow_id"], {"solar_cost": 7000, "solar_grant_state": "none"})
    await hass.async_block_till_done(wait_background_tasks=True)
    main.solar = {"solar_cost": 9000}
    await refresh(hass, entry)
    assert solar_state(hass, entry) == (7000, "10")
    result = await choose("solar_main", ["homes", "energy", "solar", "solar_main"])
    assert result["type"] == "create_entry"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert solar_state(hass, entry) == (9000, "10")
    assert entry.options["homes"] == ["S2"]
    # Guardar el formulario vacío no deja el servidor sin datos.
    form = await choose("solar", ["homes", "energy", "solar"])
    await options.async_configure(form["flow_id"], {"solar_grant_state": "none"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "solar" not in entry.options


async def test_not_together_with_ha_naturgy(hass, main):
    MockConfigEntry(domain="naturgy_energia").add_to_hass(hass)
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "receive"})
    assert result["reason"] == "has_source"


async def sending(hass, tmp_path):
    """Configura el servidor principal y devuelve su código."""
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "send"})
    assert result["reason"] == "no_source"
    source = MockConfigEntry(
        domain="naturgy_energia", unique_id="cuenta",
        options={"solar": {"solar_cost": 5000, "solar_self": "sensor.x"}},
        data={"username": "12345678Z", "password": "secreta"},
    )
    source.add_to_hass(hass)
    source.mock_state(hass, ConfigEntryState.LOADED)
    source.runtime_data = SimpleNamespace(data=copy.deepcopy(SOURCE))
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "send"})
    shown = result["description_placeholders"]
    assert shown["homes"] == "Piso, Campo"
    result = await flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    return source, result["result"], shown["code"]


async def test_real_conversation(hass, tmp_path, hass_client_no_auth):
    """Con el servidor web de verdad: quién puede preguntar y qué se entrega."""
    assert await async_setup_component(hass, "http", {})
    source, entry, code = await sending(hass, tmp_path)
    assert code not in json.dumps(dict(entry.data))
    folder = tmp_path / "naturgy_facturas/campo"
    folder.mkdir(parents=True)
    (folder / "F3.pdf").write_bytes(PDF)
    web = await hass_client_no_auth()

    def client(key=code):
        result = link.LinkClient(hass, URL_MAIN, key, True)
        result._session = web
        result._url = URL(link.LINK_PATH)
        return result

    with patch.object(hass.config, "path", lambda *p: str(tmp_path.joinpath(*p))):
        answer = await client().async_ask("datos")
        text = json.dumps(answer)
        assert answer["datos"]["facturas"][0]["amount"] == 50.5
        assert answer["datos"]["solar"] == {"solar_cost": 5000}
        assert "12345678Z" not in text and "secreta" not in text
        again = await client().async_ask("datos", huella=answer["huella"])
        assert again == {"igual": True, "autoconsumo": None, "n": again["n"]}
        # La lectura viaja sin reenviar el resto.
        hass.states.async_set("sensor.x", "4120500", {"unit_of_measurement": "Wh"})
        again = await client().async_ask("datos", huella=answer["huella"])
        assert again == {"igual": True, "autoconsumo": 4120.5, "n": again["n"]}
        assert "sensor.x" not in text
        assert len((await client().async_ask("pdf", id="F3"))["pdf"]) > 10
        assert (await client().async_ask("pdf", id="../secrets.yaml"))["pdf"] is None
        # Lo que viaja no se puede leer sin el código.
        raw = await web.post(link.LINK_PATH, data=link.seal(code, {"v": 1, "n": "a", "pedir": "datos"}))
        assert b"Piso" not in await raw.read()
        with pytest.raises(link.LinkCodeError):
            await client(link.new_code()).async_ask("datos")
        assert (await web.post(link.LINK_PATH, data=b"x" * 20000)).status == 413
        assert (await web.get(link.LINK_PATH)).status == 405
        other = await web.post(link.LINK_PATH, data=link.seal(code, {"v": 99, "n": "a", "pedir": "datos"}))
        assert other.status == 409
        sent = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_last_sent")
        assert dt_util.parse_datetime(hass.states.get(sent).state)
        source.runtime_data.data = None
        with pytest.raises(link.LinkNotReadyError):
            await client().async_ask("datos")

    # Las lecturas en directo van en los dos sentidos.
    reader = EnergyReader(hass, MockConfigEntry(options={"energy": {"solar_power": "sensor.sol"}}), None)
    hass.states.async_set("sensor.sol", "900", {"unit_of_measurement": "W"})
    source.runtime_data = SimpleNamespace(data=copy.deepcopy(SOURCE), energy=reader)
    assert (await client().async_ask("datos", huella=answer["huella"]))["lecturas"] is True
    got = await client().async_ask("lecturas", lecturas={"ahora": {"otra": 350, "malo": "x"}})
    assert got["lecturas"] == {"ahora": {"solar": 900}}
    assert reader.reading["ahora"] == {"solar": 900, "otra": 350}

    # Un código nuevo invalida el anterior.
    source.runtime_data.data = copy.deepcopy(SOURCE)
    options = await hass.config_entries.options.async_init(entry.entry_id)
    assert options["description_placeholders"]["code"] == code
    options = await hass.config_entries.options.async_configure(options["flow_id"], {"new_code": True})
    new = options["description_placeholders"]["code"]
    assert new != code
    await hass.config_entries.options.async_configure(options["flow_id"], {"new_code": False})
    await hass.async_block_till_done()
    with pytest.raises(link.LinkCodeError):
        await client().async_ask("datos")
    assert "datos" in await client(new).async_ask("datos")
    text = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    assert new not in text and "ES-" not in text
    await hass.config_entries.async_remove(entry.entry_id)
    with pytest.raises(link.LinkNotReadyError):
        await client(new).async_ask("datos")


async def test_replayed_answer_is_refused(hass, aioclient_mock):
    code = link.new_code()
    aioclient_mock.post(
        URL_MAIN + link.LINK_PATH, content=link.seal(code, {"n": "antigua", "datos": {}}),
        headers={link.HEADER: "ok"},
    )
    client = link.LinkClient(hass, URL_MAIN, code, True)
    with patch.object(link, "unseal", link.unseal), pytest.raises(link.LinkError):
        await client.async_ask("datos")
    aioclient_mock.clear_requests()
    aioclient_mock.post(URL_MAIN + link.LINK_PATH, exc=aiohttp.ClientConnectionError())
    with pytest.raises(link.LinkError, match="sin conexión"):
        await client.async_ask("datos")


@pytest.mark.parametrize(("text", "expected"), [
    ("10.0.0.2:8123", "http://10.0.0.2:8123"),
    (" https://casa.example/lovelace/0 ", "https://casa.example"),
    ("https://casa.example:443/", "https://casa.example"),
])
def test_addresses(text, expected):
    assert link.clean_url(text) == expected


def test_translations_match():
    def keys(node):
        return {k: keys(v) for k, v in node.items()} if isinstance(node, dict) else None

    files = ("strings.json", "translations/en.json", "translations/es.json")
    strings, en, es = (json.loads((COMPONENT / f).read_text("utf8")) for f in files)
    assert strings == en
    assert keys(strings) == keys(es)
