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
    ("Dispositivos y servicios → Naturgy → Configurar", "Dispositivos y servicios → Naturgy Red → Configurar"),
    (
        "Leyendo tus datos de Naturgy. La primera vez tarda un par de minutos.",
        "Recibiendo los datos del servidor principal. La primera vez tarda un par de minutos.",
    ),
)

for source, target in FILES.items():
    text = (ORIGIN / source).read_text("utf8")
    if source.endswith(".js"):
        for old, new in CARD:
            assert old in text, old
            text = text.replace(old, new)
    (TARGET / target).write_text(text, "utf8", newline="\n")
