<p align="center">
  <a href="README.md"><img src="custom_components/naturgy_red/brand/logo@2x.png" alt="Ha-Naturgy Red" width="420"></a>
</p>

# 📘 Guía de Ha-Naturgy Red

Los sensores, la tarjeta y los cálculos son los de Ha-Naturgy: se explican en [su guía](https://github.com/DIAZGZA/Ha-Naturgy/blob/main/DOCS.md). Aquí está solo lo propio del enlace.

## 🔄 Cuándo se actualiza

| Servidor | A quién pregunta | Cada cuánto |
|---|---|---|
| **Principal** | A Naturgy | Lo que elijas en Ha-Naturgy: una vez al mes por defecto |
| **Segundo** | Al principal | Cada hora. Si no hay nada nuevo, la respuesta ocupa unos bytes |

El botón ⟳ del segundo servidor pregunta al **principal**, no a Naturgy. Para leer Naturgy de nuevo, usa el botón del principal.

## 📡 Qué se envía

- **Sí:** viviendas con su dirección y CUPS, facturas, consumo, monedero, movimientos, datos de las placas, la lectura del sensor de autoconsumo, las lecturas de la pestaña Solar y los PDF guardados en el principal.
- **No:** la contraseña ni el DNI con el que entras. El PDF de una factura sí puede llevar el DNI impreso.

Cada servidor puede poner sus propios nombres a las viviendas. Se usan en el panel y en las carpetas.

## ⚙️ Configurar

| Servidor | Qué puedes hacer |
|---|---|
| **Principal** | Ver el código de enlace o crear uno nuevo |
| **Segundo** | Elegir viviendas y nombres, y poner datos de amortización propios si quieres que sean distintos |

Para cambiar el tipo de conexión o la dirección del principal, en el segundo: **Naturgy Red → ⋮ → Reconfigurar**.

## 📈 Amortización

Se rellena **una sola vez, en el principal**: **Ha-Naturgy → Configurar → Amortización de las placas**. El segundo recibe el coste, la fecha, las ayudas, la deducción, el IBI y la lectura del sensor de autoconsumo.

- Los cambios llegan en la siguiente consulta, en una hora como mucho, o al pulsar ⟳ en el segundo.
- La lectura aparece en el segundo como «Autoconsumo del servidor principal».
- Para usar otros datos en el segundo: **Naturgy Red → Configurar → Amortización: poner datos propios**. Para volver, elige **usar los datos del servidor principal**.
- Para recibir el autoconsumo, los dos servidores necesitan la versión 0.3.0 o posterior.

Si configuraste el segundo con una versión anterior, sigue usando los datos que pusiste entonces. Elige **usar los datos del servidor principal** para que se actualicen solos.

## ⚡ Solar, en directo

Elige los sensores del inversor en el servidor que los tenga: en el principal, en **Ha-Naturgy → Configurar**; en el segundo, en **Naturgy Red → Configurar**. La opción se llama **Energía solar en directo** en los dos.

- Los dos servidores se intercambian las lecturas cada 30 segundos. Si un dato está en los dos, cada uno usa el suyo.
- Solo viajan números y el estado del cargador, cifrados con el código de enlace. Los nombres de tus sensores no se envían.
- Si se corta la conexión, lo que venía en directo del otro servidor desaparece a los 5 minutos.
- El principal necesita Ha-Naturgy 0.5.0 o posterior, y los dos, Naturgy Red 0.4.0 o posterior. Tras actualizar o elegir sensores en el principal, pulsa ⟳ en el segundo o espera una hora.

Los cálculos se explican en la [guía de Ha-Naturgy](https://github.com/DIAZGZA/Ha-Naturgy/blob/main/DOCS.md#-solar).

## 🌐 Tipos de conexión

| Conexión | Detalles |
|---|---|
| ☁️ **Nabu Casa** | La dirección está en el principal, en **Ajustes → Home Assistant Cloud → Control remoto** |
| 🌐 **Dominio propio** | Puedes indicar el **puerto**. Vacío, se usa el 443 con HTTPS. Si la dirección empieza por `http://`, muestra una advertencia y tú decides si seguir. Si hay un acceso previo (Cloudflare Access, Authelia…), excluye la ruta `/api/naturgy_red/enviar`. La ruta solo responde a quien tiene el código |
| 🔐 **VPN o la misma red** | Admite HTTP, porque los datos ya van cifrados con el código de enlace |

Si usas un certificado propio, desactiva **Comprobar el certificado**.

## 🔌 Si se pierde la conexión

| Tiempo sin contacto | Qué pasa en el segundo |
|---|---|
| Menos de un día | Mantiene los últimos datos y reintenta cada 10 minutos |
| Más de un día | Avisa en **Ajustes → Reparaciones** |
| Más de 7 días | Los sensores pasan a «no disponible». Las facturas y el histórico siguen guardados |

Al recuperar el contacto se pone al día solo.

## 💾 Dónde se guarda

En cada servidor, en `/config/naturgy_facturas/`: los PDF de las viviendas elegidas y la base de datos `naturgy_energia.db`. Lo que deje de enviar el principal **se conserva**.

El segundo servidor también avisa en **Reparaciones** si sus copias de seguridad están apagadas, sin cifrar o solo en el propio servidor.

> Tener los datos en dos casas protege frente a un disco roto, pero cada servidor debe tener además su copia de seguridad.

## 🔔 Aviso de fin de contrato

Créalo solo en el **principal**, con el plano de Ha-Naturgy.

## 🛠️ Problemas frecuentes

| Qué ves | Qué hacer |
|---|---|
| **«Naturgy ha bloqueado la petición. Espera una hora antes de repetir»** | Sale en Ha-Naturgy cuando dos servidores usan la misma cuenta. Elimina Ha-Naturgy del segundo, pon ahí Naturgy Red en modo **Recibir** y espera una hora |
| **No hay conexión con el servidor principal** | Abre esa dirección desde la otra casa. Si no carga, falla la VPN, Nabu Casa o el dominio. Usa `https://` si tu dirección lo lleva |
| **El servidor responde, pero todavía no envía datos** | En el principal, añade Naturgy Red en modo **Enviar** y espera a que Ha-Naturgy tenga datos |
| **El código de enlace no es correcto** | Cópialo entero en **Naturgy Red → Configurar** del principal |
| **En el segundo no sale la amortización** | Rellénala en el principal y pulsa ⟳ en el segundo. Si pone «Falta elegir el sensor», elige el de autoconsumo en el principal y actualiza Naturgy Red en los dos |
| **Faltan los PDF en el segundo** | Marca esa vivienda en **Ha-Naturgy → Configurar → Viviendas** del principal. Llegan cuando el principal los descargue |
| **Tu dominio pide otra contraseña antes de Home Assistant** | Un acceso de ese tipo bloquea el enlace. Excluye la ruta `/api/naturgy_red/enviar` o usa la VPN |
| **El principal ha bloqueado la dirección del segundo** | Pasa con muchos intentos fallidos si usas `ip_ban_enabled`. Bórrala de `ip_bans.yaml` y reinicia |

## 🧩 Para desarrolladores

Los cálculos, la base de datos, los sensores y la tarjeta se copian de Ha-Naturgy:

```bash
python herramientas/copiar_comunes.py ../Ha-Naturgy
```
