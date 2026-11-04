# Servidor de Sincronização CursorPace

<p align="center">
  <img src="../app/static/cursor_pace.png" alt="CursorPace Sync Server" width="150">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <a href="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml"><img alt="Release workflow" src="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml/badge.svg"></a>
</p>

Um servidor leve que permite que várias instâncias de desktop do [CursorPace](https://github.com/wsj-br/CursorPace) compartilhem um conjunto de dados de uso canônico. Cada máquina envia suas amostras de uso e limites do ciclo de faturamento, e recupera o estado mesclado.

<small id="lang-list">[English](../README.md) · [Português (Brasil)](./README.pt-BR.md) · [Deutsch](./README.de.md) · [Español](./README.es.md) · [Français](./README.fr.md) · [हिन्दी](./README.hi.md) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [简体中文](./README.zh-Hans.md) · [繁體中文](./README.zh-Hant.md)</small>

## Conteúdo

- [Recursos](#features)
- [Início rápido](#quick-start)
- [Configuração](#configuration)
- [Conectando aplicativos CursorPace](#connecting-cursorpace-apps)
- [Atualização](#upgrading)
- [Resumo da API](#api-summary)
- [Backup e restauração](#backup-and-restore)
- [Desenvolvimento](#development)
- [Licença](#license)

## Recursos

- Um conjunto de dados compartilhado por servidor; amostras de todas as máquinas são mescladas.
- Tokens Bearer por máquina, emitidos e revogados a partir da interface web de administração.
- Interface de administração para dispositivos, dados e backups, com um seletor de idioma.
- Importação e exportação do zip de backup do aplicativo CursorPace e um snapshot completo do servidor.
- Contêiner Docker único, armazenamento SQLite, sem serviços externos.

O servidor nunca se comunica com o Cursor. Clientes de desktop buscam o uso por conta própria e replicam apenas amostras e limites/histórico de ciclo.

> **Nota de segurança:** o servidor usa HTTP simples e é destinado a uma LAN confiável. TLS está fora do escopo; coloque-o atrás do seu próprio proxy reverso se precisar.

## Início rápido

Requisitos: Docker com o plugin Compose.

A imagem publicada é `ghcr.io/wsj-br/cursorpace-syncserver` (tags de versão mais `latest`). `production.yml` o executa sem uma compilação local, mantém o banco de dados SQLite e a chave de sessão em um volume `/data` nomeado, e reinicia o contêiner após uma reinicialização do host ou do Docker.

1. No diretório de implantação no servidor, baixe o arquivo Compose:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/wsj-br/CursorPace-SyncServer/main/production.yml \
     -o cursorpace-syncserver.yml
   ```

2. Opcionalmente, crie `.env` ao lado dele para fixar uma versão e/ou alterar a porta do host:

   ```dotenv
   CURSORPACE_VERSION=1.2.3
   SYNC_PORT=7050
   ```

3. Puxe e inicie:

   ```bash
   docker compose -f cursorpace-syncserver.yml pull
   docker compose -f cursorpace-syncserver.yml up -d
   docker compose -f cursorpace-syncserver.yml ps
   ```

4. Abra `http://server:7050/login` (ou seu `SYNC_PORT`) e faça login com a
   senha padrão `cursorpace01`. Você deve escolher uma nova senha de administrador
   imediatamente.

## Configuração

| Variável | Obrigatório | Padrão | Significado |
|---|---|---|---|
| `CURSORPACE_VERSION` | não | `latest` | Tag da imagem do Compose de produção. Fixe uma tag de lançamento para atualizações reproduzíveis. |
| `SYNC_PORT` | não | `7050` | Porta do host do Compose de produção. |
| `DATA_DIR` | não | `/data` | Contém `sync.db` e o arquivo de sessão `.secret_key`; mantenha-o em um volume. |
| `PORT` | não | `7050` | Porta de escuta do contêiner. |

Na primeira inicialização, o servidor armazena um hash da senha de administrador padrão e escreve
um segredo de sessão aleatório em `$DATA_DIR/.secret_key` (modo `0600`) se ausente.

O cabeçalho de administração e a tela de login incluem um seletor de **Idioma**. `?lang=` e
o cookie `cursorpace_lang` escolhem entre as localidades em
`app/locales/ui-languages.json`. O texto de erro da API de push/pull permanece em inglês.

## Conectando aplicativos CursorPace

1. Em **Tokens**, crie um token de API por máquina e copie-o quando for exibido.
2. Nas Configurações de cada aplicativo CursorPace, defina a URL de sincronização para `http://server:7050`
   (use seu `SYNC_PORT` se for diferente) e cole o token dessa máquina.

## Atualizando

Defina o `CURSORPACE_VERSION` desejado em `.env` e execute os comandos pull e `up -d`
de [Início rápido](#quick-start). O volume nomeado mantém `sync.db`,
tokens, amostras, dados de ciclo e o segredo da sessão entre as atualizações.

## Resumo da API

Caminho base `/api/v1`. Rotas autenticadas precisam de `Authorization: Bearer <token>`.

| Método e caminho | Autenticação | Descrição |
|---|---|---|
| `GET /healthz` | nenhum | Retorna `{"status": "ok"}`. |
| `POST /api/v1/push` | Bearer | Mescla amostras e limites de ciclo (espec. §6.3). Dentro do ciclo atual, uma amostra cujo cursor ou outra porcentagem retrocede é descartada (e uma queda armazenada é excluída). Máximo de 50.000 amostras por requisição. |
| `GET /api/v1/pull` | Bearer | Retorna o estado canônico completo (espec. §6.4). |

O contrato completo está em [`dev/sync-server-implementation-plan.md`](../dev/sync-server-implementation-plan.md).

## Backup e restauração

A página de **Backup** lida com dois tipos de zip:

- **Backup do aplicativo CursorPace**
  - **Exportar backup do aplicativo** baixa `cursorpace-backup-<stamp>.zip`
    (`manifest.json`, `settings.json`, `usage-samples.json`).
  - **Importar backup do aplicativo** aceita zips produzidos pelo aplicativo. Por padrão, ele substitui amostras de uso e dados do ciclo de faturamento em uma única transação. Selecione a opção de mesclagem para unir amostras (o primeiro a gravar vence) e limites de ciclo usando as mesmas regras de push, incluindo a remoção de diminuições dentro do ciclo. Os Tokens de API não são alterados.
- **Backup do servidor de sincronização**
  - **Exportar backup do servidor** baixa `cursorpace-sync-backup-<stamp>.zip`
    (`manifest.json`, `sync.db`, `secret_key`).
  - **Importar backup do servidor** substitui o banco de dados, os Tokens de API, a senha de administrador e o segredo da sessão. Confirme no formulário antes de enviar.

## Desenvolvimento

A configuração local, testes, builds de imagem e fluxos de trabalho de lançamento estão documentados em
[`dev/DEVEL.md`](../dev/DEVEL.md). As alterações são rastreadas em
[`dev/CHANGELOG.md`](../dev/CHANGELOG.md).

## Licença

Direitos autorais © 2026, Waldemar Scudeller Jr.

Lançado sob a [Licença MIT](../LICENSE).
