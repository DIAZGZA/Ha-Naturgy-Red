# Historial de cambios

## 0.4.1 · 16/12/2026

- **Corregido:** si el cargador da su estado como un número, la pestaña Solar ya no dice «Conectado» sin saberlo.

## 0.4.0 · 16/12/2026

- **Nuevo:** pestaña **Solar**, igual que en el principal. Las lecturas se intercambian cada 30 segundos, cifradas.
- **Nuevo:** en **Configurar → Energía solar en directo** puedes elegir los sensores de este servidor, como el consumo de su vivienda. También se ven en el principal.

Necesita Ha-Naturgy 0.5.0 y Naturgy Red 0.4.0 en el principal.

## 0.3.1 · 16/12/2026

- **Corregido:** en el móvil o con la tarjeta estrecha, la pestaña **Amortización** quedaba escondida. Ahora las pestañas que no caben pasan a otra línea.
- **Documentación:** cómo mostrar la tarjeta en todo el ancho de la página.

## 0.3.0 · 16/12/2026

- **Nuevo:** el segundo servidor recibe del principal todos los datos de amortización y se mantienen al día. Ya no se preguntan al configurarlo.
- **Nuevo:** también llega la lectura del sensor de autoconsumo, aunque ese sensor solo exista en el principal.
- **Nuevo:** en **Configurar** puedes poner datos propios en el segundo, o volver a los del principal.
- **Documentación:** botones para abrir los dos repositorios en HACS.

Actualiza los dos servidores. Si ya tenías configurado el segundo, elige **Configurar → Amortización: usar los datos del servidor principal**.

## 0.2.2 · 16/12/2026

- **Nuevo:** licencia MIT.
- **Nuevo:** comprobaciones automáticas de HACS y de Home Assistant.
- **Cambio:** la integración indica su país (España) y su categoría (energía).

## 0.2.1 · 16/12/2026

- **Cambio:** icono y logotipo propios, en lugar de los de Naturgy.

## 0.2.0 · 16/12/2026

- **Nuevo:** al configurar el segundo servidor eliges la conexión: Nabu Casa, dominio propio o VPN. Se puede cambiar después con **Reconfigurar**.
- **Nuevo:** con dominio propio se puede elegir el puerto.
- **Nuevo:** advertencia antes de conectar si el dominio no usa HTTPS.
- **Documentación:** por qué hace falta un solo servidor conectado a Naturgy.

## 0.1.0 · 16/12/2026

- Primera versión: un Home Assistant consulta Naturgy y el de la otra vivienda recibe los datos y las facturas, cifrados con un código de enlace.
