<p align="center">
  <img src="custom_components/naturgy_red/brand/logo@2x.png" alt="Ha-Naturgy Red" width="520">
</p>

<h1 align="center">🔗 Ha-Naturgy Red</h1>

<p align="center">
  Un solo Home Assistant se conecta a Naturgy y comparte los datos con el de tu otra vivienda.
</p>

> [!WARNING]
> **Proyecto no oficial, sin relación con Naturgy.** El nombre y el logotipo pertenecen a su propietario.

Complementa a [Ha-Naturgy](https://github.com/DIAZGZA/Ha-Naturgy), que no cambia. Si solo tienes un Home Assistant, no necesitas este repositorio.

```text
              🏠 Servidor principal                      🏡 Segundo servidor
Naturgy ◄──── Ha-Naturgy + Ha-Naturgy Red  ◄──────────── Ha-Naturgy Red
              (modo Enviar)                 cifrado      (modo Recibir)
```

![Tarjeta en el segundo servidor, con datos inventados](docs/tarjeta.png)

## ✅ Qué consigues

- **Una sola conexión a Naturgy.** El segundo servidor no conoce tu DNI ni tu contraseña.
- **Los mismos datos en las dos casas:** sensores, tarjeta, contratos, monedero y amortización.
- **Las facturas en PDF** de las viviendas que elijas en cada servidor.
- **Otra copia del histórico** en la otra casa, en su propia base de datos.

## 🧰 Qué necesitas

- Home Assistant 2026.10 o posterior en los dos servidores.
- [Ha-Naturgy](https://github.com/DIAZGZA/Ha-Naturgy) 0.3.0 o posterior funcionando, **solo en el principal**.
- Que el segundo servidor pueda llegar al principal: **Nabu Casa**, una **VPN** o tu propio dominio. No abras el puerto 8123 en el router sin HTTPS.

## 🚀 Instalación

### 1️⃣ En los dos servidores

En **HACS → ⋮ → Repositorios personalizados**, añade `https://github.com/DIAZGZA/Ha-Naturgy-Red` como **Integración**. Descárgalo y reinicia.

### 2️⃣ En el principal

1. En **Ha-Naturgy → Configurar → Viviendas**, marca **las dos viviendas**. Solo se envían los PDF guardados en este servidor.
2. En **Ajustes → Dispositivos y servicios → Añadir integración → Naturgy Red**, elige **Enviar**.
3. Copia el **código de enlace** y la **dirección**, y pulsa **Enviar**.

### 3️⃣ En el segundo

1. Si tenía Ha-Naturgy, elimina esa integración. Sus facturas y su histórico se conservan.
2. Añade **Naturgy Red** y elige **Recibir**.
3. Pega la dirección y el código, marca su vivienda y ponle nombre.
4. En tu panel, **Editar → Añadir tarjeta → Ha-Naturgy Red**.

## 🔒 Seguridad

- Todo viaja **cifrado con el código de enlace**, también si la conexión es HTTP.
- Sin el código no se entrega nada. Los intentos fallidos quedan en el registro de Home Assistant.
- El código da acceso a **todos** tus datos de Naturgy. No lo compartas ni lo publiques.
- Si crees que alguien lo ha visto, crea otro en **Naturgy Red → Configurar**. El anterior deja de valer.

## 📚 Más información

- 📘 [**Guía completa**](DOCS.md)
- 📝 [**Historial de cambios**](CHANGELOG.md)
