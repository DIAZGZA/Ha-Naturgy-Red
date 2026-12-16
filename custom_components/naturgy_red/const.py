"""Constantes de Naturgy Red."""

from datetime import timedelta

DOMAIN = "naturgy_red"
# Integración del servidor principal de la que salen los datos.
SOURCE_DOMAIN = "naturgy_energia"

CONF_ROLE = "role"
ROLE_SEND = "send"
ROLE_RECEIVE = "receive"
# Cómo llega el segundo servidor al principal.
MODE_CLOUD, MODE_DOMAIN, MODE_VPN = MODES = ("cloud", "domain", "vpn")
# Cuenta de Ha-Naturgy que se envía.
CONF_SOURCE = "source"
CONF_CODE = "code"
CONF_NEW_CODE = "new_code"

# Viviendas cuyas facturas se guardan aquí y sus nombres: {vivienda: nombre}.
CONF_HOMES = "homes"
CONF_NAMES = "names"
MAX_NAMES = 6

LINK_PATH = f"/api/{DOMAIN}/enviar"
# Cambia si los dos servidores dejan de entenderse entre sí.
PROTOCOL = 1

# Lectura en kWh del sensor de autoconsumo del principal.
MAIN_SELF = "autoconsumo"

PDF_FOLDER = "naturgy_facturas"
DATABASE = "naturgy_energia.db"

# Preguntar es barato: si no hay nada nuevo, la respuesta ocupa unos bytes.
UPDATE_INTERVAL = timedelta(hours=1)
RETRY_INTERVAL = timedelta(minutes=10)
# Lecturas en directo de las placas, en los dos sentidos.
LIVE_INTERVAL = timedelta(seconds=30)
LIVE = "lecturas"
# Sin contacto con el principal: primero avisa, y después los datos caducan.
NOTICE_AFTER = timedelta(days=1)
MAX_SILENCE = timedelta(days=7)

STORAGE_VERSION = 1

FAMILIES = ("luz", "gas")
