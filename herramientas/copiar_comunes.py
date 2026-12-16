"""Copia de Ha-Naturgy las piezas comunes: cálculos, sensores, base de datos y tarjeta.

Uso: python herramientas/copiar_comunes.py ../Ha-Naturgy
"""

from pathlib import Path
import sys

ORIGIN = Path(sys.argv[1]) / "custom_components/naturgy_energia"
TARGET = Path(__file__).parents[1] / "custom_components/naturgy_red"
FILES = {
    "archive.py": "archive.py",
    "button.py": "refresh_button.py",
    "energy.py": "energy.py",
    "secret.py": "secret.py",
    "sensor.py": "home_sensor.py",
    "solar.py": "solar.py",
    "stats.py": "stats.py",
    "www/ha-naturgy-card.js": "www/ha-naturgy-red-card.js",
}
CARD = (
    ('"naturgy_energia"', '"naturgy_red"'),
    ("HaNaturgyCard", "HaNaturgyRedCard"),
    ("ha-naturgy-card", "ha-naturgy-red-card"),
    ('name: "Ha-Naturgy"', 'name: "Ha-Naturgy Red"'),
    ("github.com/DIAZGZA/Ha-Naturgy", "github.com/DIAZGZA/Ha-Naturgy-Red"),
    ("Tarjeta de Ha-Naturgy.", "Tarjeta de Ha-Naturgy Red."),
    (
        "Añade la integración Naturgy Energía en Dispositivos y servicios.",
        "Añade la integración Naturgy Red en Dispositivos y servicios.",
    ),
    (
        "indica el coste de las placas en Dispositivos y servicios → Naturgy → Configurar.",
        "indica el coste de las placas en el servidor principal, en Naturgy → Configurar.",
    ),
    (
        "elige los sensores de tu inversor en Dispositivos y servicios → Naturgy → Configurar",
        "elige los sensores de tu inversor, en este servidor o en el principal, en Naturgy → Configurar",
    ),
    (
        "Leyendo tus datos de Naturgy. La primera vez tarda un par de minutos.",
        "Recibiendo los datos del servidor principal. La primera vez tarda un par de minutos.",
    ),
)

# El segundo servidor tiene su propio sensor del coste: solar_sensor.py.
SENSORS = (
    ("from .solar import solar_sensors\n", ""),
    (
        "        [*(NaturgySensor(coordinator, d) for d in ACCOUNT_SENSORS), *solar_sensors(entry)]\n",
        "        [NaturgySensor(coordinator, d) for d in ACCOUNT_SENSORS]\n",
    ),
)
CHANGES = {"www/ha-naturgy-card.js": CARD, "sensor.py": SENSORS}

for source, target in FILES.items():
    text = (ORIGIN / source).read_text("utf8")
    for old, new in CHANGES.get(source, ()):
        assert old in text, old
        text = text.replace(old, new)
    (TARGET / target).write_text(text, "utf8", newline="\n")
