# CursorPace 同步服务器

<p align="center">
  <img src="../app/static/cursor_pace.png" alt="CursorPace Sync Server" width="150">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <a href="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml"><img alt="Release workflow" src="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml/badge.svg"></a>
</p>

一个轻量级服务器，允许多个 [CursorPace](https://github.com/wsj-br/CursorPace) 桌面实例共享一个规范的使用数据集。每台机器推送其使用样本和计费周期边界，并拉取合并后的状态。

<small id="lang-list">[English](../README.md) · [Português (Brasil)](./README.pt-BR.md) · [Deutsch](./README.de.md) · [Español](./README.es.md) · [Français](./README.fr.md) · [हिन्दी](./README.hi.md) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [简体中文](./README.zh-Hans.md) · [繁體中文](./README.zh-Hant.md)</small>

## 目录

- [功能](#features)
- [快速入门](#quick-start)
- [配置](#configuration)
- [连接 CursorPace 应用](#connecting-cursorpace-apps)
- [升级](#upgrading)
- [API 概述](#api-summary)
- [备份与恢复](#backup-and-restore)
- [开发](#development)
- [许可证](#license)

## 功能

- 每个服务器一个共享数据集；所有机器的样本都将合并。
- 每台机器的 Bearer 令牌，可从管理 Web UI 颁发和撤销。
- 用于设备、数据和备份的管理 UI，带有语言选择器。
- 导入和导出 CursorPace 应用备份 zip 和完整的服务器快照。
- 单个 Docker 容器，SQLite 存储，无外部服务。

服务器从不与 Cursor 通信。桌面客户端自行获取使用情况，并且只复制样本和周期边界/历史记录。

> **安全注意事项：** 服务器使用纯 HTTP，旨在用于受信任的局域网。TLS 不在范围之内；如果需要，请将其置于您自己的反向代理之后。

## 快速入门

要求：带有 Compose 插件的 Docker。

已发布的镜像为 `ghcr.io/wsj-br/cursorpace-syncserver`（版本标签加上 `latest`）。`production.yml` 无需本地构建即可运行它，将 SQLite 数据库和会话密钥保留在命名为 `/data` 的卷中，并在主机或 Docker 重启后重新启动容器。

1. 在服务器的部署目录中，下载 Compose 文件：

   ```bash
   curl -fsSL https://raw.githubusercontent.com/wsj-br/CursorPace-SyncServer/main/production.yml \
     -o cursorpace-syncserver.yml
   ```

2. 可选地在其旁边创建 `.env` 以固定版本和/或更改主机端口：

   ```dotenv
   CURSORPACE_VERSION=1.2.3
   SYNC_PORT=7050
   ```

3. 拉取并启动：

   ```bash
   docker compose -f cursorpace-syncserver.yml pull
   docker compose -f cursorpace-syncserver.yml up -d
   docker compose -f cursorpace-syncserver.yml ps
   ```

4. 打开 `http://server:7050/login`（或您的 `SYNC_PORT`）并使用默认密码 `cursorpace01` 登录。您必须立即选择一个新的管理员密码。

## 配置

| 变量 | 必需 | 默认值 | 含义 |
|---|---|---|---|
| `CURSORPACE_VERSION` | 否 | `latest` | 生产 Compose 镜像标签。固定发布标签以实现可重现的升级。|
| `SYNC_PORT` | 否 | `7050` | 生产 Compose 主机端口。|
| `DATA_DIR` | 否 | `/data` | 包含 `sync.db` 和会话文件 `.secret_key`；请将其保存在卷上。|
| `PORT` | 否 | `7050` | 容器监听端口。|

首次启动时，服务器会存储默认管理员密码的哈希值，并在缺少时将随机会话密钥写入 `$DATA_DIR/.secret_key`（模式 `0600`）。

管理员页眉和登录屏幕包含一个 **语言** 选择器。`?lang=` 和 `cursorpace_lang` cookie 会在 `app/locales/ui-languages.json` 中的区域设置之间进行选择。推送/拉取 API 错误文本保持为英文。

## 连接 CursorPace 应用

1. 在 **令牌** 中，为每台机器创建一个 API 令牌，并在显示时复制它。
2. 在每个 CursorPace 应用的“设置”中，将同步 URL 设置为 `http://server:7050`（如果不同，请使用您的 `SYNC_PORT`），然后粘贴该机器的令牌。

## 升级

在 `.env` 中设置所需的 `CURSORPACE_VERSION`，并从 [快速入门](#quick-start) 运行 pull 和 `up -d` 命令。命名卷在更新过程中保留 `sync.db`、令牌、样本、周期数据和会话密钥。

## API 摘要

基本路径 `/api/v1`。经过身份验证的路由需要 `Authorization: Bearer <token>`。

| 方法和路径 | 认证 | 描述 |
|---|---|---|
| `GET /healthz` | 无 | 返回 `{"status": "ok"}`。|
| `POST /api/v1/push` | Bearer | 合并样本和周期边界（规范 §6.3）。在当前周期内，光标或其他百分比回溯的样本将被丢弃（并删除存储的下降）。每个请求最多 50,000 个样本。|
| `GET /api/v1/pull` | Bearer | 返回完整的规范状态（规范 §6.4）。|

完整合同位于 [`dev/sync-server-implementation-plan.md`](../dev/sync-server-implementation-plan.md) 中。

## 备份和恢复

**备份** 页面处理两种 zip 类型：

- **CursorPace 应用备份**
  - **导出应用备份** 下载 `cursorpace-backup-<stamp>.zip`
    (`manifest.json`、`settings.json`、`usage-samples.json`)。
  - **导入应用备份** 接受应用生成的 zip 文件。默认情况下，它会在一次事务中替换使用样本和计费周期数据。选择合并选项以合并样本（先写入者优先）和周期边界，使用与推送相同的规则，包括丢弃周期内的减少量。API 令牌不会更改。
- **同步服务器备份**
  - **导出服务器备份** 下载 `cursorpace-sync-backup-<stamp>.zip`
    (`manifest.json`、`sync.db`、`secret_key`)。
  - **导入服务器备份** 替换数据库、API 令牌、管理员密码和会话密钥。提交前请在表单上确认。

## 开发

本地设置、测试、镜像构建和发布工作流记录在
[`dev/DEVEL.md`](../dev/DEVEL.md) 中。更改在
[`dev/CHANGELOG.md`](../dev/CHANGELOG.md) 中跟踪。

## 许可证

版权 © 2026, Waldemar Scudeller Jr.

根据 [MIT 许可证](../LICENSE) 发布。
