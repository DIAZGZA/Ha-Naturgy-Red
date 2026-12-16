<p align="center">
  <img src="custom_components/naturgy_red/brand/logo@2x.png" alt="Ha-Naturgy Red" width="520">
</p>

<h1 align="center">🔗 Ha-Naturgy Red</h1>

<p align="center">
  Un solo Home Assistant se conecta a Naturgy y comparte los datos con el de tu otra vivienda.
</p>

> [!WARNING]
> **Proyecto no oficial, sin relación con Naturgy.** La marca Naturgy pertenece a su propietario.

Complementa a [Ha-Naturgy](https://github.com/DIAZGZA/Ha-Naturgy), que no cambia. Si solo tienes un Home Assistant, no necesitas este repositorio.

```text
              🏠 Servidor principal                      🏡 Segundo servidor
Naturgy ◄──── Ha-Naturgy + Ha-Naturgy Red  ◄──────────── Ha-Naturgy Red
              (modo Enviar)                 cifrado      (modo Recibir)
```

![Tarjeta en el segundo servidor, con datos inventados](docs/tarjeta.png)

## 🤔 Para qué sirve

Si pones Ha-Naturgy en dos Home Assistant con **el mismo usuario y contraseña** del Área de Clientes, los dos consultan `api.naturgy.com` y el segundo puede recibir este error:

> **Naturgy ha bloqueado la petición. Espera una hora antes de repetir**

Con este repositorio **solo se conecta uno**. El otro recibe los datos de él, así que no se satura Naturgy y se evita ese bloqueo.

## ✅ Qué consigues

- **Una sola conexión a Naturgy.** El segundo servidor no conoce tu DNI ni tu contraseña.
- **Los mismos datos en las dos casas:** sensores, tarjeta, contratos y monedero.
- **La amortización, sin repetir nada:** coste, ayudas, IBI y autoconsumo se ponen una vez en el principal.
- **La energía solar en directo** en las dos casas: cada servidor aporta los sensores que tiene y los dos lo ven todo.
- **Las facturas en PDF** de las viviendas que elijas en cada servidor.
- **Otra copia del histórico** en la otra casa, en su propia base de datos.

## 🧰 Qué necesitas

- Home Assistant 2026.10 o posterior en los dos servidores.
- [Ha-Naturgy](https://github.com/DIAZGZA/Ha-Naturgy) 0.3.0 o posterior funcionando, **solo en el principal**.
- Que el segundo servidor pueda llegar al principal. **Tú eliges cómo** al configurarlo:

| Conexión | Dirección que se pone | Qué necesita el principal |
|---|---|---|
| ☁️ **Nabu Casa** | `https://abcdef.ui.nabu.casa` | Suscripción a Home Assistant Cloud con el control remoto activado |
| 🌐 **Dominio propio** | `https://casa.ejemplo.com` y el **puerto**, si no es el 443 | Dominio que abra tu Home Assistant, mejor con HTTPS |
| 🔐 **VPN o la misma red** | `http://10.0.0.2:8123` | WireGuard, Tailscale u otra VPN entre las dos casas |

¿No tienes ninguna? Prepárala **antes** de configurar el segundo servidor. La más sencilla es Nabu Casa, y la VPN es gratis.

> [!CAUTION]
> **No abras el puerto 8123 en el router sin HTTPS.** Los datos de Naturgy irían cifrados igualmente, pero tu usuario y tu contraseña de Home Assistant viajarían a la vista. Si tu dominio no usa HTTPS, la integración te lo advierte antes de conectar.

## 🚀 Instalación

| Repositorio | 🏠 Principal | 🏡 Segundo | Abrir en HACS |
|---|:---:|:---:|---|
| **Ha-Naturgy** | ✅ | ❌ **No** | <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=DIAZGZA&repository=Ha-Naturgy&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Abrir Ha-Naturgy en HACS"></a> |
| **Ha-Naturgy Red** | ✅ | ✅ | <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=DIAZGZA&repository=Ha-Naturgy-Red&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Abrir Ha-Naturgy Red en HACS"></a> |

Los botones abren el Home Assistant que tengas guardado en [My Home Assistant](https://my.home-assistant.io). Comprueba que sea el correcto antes de descargar. Si no, en **HACS → ⋮ → Repositorios personalizados**, añade la dirección del repositorio como **Integración**.

### 1️⃣ En el principal

1. Con **Ha-Naturgy** ya funcionando, entra en **Configurar → Viviendas** y marca **todas las viviendas**. Solo se envían los PDF guardados en este servidor.
2. Si tienes placas, rellena **Configurar → Amortización de las placas**. Solo se hace aquí.
3. Descarga **Ha-Naturgy Red** desde HACS y reinicia.
4. Añade **Naturgy Red** y elige **Enviar**.
5. Copia el **código de enlace** y la **dirección**, y pulsa **Enviar**.

<a href="https://my.home-assistant.io/redirect/config_flow_start/?domain=naturgy_red"><img src="https://my.home-assistant.io/badges/config_flow_start.svg" alt="Añadir Naturgy Red"></a>

### 2️⃣ En el segundo

1. Si tenía Ha-Naturgy, elimina esa integración. Sus facturas y su histórico se conservan.
2. Descarga **solo Ha-Naturgy Red** desde HACS y reinicia.
3. Añade **Naturgy Red**, elige **Recibir** y después tu conexión: **Nabu Casa**, **dominio propio** o **VPN**.
4. Pega la dirección y el código (con dominio propio, también el puerto si es distinto), marca su vivienda y ponle nombre.
5. En tu panel, **Editar → Añadir tarjeta → Ha-Naturgy Red**.

<a href="https://my.home-assistant.io/redirect/config_flow_start/?domain=naturgy_red"><img src="https://my.home-assistant.io/badges/config_flow_start.svg" alt="Añadir Naturgy Red"></a>

Los datos de **amortización** llegan solos del principal, también cuando los cambies.

## 🎴 La tarjeta en todo el ancho

**¿Sale en media página?** En una vista de secciones, la tarjeta solo ocupa una columna. Para que use todo el ancho, pon el **tipo de vista** en **Panel (una sola tarjeta)**. En YAML:

```yaml
views:
  - type: panel
    title: Naturgy
    path: naturgy
    cards:
      - type: custom:ha-naturgy-red-card
```

## 🔒 Seguridad

- Todo viaja **cifrado con el código de enlace**, también si la conexión es HTTP.
- Sin el código no se entrega nada. Los intentos fallidos quedan en el registro de Home Assistant.
- El código da acceso a **todos** tus datos de Naturgy. No lo compartas ni lo publiques.
- Si crees que alguien lo ha visto, crea otro en **Naturgy Red → Configurar**. El anterior deja de valer.

## 📚 Más información

- 📘 [**Guía completa**](DOCS.md)
- 📝 [**Historial de cambios**](CHANGELOG.md)

## ⚖️ Licencia

[MIT](LICENSE). La marca Naturgy no está incluida: pertenece a su propietario.
