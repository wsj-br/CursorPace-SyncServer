# CursorPace 동기화 서버

<p align="center">
  <img src="../app/static/cursor_pace.png" alt="CursorPace Sync Server" width="150">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <a href="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml"><img alt="Release workflow" src="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml/badge.svg"></a>
</p>

여러 [CursorPace](https://github.com/wsj-br/CursorPace) 데스크톱 인스턴스가 하나의 정식 사용량 데이터셋을 공유할 수 있게 해주는 가벼운 서버입니다. 각 머신은 사용량 샘플과 청구 주기 경계를 푸시하고, 병합된 상태를 다시 가져옵니다.

<small id="lang-list">[English](../README.md) · [Português (Brasil)](./README.pt-BR.md) · [Deutsch](./README.de.md) · [Español](./README.es.md) · [Français](./README.fr.md) · [हिन्दी](./README.hi.md) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [简体中文](./README.zh-Hans.md) · [繁體中文](./README.zh-Hant.md)</small>

## 목차

- [기능](#features)
- [빠른 시작](#quick-start)
- [구성](#configuration)
- [CursorPace 앱 연결](#connecting-cursorpace-apps)
- [업그레이드](#upgrading)
- [API 요약](#api-summary)
- [백업 및 복원](#backup-and-restore)
- [개발](#development)
- [라이선스](#license)

## 기능

- 서버당 하나의 공유 데이터셋; 모든 머신의 샘플이 병합됩니다.
- 머신별 베어러 토큰은 관리자 웹 UI에서 발급 및 해지됩니다.
- 장치, 데이터 및 백업을 위한 관리자 UI(언어 선택기 포함).
- CursorPace 앱 백업 zip 및 전체 서버 스냅샷 가져오기 및 내보내기.
- 단일 Docker 컨테이너, SQLite 저장소, 외부 서비스 없음.

서버는 Cursor와 통신하지 않습니다. 데스크톱 클라이언트는 직접 사용량을 가져오고 샘플과 주기 경계/기록만 복제합니다.

> **보안 참고:** 서버는 일반 HTTP를 사용하며 신뢰할 수 있는 LAN용으로 설계되었습니다. TLS는 범위 외이므로, 필요한 경우 자체 리버스 프록시 뒤에 두십시오.

## 빠른 시작

요구 사항: Compose 플러그인이 있는 Docker.

게시된 이미지는 `ghcr.io/wsj-br/cursorpace-syncserver` (버전 태그 및 `latest`)입니다. `production.yml`는 로컬 빌드 없이 실행하며, SQLite 데이터베이스와 세션 키를 명명된 `/data` 볼륨에 유지하고, 호스트 또는 Docker 재시작 후 컨테이너를 재시작합니다.

1. 서버의 배포 디렉터리에서 Compose 파일을 다운로드합니다:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/wsj-br/CursorPace-SyncServer/main/production.yml \
     -o cursorpace-syncserver.yml
   ```

2. 선택적으로 그 옆에 `.env`를 생성하여 릴리스를 고정하거나 호스트 포트를 변경할 수 있습니다:

   ```dotenv
   CURSORPACE_VERSION=1.2.3
   SYNC_PORT=7050
   ```

3. 풀하고 시작합니다:

   ```bash
   docker compose -f cursorpace-syncserver.yml pull
   docker compose -f cursorpace-syncserver.yml up -d
   docker compose -f cursorpace-syncserver.yml ps
   ```

4. `http://server:7050/login`(또는 `SYNC_PORT`)을(를) 열고 기본 비밀번호 `cursorpace01`(으)로 로그인합니다. 즉시 새 관리자 비밀번호를 선택해야 합니다.

## 구성

| 변수 | 필수 | 기본값 | 의미 |
|---|---|---|---|
| `CURSORPACE_VERSION` | 아니요 | `latest` | 프로덕션 Compose 이미지 태그. 재현 가능한 업그레이드를 위해 릴리스 태그를 고정합니다. |
| `SYNC_PORT` | 아니요 | `7050` | 프로덕션 Compose 호스트 포트. |
| `DATA_DIR` | 아니요 | `/data` | `sync.db` 및 세션 파일 `.secret_key`을(를) 보관합니다. 볼륨에 보관하세요. |
| `PORT` | 아니요 | `7050` | 컨테이너 수신 포트. |

서버는 첫 부팅 시 기본 관리자 비밀번호의 해시를 저장하고 누락된 경우 `$DATA_DIR/.secret_key`(모드 `0600`)에 임의의 세션 비밀을 기록합니다.

관리자 헤더와 로그인 화면에는 **언어** 선택기가 포함되어 있습니다. `?lang=` 및 `cursorpace_lang` 쿠키는 `app/locales/ui-languages.json`에 있는 로케일 중에서 선택합니다. 푸시/풀 API 오류 텍스트는 영어로 유지됩니다.

## CursorPace 앱 연결

1. **토큰**에서 머신당 하나의 API 토큰을 생성하고 표시될 때 복사합니다.
2. 각 CursorPace 앱의 설정에서 동기화 URL을 `http://server:7050`(다른 경우 `SYNC_PORT` 사용)으로 설정하고 해당 머신의 토큰을 붙여넣습니다.

## 업그레이드

`.env`에서 원하는 `CURSORPACE_VERSION`을(를) 설정하고 [빠른 시작](#quick-start)에서 pull 및 `up -d` 명령을 실행합니다. 명명된 볼륨은 업데이트 전반에 걸쳐 `sync.db`, 토큰, 샘플, 주기 데이터 및 세션 비밀을 유지합니다.

## API 요약

기본 경로 `/api/v1`. 인증된 경로는 `Authorization: Bearer <token>`이(가) 필요합니다.

| 메서드 및 경로 | 인증 | 설명 |
|---|---|---|
| `GET /healthz` | 없음 | `{"status": "ok"}`을(를) 반환합니다. |
| `POST /api/v1/push` | Bearer | 샘플 및 주기 경계(사양 §6.3)를 병합합니다. 현재 주기 내에서 커서 또는 다른 백분율이 뒤로 가는 샘플은 삭제됩니다(저장된 딥도 삭제됨). 요청당 최대 50,000개의 샘플. |
| `GET /api/v1/pull` | Bearer | 전체 정식 상태(사양 §6.4)를 반환합니다. |

전체 계약은 [`dev/sync-server-implementation-plan.md`](../dev/sync-server-implementation-plan.md)에 있습니다.

## 백업 및 복원

**백업** 페이지는 두 가지 종류의 zip을 처리합니다.

- **CursorPace 앱 백업**
  - **앱 백업 내보내기**는 `cursorpace-backup-<stamp>.zip`(`manifest.json`, `settings.json`, `usage-samples.json`)를 다운로드합니다.
  - **앱 백업 가져오기**는 앱에서 생성된 ZIP 파일을 허용합니다. 기본적으로 사용량 샘플과 청구 주기 데이터를 단일 트랜잭션으로 대체합니다. 병합 옵션을 선택하여 푸시와 동일한 규칙을 사용하여 샘플(첫 번째 작성자 우선)과 주기 경계를 통합합니다. 여기에는 주기 내 감소분 삭제가 포함됩니다. API 토큰은 변경되지 않습니다.
- **동기화 서버 백업**
  - **서버 백업 내보내기**는 `cursorpace-sync-backup-<stamp>.zip`(`manifest.json`, `sync.db`, `secret_key`)를 다운로드합니다.
  - **서버 백업 가져오기**는 데이터베이스, API 토큰, 관리자 비밀번호 및 세션 비밀을 대체합니다. 제출하기 전에 양식에서 확인하십시오.

## 개발

로컬 설정, 테스트, 이미지 빌드 및 릴리스 워크플로는 [`dev/DEVEL.md`](../dev/DEVEL.md)에 문서화되어 있습니다. 변경 사항은 [`dev/CHANGELOG.md`](../dev/CHANGELOG.md)에서 추적됩니다.

## 라이선스

저작권 © 2026, Waldemar Scudeller Jr.

[MIT 라이선스](../LICENSE)에 따라 릴리스되었습니다.
