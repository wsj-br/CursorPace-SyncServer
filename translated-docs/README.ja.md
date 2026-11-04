# CursorPace Sync Server

<p align="center">
  <img src="../app/static/cursor_pace.png" alt="CursorPace Sync Server" width="150">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <a href="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml"><img alt="Release workflow" src="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml/badge.svg"></a>
</p>

複数の[CursorPace](https://github.com/wsj-br/CursorPace)デスクトップインスタンスが1つの正規の利用状況データセットを共有できるようにする軽量なサーバーです。各マシンは、その利用状況サンプルと請求サイクル境界をプッシュし、マージされた状態をプルバックします。

<small id="lang-list">[English](../README.md) · [Português (Brasil)](./README.pt-BR.md) · [Deutsch](./README.de.md) · [Español](./README.es.md) · [Français](./README.fr.md) · [हिन्दी](./README.hi.md) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [简体中文](./README.zh-Hans.md) · [繁體中文](./README.zh-Hant.md)</small>

## 目次

- [機能](#features)
- [クイックスタート](#quick-start)
- [設定](#configuration)
- [CursorPaceアプリの接続](#connecting-cursorpace-apps)
- [アップグレード](#upgrading)
- [APIの概要](#api-summary)
- [バックアップと復元](#backup-and-restore)
- [開発](#development)
- [ライセンス](#license)

## 機能

- サーバーごとに1つの共有データセット。すべてのマシンからのサンプルがマージされます。
- マシンごとのベアラートークン。管理者ウェブUIから発行および取り消しされます。
- デバイス、データ、およびバックアップ用の管理者UI（言語セレクター付き）。
- CursorPaceアプリのバックアップzipと完全なサーバーのスナップショットのインポートおよびエクスポート。
- 単一のDockerコンテナ、SQLiteストレージ、外部サービスなし。

サーバーはCursorと通信しません。デスクトップクライアントは自身で利用状況を取得し、サンプルとサイクル境界/履歴のみをレプリケートします。

> **セキュリティに関する注意:** サーバーはプレーンなHTTPで通信し、信頼されたLAN向けに設計されています。TLSは対象外です。必要に応じて、独自のリバースプロキシの背後に配置してください。

## クイックスタート

要件: Composeプラグイン付きのDocker。

公開されているイメージは`ghcr.io/wsj-br/cursorpace-syncserver`（バージョンタグと`latest`）です。`production.yml`は、ローカルビルドなしでこれを実行し、SQLiteデータベースとセッションキーを名前付きの`/data`ボリュームに保持し、ホストまたはDockerの再起動後にコンテナを再起動します。

1. サーバー上のデプロイディレクトリで、Composeファイルをダウンロードします:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/wsj-br/CursorPace-SyncServer/main/production.yml \
     -o cursorpace-syncserver.yml
   ```

2. オプションで、その隣に`.env`を作成し、リリースを固定したり、ホストポートを変更したりします:

   ```dotenv
   CURSORPACE_VERSION=1.2.3
   SYNC_PORT=7050
   ```

3. プルして開始します:

   ```bash
   docker compose -f cursorpace-syncserver.yml pull
   docker compose -f cursorpace-syncserver.yml up -d
   docker compose -f cursorpace-syncserver.yml ps
   ```

4. `http://server:7050/login` (または`SYNC_PORT`) を開き、デフォルトのパスワード `cursorpace01` でサインインします。すぐに新しい管理者パスワードを選択する必要があります。

## 設定

| 変数 | 必須 | デフォルト | 意味 |
|---|---|---|---|
| `CURSORPACE_VERSION` | いいえ | `latest` | 本番環境のComposeイメージタグ。再現性のあるアップグレードのためにリリースダグを固定します。 |
| `SYNC_PORT` | いいえ | `7050` | 本番環境のComposeホストポート。 |
| `DATA_DIR` | いいえ | `/data` | `sync.db` とセッションファイル `.secret_key` を保持します。ボリュームに保持してください。 |
| `PORT` | いいえ | `7050` | コンテナのリスニングポート。 |

初回起動時、サーバーはデフォルトの管理者パスワードのハッシュを保存し、存在しない場合はランダムなセッションシークレットを `$DATA_DIR/.secret_key` (モード `0600`) に書き込みます。

管理者ヘッダーとログイン画面には、**言語**セレクターが含まれています。`?lang=` と `cursorpace_lang` クッキーは、`app/locales/ui-languages.json` 内のロケールから選択します。プッシュ/プルAPIのエラーテキストは英語のままです。

## CursorPaceアプリの接続

1. **トークン**で、マシンごとに1つのAPIトークンを作成し、表示されたらコピーします。
2. 各CursorPaceアプリの設定で、同期URLを`http://server:7050`に設定し
   （異なる場合は自分の`SYNC_PORT`を使用）、そのマシンのトークンを貼り付けます。

## アップグレード

`.env` で目的の `CURSORPACE_VERSION` を設定し、[クイックスタート](#quick-start) からプルおよび `up -d` コマンドを実行します。名前付きボリュームは、更新全体で `sync.db`、トークン、サンプル、サイクルデータ、およびセッションシークレットを保持します。

## APIの概要

ベースパス `/api/v1`。認証されたルートには `Authorization: Bearer <token>` が必要です。

| メソッドとパス | 認証 | 説明 |
|---|---|---|
| `GET /healthz` | なし | `{"status": "ok"}` を返します。 |
| `POST /api/v1/push` | Bearer | サンプルとサイクル境界をマージします（仕様 §6.3）。現在のサイクル内で、カーソルまたはその他のパーセンテージが後退するサンプルは破棄されます（そして保存されたディップは削除されます）。リクエストあたりの最大サンプル数：50,000。 |
| `GET /api/v1/pull` | Bearer | 完全な正規状態を返します（仕様 §6.4）。 |

完全な契約は[`dev/sync-server-implementation-plan.md`](../dev/sync-server-implementation-plan.md)にあります。

## バックアップと復元

**バックアップ**ページでは、2種類のzipを扱います。

- **CursorPaceアプリのバックアップ**
  - **アプリのバックアップをエクスポート**は`cursorpace-backup-<stamp>.zip`をダウンロードします
    (`manifest.json`、`settings.json`、`usage-samples.json`)。
  - **アプリのバックアップをインポート**はアプリが生成したzipファイルを受け入れます。デフォルトでは、使用状況サンプルと請求サイクルデータを1つのトランザクションで置き換えます。マージオプションを選択すると、プッシュと同じルール（サイクル内の減少を破棄することを含む）を使用して、サンプル（最初の書き込みが優先）とサイクル境界を結合します。APIトークンは変更されません。
- **同期サーバーのバックアップ**
  - **サーバーバックアップをエクスポート**は`cursorpace-sync-backup-<stamp>.zip`をダウンロードします
    (`manifest.json`、`sync.db`、`secret_key`)。
  - **サーバーバックアップをインポート**は、データベース、APIトークン、管理者パスワード、およびセッションシークレットを置き換えます。送信する前にフォームで確認してください。

## 開発

ローカルセットアップ、テスト、イメージビルド、およびリリースワークフローは、[`dev/DEVEL.md`](../dev/DEVEL.md)に記載されています。変更は[`dev/CHANGELOG.md`](../dev/CHANGELOG.md)で追跡されます。

## ライセンス

著作権 © 2026, Waldemar Scudeller Jr.

[MITライセンス](../LICENSE)でリリースされています。
