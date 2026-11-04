# Servidor de sincronización de CursorPace

<p align="center">
  <img src="../app/static/cursor_pace.png" alt="CursorPace Sync Server" width="150">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <a href="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml"><img alt="Release workflow" src="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml/badge.svg"></a>
</p>

Un servidor ligero que permite que varias instancias de escritorio de [CursorPace](https://github.com/wsj-br/CursorPace) compartan un conjunto de datos de uso canónico. Cada máquina envía sus muestras de uso y los límites del ciclo de facturación, y recupera el estado fusionado.

<small id="lang-list">[English](../README.md) · [Português (Brasil)](./README.pt-BR.md) · [Deutsch](./README.de.md) · [Español](./README.es.md) · [Français](./README.fr.md) · [हिन्दी](./README.hi.md) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [简体中文](./README.zh-Hans.md) · [繁體中文](./README.zh-Hant.md)</small>

## Contenido

- [Características](#features)
- [Inicio rápido](#quick-start)
- [Configuración](#configuration)
- [Conexión de aplicaciones CursorPace](#connecting-cursorpace-apps)
- [Actualización](#upgrading)
- [Resumen de la API](#api-summary)
- [Copia de seguridad y restauración](#backup-and-restore)
- [Desarrollo](#development)
- [Licencia](#license)

## Características

- Un conjunto de datos compartido por servidor; las muestras de todas las máquinas se fusionan.
- Tokens de portador por máquina, emitidos y revocados desde la interfaz de usuario web de administración.
- Interfaz de usuario de administración para dispositivos, datos y copias de seguridad, con un selector de idioma.
- Importación y exportación del archivo zip de copia de seguridad de la aplicación CursorPace y una instantánea completa del servidor.
- Contenedor Docker único, almacenamiento SQLite, sin servicios externos.

El servidor nunca se comunica con Cursor. Los clientes de escritorio obtienen el uso por sí mismos y replican solo las muestras y los límites/historial del ciclo.

> **Nota de seguridad:** el servidor utiliza HTTP sin cifrar y está diseñado para una LAN de confianza. TLS está fuera del alcance; colóquelo detrás de su propio proxy inverso si lo necesita.

## Inicio rápido

Requisitos: Docker con el complemento Compose.

La imagen publicada es `ghcr.io/wsj-br/cursorpace-syncserver` (etiquetas de versión más `latest`). `production.yml` lo ejecuta sin una compilación local, mantiene la base de datos SQLite y la clave de sesión en un volumen `/data` con nombre, y reinicia el contenedor después de un reinicio del host o de Docker.

1. En el directorio de despliegue en el servidor, descargue el archivo Compose:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/wsj-br/CursorPace-SyncServer/main/production.yml \
     -o cursorpace-syncserver.yml
   ```

2. Opcionalmente, cree `.env` junto a él para fijar una versión y/o cambiar el puerto del host:

   ```dotenv
   CURSORPACE_VERSION=1.2.3
   SYNC_PORT=7050
   ```

3. Extraer e iniciar:

   ```bash
   docker compose -f cursorpace-syncserver.yml pull
   docker compose -f cursorpace-syncserver.yml up -d
   docker compose -f cursorpace-syncserver.yml ps
   ```

4. Abra `http://server:7050/login` (o su `SYNC_PORT`) e inicie sesión con la
   contraseña predeterminada `cursorpace01`. Debe elegir una nueva contraseña de administrador
   inmediatamente.

## Configuración

| Variable | Obligatorio | Predeterminado | Significado |
|---|---|---|---|
| `CURSORPACE_VERSION` | no | `latest` | Etiqueta de imagen de Compose de producción. Fije una etiqueta de lanzamiento para actualizaciones reproducibles. |
| `SYNC_PORT` | no | `7050` | Puerto de host de Compose de producción. |
| `DATA_DIR` | no | `/data` | Contiene `sync.db` y el archivo de sesión `.secret_key`; manténgalo en un volumen. |
| `PORT` | no | `7050` | Puerto de escucha del contenedor. |

En el primer arranque, el servidor almacena un hash de la contraseña de administrador predeterminada y escribe
un secreto de sesión aleatorio en `$DATA_DIR/.secret_key` (modo `0600`) si falta.

El encabezado de administrador y la pantalla de inicio de sesión incluyen un selector de **Idioma**. `?lang=` y
la cookie `cursorpace_lang` eligen entre las configuraciones regionales en
`app/locales/ui-languages.json`. El texto de error de la API de push/pull permanece en inglés.

## Conexión de aplicaciones CursorPace

1. En **Tokens**, cree un token de API por máquina y cópielo cuando se muestre.
2. En la Configuración de cada aplicación CursorPace, establezca la URL de sincronización en `http://server:7050`
   (use su `SYNC_PORT` si es diferente) y pegue el token de esa máquina.

## Actualización

Establezca el `CURSORPACE_VERSION` deseado en `.env` y ejecute los comandos pull y `up -d`
desde [Inicio rápido](#quick-start). El volumen con nombre mantiene `sync.db`,
tokens, muestras, datos de ciclo y el secreto de sesión a través de las actualizaciones.

## Resumen de la API

Ruta base `/api/v1`. Las rutas autenticadas necesitan `Authorization: Bearer <token>`.

| Método y ruta | Autenticación | Descripción |
|---|---|---|
| `GET /healthz` | ninguno | Devuelve `{"status": "ok"}`. |
| `POST /api/v1/push` | Bearer | Fusiona muestras y límites de ciclo (espec. §6.3). Dentro del ciclo actual, se descarta una muestra cuyo cursor u otro porcentaje retrocede (y se elimina una caída almacenada). Máximo 50.000 muestras por solicitud. |
| `GET /api/v1/pull` | Bearer | Devuelve el estado canónico completo (espec. §6.4). |

El contrato completo está en [`dev/sync-server-implementation-plan.md`](../dev/sync-server-implementation-plan.md).

## Copia de seguridad y restauración

La página de **Copia de seguridad** maneja dos tipos de archivos zip:

- **Copia de seguridad de la aplicación CursorPace**
  - **Exportar copia de seguridad de la aplicación** descarga `cursorpace-backup-<stamp>.zip`
    (`manifest.json`, `settings.json`, `usage-samples.json`).
  - **Importar copia de seguridad de la aplicación** acepta archivos zip producidos por la aplicación. Por defecto, reemplaza las muestras de uso y los datos del ciclo de facturación en una sola transacción. Seleccione la opción de fusión para unir las muestras (el primer escritor gana) y los límites del ciclo usando las mismas reglas que la inserción (push), incluyendo la eliminación de disminuciones dentro del ciclo. Los tokens de API no se modifican.
- **Copia de seguridad del servidor de sincronización**
  - **Exportar copia de seguridad del servidor** descarga `cursorpace-sync-backup-<stamp>.zip`
    (`manifest.json`, `sync.db`, `secret_key`).
  - **Importar copia de seguridad del servidor** reemplaza la base de datos, los tokens de API, la contraseña de administrador y el secreto de sesión. Confirme en el formulario antes de enviar.

## Desarrollo

La configuración local, las pruebas, las compilaciones de imágenes y los flujos de trabajo de lanzamiento están documentados en
[`dev/DEVEL.md`](../dev/DEVEL.md). Los cambios se registran en
[`dev/CHANGELOG.md`](../dev/CHANGELOG.md).

## Licencia

Copyright © 2026, Waldemar Scudeller Jr.

Publicado bajo la [Licencia MIT](../LICENSE).
