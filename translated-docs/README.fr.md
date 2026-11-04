# Serveur de synchronisation CursorPace

<p align="center">
  <img src="../app/static/cursor_pace.png" alt="CursorPace Sync Server" width="150">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <a href="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml"><img alt="Release workflow" src="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml/badge.svg"></a>
</p>

Un serveur léger qui permet à plusieurs instances de bureau [CursorPace](https://github.com/wsj-br/CursorPace) de partager un ensemble de données d'utilisation canonique.
Chaque machine envoie ses échantillons d'utilisation et les limites de son cycle de facturation, et récupère l'état fusionné.

<small id="lang-list">[English](../README.md) · [Português (Brasil)](./README.pt-BR.md) · [Deutsch](./README.de.md) · [Español](./README.es.md) · [Français](./README.fr.md) · [हिन्दी](./README.hi.md) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [简体中文](./README.zh-Hans.md) · [繁體中文](./README.zh-Hant.md)</small>

## Sommaire

- [Fonctionnalités](#features)
- [Démarrage rapide](#quick-start)
- [Configuration](#configuration)
- [Connexion des applications CursorPace](#connecting-cursorpace-apps)
- [Mise à niveau](#upgrading)
- [Résumé de l'API](#api-summary)
- [Sauvegarde et restauration](#backup-and-restore)
- [Développement](#development)
- [Licence](#license)

## Fonctionnalités

- Un ensemble de données partagé par serveur ; les échantillons de toutes les machines sont fusionnés.
- Jetons Bearer par machine, émis et révoqués depuis l'interface web d'administration.
- Interface d'administration pour les appareils, les données et les sauvegardes, avec un sélecteur de langue.
- Importation et exportation de l'archive zip de sauvegarde d'application CursorPace et d'une capture instantanée complète du serveur.
- Conteneur Docker unique, stockage SQLite, aucun service externe.

Le serveur ne communique jamais avec Cursor. Les clients de bureau récupèrent eux-mêmes l'utilisation et
ne répliquent que les échantillons et les limites/historique du cycle.

> **Note de sécurité :** le serveur utilise le protocole HTTP simple et est destiné à un réseau local (LAN) de confiance.
> TLS n'est pas pris en charge ; placez-le derrière votre propre proxy inverse si vous en avez besoin.

## Démarrage rapide

Prérequis : Docker avec le plugin Compose.

L'image publiée est `ghcr.io/wsj-br/cursorpace-syncserver` (balises de version plus
`latest`). `production.yml` l'exécute sans compilation locale, conserve la base de données SQLite
et la clé de session dans un volume nommé `/data`, et redémarre le conteneur
après un redémarrage de l'hôte ou de Docker.

1. Dans le répertoire de déploiement sur le serveur, téléchargez le fichier Compose :

   ```bash
   curl -fsSL https://raw.githubusercontent.com/wsj-br/CursorPace-SyncServer/main/production.yml \
     -o cursorpace-syncserver.yml
   ```

2. Créez éventuellement `.env` à côté pour épingler une version et/ou modifier le port de l'hôte :

   ```dotenv
   CURSORPACE_VERSION=1.2.3
   SYNC_PORT=7050
   ```

3. Tirez et démarrez :

   ```bash
   docker compose -f cursorpace-syncserver.yml pull
   docker compose -f cursorpace-syncserver.yml up -d
   docker compose -f cursorpace-syncserver.yml ps
   ```

4. Ouvrez `http://server:7050/login` (ou votre `SYNC_PORT`) et connectez-vous avec le
   mot de passe par défaut `cursorpace01`. Vous devez choisir un nouveau mot de passe administrateur
   immédiatement.

## Configuration

| Variable | Requis | Défaut | Signification |
|---|---|---|---|
| `CURSORPACE_VERSION` | non | `latest` | Balise d'image Compose de production. Épinglez une balise de version pour des mises à niveau reproductibles. |
| `SYNC_PORT` | non | `7050` | Port hôte Compose de production. |
| `DATA_DIR` | non | `/data` | Contient `sync.db` et le fichier de session `.secret_key` ; gardez-le sur un volume. |
| `PORT` | non | `7050` | Port d'écoute du conteneur. |

Au premier démarrage, le serveur stocke un hachage du mot de passe administrateur par défaut et écrit
un secret de session aléatoire dans `$DATA_DIR/.secret_key` (mode `0600`) s'il est manquant.

L'en-tête d'administration et l'écran de connexion incluent un sélecteur de **Langue**. `?lang=` et
le cookie `cursorpace_lang` choisissent parmi les locales dans
`app/locales/ui-languages.json`. Le texte d'erreur de l'API push/pull reste en anglais.

## Connexion des applications CursorPace

1. Dans **Jetons**, créez un jeton API par machine et copiez-le lorsqu'il est affiché.
2. Dans les paramètres de chaque application CursorPace, définissez l'URL de synchronisation sur `http://server:7050`
   (utilisez votre `SYNC_PORT` si elle est différente) et collez le jeton de cette machine.

## Mise à niveau

Définissez le `CURSORPACE_VERSION` souhaité dans `.env` et exécutez les commandes pull et `up -d`
à partir de [Démarrage rapide](#quick-start). Le volume nommé conserve `sync.db`,
les jetons, les échantillons, les données de cycle et le secret de session lors des mises à jour.

## Résumé de l'API

Chemin de base `/api/v1`. Les routes authentifiées nécessitent `Authorization: Bearer <token>`.

| Méthode et chemin | Authentification | Description |
|---|---|---|
| `GET /healthz` | aucune | Retourne `{"status": "ok"}`. |
| `POST /api/v1/push` | Bearer | Fusionne les échantillons et les limites de cycle (spéc. §6.3). Dans le cycle actuel, un échantillon dont le curseur ou un autre pourcentage recule est ignoré (et une baisse stockée est supprimée). Max 50 000 échantillons par requête. |
| `GET /api/v1/pull` | Bearer | Retourne l'état canonique complet (spéc. §6.4). |

Le contrat complet se trouve dans [`dev/sync-server-implementation-plan.md`](../dev/sync-server-implementation-plan.md).

## Sauvegarde et restauration

La page **Sauvegarde** gère deux types de fichiers zip :

- **Sauvegarde d'application CursorPace**
  - **Exporter la sauvegarde d'application** télécharge `cursorpace-backup-<stamp>.zip`
    (`manifest.json`, `settings.json`, `usage-samples.json`).
  - **Importer la sauvegarde d'application** accepte les fichiers zip produits par l'application. Par défaut, elle remplace les échantillons d'utilisation
    et les données de cycle de facturation en une seule transaction. Sélectionnez l'option de fusion pour
    unir les échantillons (le premier rédacteur l'emporte) et les limites de cycle en utilisant les mêmes règles que
    le push, y compris la suppression des diminutions au sein du cycle. Les Jetons API ne sont pas modifiés.
- **Sauvegarde du serveur de synchronisation**
  - **Exporter la sauvegarde du serveur** télécharge `cursorpace-sync-backup-<stamp>.zip`
    (`manifest.json`, `sync.db`, `secret_key`).
  - **Importer la sauvegarde du serveur** remplace la base de données, les Jetons API, le Mot de passe administrateur,
    et le secret de session. Confirmez sur le formulaire avant de soumettre.

## Développement

La configuration locale, les tests, les builds d'images et les workflows de publication sont documentés dans
[`dev/DEVEL.md`](../dev/DEVEL.md). Les modifications sont suivies dans
[`dev/CHANGELOG.md`](../dev/CHANGELOG.md).

## Licence

Copyright © 2026, Waldemar Scudeller Jr.

Publié sous la [licence MIT](../LICENSE).
