"""Conversación cifrada entre los dos servidores.

Pregunta y respuesta van cifradas con el código de enlace, también si la conexión es
HTTP. Quien no tiene el código no puede preguntar ni leer lo que se envía.
"""

from __future__ import annotations

import json
import secrets
from typing import Any
import zlib

import aiohttp
from cryptography.fernet import Fernet, InvalidToken
from yarl import URL

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import LINK_PATH, PROTOCOL

# Marca las respuestas propias, para no confundirlas con las de un proxy intermedio.
HEADER = "X-Naturgy-Red"
MAX_ANSWER = 64 * 1024 * 1024
TIMEOUT = aiohttp.ClientTimeout(total=120, connect=15)


class LinkError(Exception):
    """No se ha podido hablar con el servidor principal."""


class LinkCodeError(LinkError):
    """El código de enlace no es el del servidor principal."""


class LinkNotReadyError(LinkError):
    """El servidor responde, pero no está enviando datos."""


class LinkVersionError(LinkError):
    """Los dos servidores tienen versiones que no se entienden."""


class PortMismatchError(ValueError):
    """La dirección ya lleva un puerto distinto del indicado."""


def new_code() -> str:
    """Código de enlace nuevo, imposible de adivinar."""
    return Fernet.generate_key().decode()


def valid_code(code: str) -> bool:
    """Si tiene la forma de un código de enlace."""
    try:
        Fernet(code)
    except ValueError:
        return False
    return True


def seal(code: str, message: dict[str, Any]) -> bytes:
    """Comprime y cifra."""
    text = json.dumps(message, ensure_ascii=False).encode()
    return Fernet(code).encrypt(zlib.compress(text))


def unseal(code: str, content: bytes) -> dict[str, Any]:
    """Descifra lo que envía el otro servidor."""
    try:
        return json.loads(zlib.decompress(Fernet(code).decrypt(content)))
    except (InvalidToken, zlib.error, ValueError) as err:
        raise LinkCodeError("el código de enlace no coincide") from err


def clean_url(text: str, scheme: str = "http", port: int | None = None) -> str:
    """Dirección del servidor, sin la página que se haya podido copiar detrás."""
    text = text.strip()
    url = URL(text if "://" in text else f"{scheme}://{text}")
    if url.scheme not in ("http", "https") or not url.host:
        raise ValueError(text)
    if port:
        if url.explicit_port not in (None, port):
            raise PortMismatchError(text)
        url = url.with_port(port)
    return str(url.origin())


class LinkClient:
    """Pregunta al servidor principal."""

    def __init__(self, hass: HomeAssistant, url: str, code: str, verify_ssl: bool) -> None:
        """Prepara la conexión."""
        self._hass = hass
        self._session = async_get_clientsession(hass, verify_ssl)
        self._url = URL(url).with_path(LINK_PATH)
        self._code = code

    async def async_ask(self, request: str, **details: Any) -> dict[str, Any]:
        """Envía una pregunta y devuelve la respuesta ya comprobada."""
        nonce = secrets.token_hex(16)
        question = {"v": PROTOCOL, "n": nonce, "pedir": request, **details}
        run = self._hass.async_add_executor_job
        try:
            async with self._session.post(
                self._url,
                data=await run(seal, self._code, question),
                headers={"Content-Type": "application/octet-stream"},
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as response:
                mark = response.headers.get(HEADER)
                if mark == "codigo":
                    raise LinkCodeError("el servidor principal no acepta el código")
                if mark == "version":
                    raise LinkVersionError("actualiza Naturgy Red en los dos servidores")
                if mark == "espera" or response.status == 404:
                    raise LinkNotReadyError("el servidor principal no está enviando datos")
                if response.status != 200 or mark != "ok":
                    raise LinkError(f"respuesta inesperada ({response.status})")
                content = bytearray()
                async for chunk in response.content.iter_chunked(2**16):
                    content += chunk
                    if len(content) > MAX_ANSWER:
                        raise LinkError("respuesta demasiado grande")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise LinkError(f"sin conexión ({type(err).__name__})") from err
        answer = await run(unseal, self._code, bytes(content))
        # Evita que alguien repita una respuesta antigua capturada en la red.
        if answer.get("n") != nonce:
            raise LinkError("la respuesta no corresponde a la pregunta")
        return answer
