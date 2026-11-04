# CursorPace 同步伺服器

<p align="center">
  <img src="../app/static/cursor_pace.png" alt="CursorPace Sync Server" width="150">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <a href="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml"><img alt="Release workflow" src="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml/badge.svg"></a>
</p>

一個輕量級伺服器，允許多個 [CursorPace](https://github.com/wsj-br/CursorPace) 桌面實例共享一個規範的使用資料集。每台機器都會推送其使用樣本和計費週期邊界，並拉回合併後的狀態。

<small id="lang-list">[English](../README.md) · [Português (Brasil)](./README.pt-BR.md) · [Deutsch](./README.de.md) · [Español](./README.es.md) · [Français](./README.fr.md) · [हिन्दी](./README.hi.md) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [简体中文](./README.zh-Hans.md) · [繁體中文](./README.zh-Hant.md)</small>

## 目錄

- [功能](#features)
- [快速入門](#quick-start)
- [設定](#configuration)
- [連接 CursorPace 應用程式](#connecting-cursorpace-apps)
- [升級](#upgrading)
- [API 摘要](#api-summary)
- [備份與還原](#backup-and-restore)
- [開發](#development)
- [授權](#license)

## 功能

- 每個伺服器一個共享資料集；所有機器的樣本都會合併。
- 每台機器一個 Bearer 權杖，從管理員網頁使用者介面發行和撤銷。
- 用於裝置、資料和備份的管理員使用者介面，帶有語言選擇器。
- 匯入和匯出 CursorPace 應用程式備份 zip 檔案和完整的伺服器快照。
- 單一 Docker 容器，SQLite 儲存，無外部服務。

伺服器從不與 Cursor 通訊。桌面用戶端自行擷取使用量並僅複製樣本和週期邊界/歷史記錄。

> **安全注意事項：** 伺服器使用純 HTTP 並適用於受信任的區域網路 (LAN)。TLS 不在範圍內；如果需要，請將其置於您自己的反向代理之後。

## 快速入門

要求：帶有 Compose 外掛程式的 Docker。

已發佈的映像是 `ghcr.io/wsj-br/cursorpace-syncserver`（版本標籤加上 `latest`）。`production.yml` 在沒有本地建置的情況下執行它，將 SQLite 資料庫和會話金鑰保留在名為 `/data` 的磁碟區中，並在主機或 Docker 重新啟動後重新啟動容器。

1. 在伺服器上的部署目錄中，下載 Compose 檔案：

   ```bash
   curl -fsSL https://raw.githubusercontent.com/wsj-br/CursorPace-SyncServer/main/production.yml \
     -o cursorpace-syncserver.yml
   ```

2. （可選）在其旁邊建立 `.env` 以固定發行版本和/或更改主機連接埠：

   ```dotenv
   CURSORPACE_VERSION=1.2.3
   SYNC_PORT=7050
   ```

3. 拉取並啟動：

   ```bash
   docker compose -f cursorpace-syncserver.yml pull
   docker compose -f cursorpace-syncserver.yml up -d
   docker compose -f cursorpace-syncserver.yml ps
   ```

4. 打開 `http://server:7050/login` (或您的 `SYNC_PORT`) 並使用預設密碼 `cursorpace01` 登入。
   您必須立即選擇一個新的管理員密碼。

## 配置

| 變數 | 必填 | 預設值 | 意義 |
|---|---|---|---|
| `CURSORPACE_VERSION` | 否 | `latest` | 生產環境 Compose 映像標籤。固定發行標籤以實現可重現的升級。|
| `SYNC_PORT` | 否 | `7050` | 生產環境 Compose 主機連接埠。|
| `DATA_DIR` | 否 | `/data` | 儲存 `sync.db` 和工作階段檔案 `.secret_key`；將其保留在磁碟區上。|
| `PORT` | 否 | `7050` | 容器監聽連接埠。|

首次啟動時，伺服器會儲存預設管理員密碼的雜湊值，如果遺失，則將隨機工作階段密鑰寫入 `$DATA_DIR/.secret_key` (模式 `0600`)。

管理員標頭和登入畫面包含一個 **語言** 選取器。`?lang=` 和
`cursorpace_lang` cookie 會在 `app/locales/ui-languages.json` 中的地區設定之間進行選擇。
推送/拉取 API 錯誤文字仍為英文。

## 連接 CursorPace 應用程式

1. 在 **權杖** 中，為每台機器建立一個 API 權杖，並在顯示時複製它。
2. 在每個 CursorPace 應用程式的「設定」中，將同步 URL 設定為 `http://server:7050`
   (如果不同，請使用您的 `SYNC_PORT`) 並貼上該機器的權杖。

## 升級

在 `.env` 中設定所需的 `CURSORPACE_VERSION`，並從 [快速入門](#quick-start) 執行 pull 和 `up -d` 命令。
具名磁碟區會在更新期間保留 `sync.db`、權杖、樣本、週期資料和工作階段密鑰。

## API 摘要

基本路徑 `/api/v1`。經過驗證的路由需要 `Authorization: Bearer <token>`。

| 方法與路徑 | 驗證 | 說明 |
|---|---|---|
| `GET /healthz` | 無 | 傳回 `{"status": "ok"}`。|
| `POST /api/v1/push` | 持有者 | 合併樣本和週期邊界 (規範 §6.3)。在當前週期內，如果樣本的游標或其他百分比向後移動，則會被捨棄 (並刪除儲存的下降)。每個請求最多 50,000 個樣本。|
| `GET /api/v1/pull` | 持有者 | 傳回完整的規範狀態 (規範 §6.4)。|

完整的合約位於 [`dev/sync-server-implementation-plan.md`](../dev/sync-server-implementation-plan.md) 中。

## 備份與還原

**備份** 頁面處理兩種 zip 類型：

- **CursorPace 應用程式備份**
  - **匯出應用程式備份** 會下載 `cursorpace-backup-<stamp>.zip`
    (`manifest.json`、`settings.json`、`usage-samples.json`)。
  - **匯入應用程式備份** 接受應用程式產生的 zip 檔案。預設情況下，它會在單一交易中取代使用樣本和計費週期資料。選取合併選項，以與推送相同的規則來合併樣本（第一個寫入者獲勝）和週期邊界，包括捨棄週期內的減少。API 權杖不會變更。
- **同步伺服器備份**
  - **匯出伺服器備份** 會下載 `cursorpace-sync-backup-<stamp>.zip`
    (`manifest.json`、`sync.db`、`secret_key`)。
  - **匯入伺服器備份** 會取代資料庫、API 權杖、管理員密碼和工作階段密鑰。請在提交前於表單上確認。

## 開發

本機設定、測試、映像建置和發行工作流程記錄於
[`dev/DEVEL.md`](../dev/DEVEL.md)。變更記錄於
[`dev/CHANGELOG.md`](../dev/CHANGELOG.md)。

## 授權

著作權所有 © 2026, Waldemar Scudeller Jr.

依據 [MIT 授權](../LICENSE) 發行。
