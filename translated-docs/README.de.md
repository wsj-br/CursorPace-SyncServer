# CursorPace Synchronisierungsserver

<p align="center">
  <img src="../app/static/cursor_pace.png" alt="CursorPace Sync Server" width="150">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <a href="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml"><img alt="Release workflow" src="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml/badge.svg"></a>
</p>

Ein schlanker Server, der es mehreren [CursorPace](https://github.com/wsj-br/CursorPace)-Desktop-Instanzen ermöglicht, einen
kanonischen Nutzungsdatensatz gemeinsam zu nutzen. Jede Maschine sendet ihre Nutzungsstichproben und Abrechnungszyklusgrenzen
und ruft den zusammengeführten Zustand zurück.

<small id="lang-list">[English](../README.md) · [Português (Brasil)](./README.pt-BR.md) · [Deutsch](./README.de.md) · [Español](./README.es.md) · [Français](./README.fr.md) · [हिन्दी](./README.hi.md) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [简体中文](./README.zh-Hans.md) · [繁體中文](./README.zh-Hant.md)</small>

## Inhalt

- [Funktionen](#features)
- [Schnellstart](#quick-start)
- [Konfiguration](#configuration)
- [Verbinden von CursorPace-Apps](#connecting-cursorpace-apps)
- [Aktualisieren](#upgrading)
- [API-Zusammenfassung](#api-summary)
- [Sicherung und Wiederherstellung](#backup-and-restore)
- [Entwicklung](#development)
- [Lizenz](#license)

## Funktionen

- Ein gemeinsamer Datensatz pro Server; Nutzungsstichproben von allen Maschinen werden zusammengeführt.
- Bearer-Token pro Maschine, die über die Admin-Web-UI ausgestellt und widerrufen werden.
- Admin-UI für Geräte, Daten und Sicherungen, mit Sprachauswahl.
- Import und Export des CursorPace App-Backup-Zips und eines vollständigen Server-Snapshots.
- Einzelner Docker-Container, SQLite-Speicher, keine externen Dienste.

Der Server kommuniziert niemals mit Cursor. Desktop-Clients rufen die Nutzung selbst ab und
replizieren nur Nutzungsstichproben und Zyklusgrenzen/-historie.

> **Sicherheitshinweis:** Der Server spricht reines HTTP und ist für ein vertrauenswürdiges
> LAN vorgesehen. TLS ist nicht im Umfang enthalten; stellen Sie ihn bei Bedarf hinter Ihren eigenen Reverse-Proxy.

## Schnellstart

Voraussetzungen: Docker mit dem Compose-Plugin.

Das veröffentlichte Image ist `ghcr.io/wsj-br/cursorpace-syncserver` (Version-Tags plus
`latest`). `production.yml` führt es ohne lokalen Build aus, speichert die SQLite-
Datenbank und den Sitzungsschlüssel in einem benannten `/data`-Volume und startet den Container
nach einem Host- oder Docker-Neustart neu.

1. Im Bereitstellungsverzeichnis auf dem Server laden Sie die Compose-Datei herunter:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/wsj-br/CursorPace-SyncServer/main/production.yml \
     -o cursorpace-syncserver.yml
   ```

2. Erstellen Sie optional `.env` daneben, um eine Version festzulegen und/oder den Host-Port
   zu ändern:

   ```dotenv
   CURSORPACE_VERSION=1.2.3
   SYNC_PORT=7050
   ```

3. Pull und Start:

   ```bash
   docker compose -f cursorpace-syncserver.yml pull
   docker compose -f cursorpace-syncserver.yml up -d
   docker compose -f cursorpace-syncserver.yml ps
   ```

4. Öffnen Sie `http://server:7050/login` (oder Ihr `SYNC_PORT`) und melden Sie sich mit dem Standard-`cursorpace01` an. Sie müssen sofort ein neues Administrator-Passwort wählen.

## Konfiguration

| Variable | Erforderlich | Standard | Bedeutung |
|---|---|---|---|
| `CURSORPACE_VERSION` | nein | `latest` | Produktions-Compose-Image-Tag. Pinnen Sie einen Release-Tag für reproduzierbare Upgrades. |
| `SYNC_PORT` | nein | `7050` | Host-Port für Production Compose. |
| `DATA_DIR` | nein | `/data` | Enthält `sync.db` und die Sitzungsdatei `.secret_key`; auf einem Volume speichern. |
| `PORT` | nein | `7050` | Container-Listen-Port. |

Beim ersten Start speichert der Server einen Hash des Standard-Administrator-Passworts und schreibt, falls nicht vorhanden, ein zufälliges Sitzungsgeheimnis in `$DATA_DIR/.secret_key` (Modus `0600`).

Der Admin-Header und der Anmeldebildschirm enthalten einen **Sprache**-Wahlschalter. `?lang=` und der `cursorpace_lang`-Cookie wählen aus den Locales in `app/locales/ui-languages.json`. Push/Pull-API-Fehlertexte bleiben in Englisch.

## CursorPace-Apps verbinden

1. Erstellen Sie unter **Token** einen API-Token pro Maschine und kopieren Sie ihn, wenn er angezeigt wird.
2. Stellen Sie in den Einstellungen jeder CursorPace-App die Synchronisierungs-URL auf `http://server:7050` ein (verwenden Sie Ihr `SYNC_PORT`, falls abweichend) und fügen Sie den Token dieser Maschine ein.

## Aktualisierung

Legen Sie den gewünschten `CURSORPACE_VERSION` in `.env` fest und führen Sie die Befehle pull und `up -d` aus dem [Quick Start](#quick-start) aus. Das benannte Volume behält `sync.db`, Token, Samples, Zyklusdaten und das Sitzungsgeheimnis über Updates hinweg bei.

## API-Zusammenfassung

Basispfad `/api/v1`. Authentifizierte Routen benötigen `Authorization: Bearer <token>`.

| Methode und Pfad | Auth | Beschreibung |
|---|---|---|
| `GET /healthz` | keine | Gibt `{"status": "ok"}` zurück. |
| `POST /api/v1/push` | Bearer | Führt Samples und Zyklusgrenzen zusammen (Spez. §6.3). Innerhalb des aktuellen Zyklus wird ein Sample, dessen Cursor oder anderer Prozentsatz rückwärts läuft, verworfen (und ein gespeicherter Rückgang gelöscht). Max. 50.000 Samples pro Anfrage. |
| `GET /api/v1/pull` | Bearer | Gibt den vollständigen kanonischen Zustand zurück (Spez. §6.4). |

Der vollständige Vertrag ist in [`dev/sync-server-implementation-plan.md`](../dev/sync-server-implementation-plan.md) zu finden.

## Sicherung und Wiederherstellung

Die Seite **Sicherung** verarbeitet zwei Arten von Zip-Dateien:

- **CursorPace App-Backup**
  - **App-Backup exportieren** lädt `cursorpace-backup-<stamp>.zip` herunter
    (`manifest.json`, `settings.json`, `usage-samples.json`).
  - **App-Backup importieren** akzeptiert von der App erstellte ZIP-Dateien. Standardmäßig ersetzt es Nutzungsbeispiele und Abrechnungszyklusdaten in einer Transaktion. Wählen Sie die Zusammenführungsoption, um Beispiele (der erste Schreiber gewinnt) und Zyklusgrenzen nach denselben Regeln wie beim Push zu vereinigen, einschließlich des Verwerfens von Abnahmen innerhalb eines Zyklus. API-Tokens werden nicht geändert.
- **Sync-Server-Backup**
  - **Server-Sicherung exportieren** lädt `cursorpace-sync-backup-<stamp>.zip` herunter
    (`manifest.json`, `sync.db`, `secret_key`).
  - **Server-Sicherung importieren** ersetzt die Datenbank, API-Tokens, das Administratorpasswort und das Sitzungsgeheimnis. Bestätigen Sie dies im Formular, bevor Sie es absenden.

## Entwicklung

Lokale Einrichtung, Tests, Image-Builds und Release-Workflows sind in
[`dev/DEVEL.md`](../dev/DEVEL.md) dokumentiert. Änderungen werden in
[`dev/CHANGELOG.md`](../dev/CHANGELOG.md) verfolgt.

## Lizenz

Copyright © 2026, Waldemar Scudeller Jr.

Veröffentlicht unter der [MIT-Lizenz](../LICENSE).
