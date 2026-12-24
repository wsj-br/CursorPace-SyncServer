#!/usr/bin/env bash
# Rebuild the local Docker image and recreate the cp-sync container.
#
# Stops cp-sync, builds a new image from this repository (same image tag as
# docker compose up --build), deletes the previous image, and starts the
# container again. Named volumes are kept, including the live /data volume
# when cp-sync is already present.
#
# Usage:
#   ./scripts/rebuild-docker.sh
#   ./scripts/rebuild-docker.sh --dry-run
#   ./scripts/rebuild-docker.sh --no-cache
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

CONTAINER="cp-sync"
COMPOSE_FILE="$ROOT/docker-compose.yml"
STATE_FILE="${TMPDIR:-/tmp}/cursorpace-sync-rebuild.runtime"
DRY_RUN=0
NO_CACHE=0

usage() {
  cat <<'EOF'
Usage: ./scripts/rebuild-docker.sh [options]

  --dry-run    Print planned steps; do not stop, delete, build, or start.
  --no-cache   Build the image without the Docker layer cache.
  -h, --help   Show this help.

Stops the cp-sync container if it exists, builds a new image from this
repository, deletes the previous image, and starts cp-sync again. The
container's /data volume is kept. If cp-sync is absent, the script builds
and starts the stack from docker-compose.yml.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --no-cache)
      NO_CACHE=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Error: unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

fail() {
  echo "Error: $*" >&2
  exit 1
}

run() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '  [dry-run]'
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  "$@"
}

require_docker() {
  if ! command -v docker >/dev/null 2>&1; then
    fail "Missing required command: docker"
  fi
  if ! docker compose version >/dev/null 2>&1; then
    fail "Docker Compose plugin is required (docker compose)."
  fi
  if ! docker info >/dev/null 2>&1; then
    fail "Cannot talk to the Docker daemon."
  fi
}

container_exists() {
  docker inspect "$CONTAINER" >/dev/null 2>&1
}

compose_image() {
  local image
  image="$(docker compose -f "$COMPOSE_FILE" config --images | head -n 1 | tr -d '[:space:]')"
  if [[ -z "$image" ]]; then
    fail "Could not read the sync image name from docker-compose.yml"
  fi
  printf '%s\n' "$image"
}

remove_image() {
  local ref="$1"
  if ! docker image inspect "$ref" >/dev/null 2>&1; then
    echo "  image $ref already gone"
    return 0
  fi
  if [[ "$DRY_RUN" -eq 1 ]]; then
    run docker image rm "$ref"
    return 0
  fi
  if ! docker image rm "$ref"; then
    echo "  warning: could not delete image $ref; continuing" >&2
  fi
}

save_runtime() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    return 0
  fi
  printf '%s\0' "$HOST_PORT" "${RUN_ARGS[@]}" >"$STATE_FILE"
}

load_runtime() {
  local -a saved=()
  if [[ ! -f "$STATE_FILE" ]]; then
    return 1
  fi
  mapfile -d '' -t saved <"$STATE_FILE"
  if [[ "${#saved[@]}" -lt 2 ]]; then
    return 1
  fi
  HOST_PORT="${saved[0]}"
  RUN_ARGS=("${saved[@]:1}")
  return 0
}

wait_for_health() {
  local host_port="$1"
  local i status
  for i in {1..30}; do
    status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$CONTAINER" 2>/dev/null || true)"
    if [[ "$status" == "healthy" ]]; then
      echo "cp-sync is healthy."
      return 0
    fi
    if [[ "$status" == "running" ]] && command -v curl >/dev/null 2>&1; then
      if curl -fsS "http://127.0.0.1:${host_port}/healthz" >/dev/null 2>&1; then
        echo "cp-sync is running and /healthz responded."
        return 0
      fi
    fi
    if [[ "$status" == "exited" || "$status" == "dead" ]]; then
      docker logs --tail 50 "$CONTAINER" >&2 || true
      fail "cp-sync exited before becoming healthy."
    fi
    sleep 1
  done
  docker logs --tail 50 "$CONTAINER" >&2 || true
  fail "Timed out waiting for cp-sync to become healthy."
}

require_docker

if [[ ! -f "$COMPOSE_FILE" ]]; then
  fail "docker-compose.yml not found in $ROOT"
fi

IMAGE="$(compose_image)"
HAD_CONTAINER=0
KEEP_RUNTIME=0
OLD_IMAGE_ID=""
OLD_IMAGE_NAME=""
HOST_PORT="7050"
declare -a RUN_ARGS=()

if docker image inspect "$IMAGE" >/dev/null 2>&1; then
  OLD_IMAGE_ID="$(docker image inspect --format '{{.Id}}' "$IMAGE")"
  OLD_IMAGE_NAME="$IMAGE"
fi

if container_exists; then
  HAD_CONTAINER=1
  KEEP_RUNTIME=1
  OLD_IMAGE_ID="$(docker inspect --format '{{.Image}}' "$CONTAINER")"
  OLD_IMAGE_NAME="$(docker inspect --format '{{.Config.Image}}' "$CONTAINER")"
  restart_policy="$(docker inspect --format '{{.HostConfig.RestartPolicy.Name}}' "$CONTAINER")"
  network_mode="$(docker inspect --format '{{.HostConfig.NetworkMode}}' "$CONTAINER")"

  mapfile -t PORT_LINES < <(
    docker inspect --format '{{range $port, $binds := .HostConfig.PortBindings}}{{range $binds}}{{$port}} {{.HostIp}} {{.HostPort}}{{"\n"}}{{end}}{{end}}' "$CONTAINER"
  )
  mapfile -t MOUNT_LINES < <(
    docker inspect --format '{{range .Mounts}}{{.Type}}|{{.Name}}|{{.Source}}|{{.Destination}}|{{.RW}}{{"\n"}}{{end}}' "$CONTAINER"
  )
  mapfile -t LABEL_LINES < <(
    docker inspect --format '{{range $k, $v := .Config.Labels}}{{$k}}={{$v}}{{"\n"}}{{end}}' "$CONTAINER"
  )
  mapfile -t ALIAS_LINES < <(
    docker inspect --format '{{range $name, $net := .NetworkSettings.Networks}}{{range $net.Aliases}}{{$name}} {{.}}{{"\n"}}{{end}}{{end}}' "$CONTAINER"
  )

  RUN_ARGS+=(--name "$CONTAINER")
  if [[ -n "$restart_policy" && "$restart_policy" != "no" ]]; then
    RUN_ARGS+=(--restart "$restart_policy")
  fi

  for line in "${PORT_LINES[@]}"; do
    [[ -z "$line" ]] && continue
    container_port="${line%% *}"
    rest="${line#* }"
    host_ip="${rest%% *}"
    host_port="${rest#* }"
    container_port="${container_port%/tcp}"
    if [[ -n "$host_ip" ]]; then
      RUN_ARGS+=(-p "${host_ip}:${host_port}:${container_port}")
    else
      RUN_ARGS+=(-p "${host_port}:${container_port}")
    fi
    if [[ "$container_port" == "7050" ]]; then
      HOST_PORT="$host_port"
    fi
  done

  for line in "${MOUNT_LINES[@]}"; do
    [[ -z "$line" ]] && continue
    IFS='|' read -r mount_type mount_name mount_source mount_dest mount_rw <<<"$line"
    mount_src="$mount_source"
    if [[ "$mount_type" == "volume" && -n "$mount_name" ]]; then
      mount_src="$mount_name"
    fi
    if [[ "$mount_rw" == "false" ]]; then
      RUN_ARGS+=(-v "${mount_src}:${mount_dest}:ro")
    else
      RUN_ARGS+=(-v "${mount_src}:${mount_dest}")
    fi
  done

  for line in "${LABEL_LINES[@]}"; do
    [[ -z "$line" ]] && continue
    RUN_ARGS+=(--label "$line")
  done

  if [[ -n "$network_mode" && "$network_mode" != "default" && "$network_mode" != "bridge" ]]; then
    RUN_ARGS+=(--network "$network_mode")
    for line in "${ALIAS_LINES[@]}"; do
      [[ -z "$line" ]] && continue
      alias_net="${line%% *}"
      alias_name="${line#* }"
      if [[ "$alias_net" == "$network_mode" && "$alias_name" != "$CONTAINER" ]]; then
        RUN_ARGS+=(--network-alias "$alias_name")
      fi
    done
  fi
  save_runtime
elif load_runtime; then
  KEEP_RUNTIME=1
  echo "Reusing saved $CONTAINER runtime from a previous rebuild."
fi

BUILD_ARGS=(docker compose -f "$COMPOSE_FILE" build)
if [[ "$NO_CACHE" -eq 1 ]]; then
  BUILD_ARGS+=(--no-cache)
fi
BUILD_ARGS+=(sync)

echo "CursorPace Sync Docker rebuild"
echo "  container: $CONTAINER"
echo "  image:     $IMAGE"
if [[ "$HAD_CONTAINER" -eq 1 ]]; then
  echo "  current:   ${OLD_IMAGE_NAME} (${OLD_IMAGE_ID})"
  echo "  volume:    keeping existing mounts"
elif [[ "$KEEP_RUNTIME" -eq 1 ]]; then
  echo "  current:   no existing $CONTAINER container"
  echo "  volume:    keeping saved mounts"
else
  echo "  current:   no existing $CONTAINER container"
fi

echo "1. Stop $CONTAINER"
if container_exists; then
  running="$(docker inspect --format '{{.State.Running}}' "$CONTAINER")"
  if [[ "$running" == "true" ]]; then
    run docker stop "$CONTAINER"
  else
    echo "  already stopped"
  fi
else
  echo "  no container to stop"
fi

echo "2. Build new image"
if [[ "$DRY_RUN" -eq 1 ]]; then
  run "${BUILD_ARGS[@]}"
else
  if ! "${BUILD_ARGS[@]}"; then
    if container_exists; then
      echo "Build failed; starting the previous $CONTAINER container again." >&2
      docker start "$CONTAINER" >/dev/null || true
    fi
    fail "Image build failed."
  fi
fi

echo "3. Delete old image"
if container_exists; then
  echo "   Remove container (volumes stay)"
  run docker rm "$CONTAINER"
fi

NEW_IMAGE_ID=""
if [[ "$DRY_RUN" -eq 0 ]]; then
  NEW_IMAGE_ID="$(docker image inspect --format '{{.Id}}' "$IMAGE")"
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  if [[ -n "$OLD_IMAGE_ID" ]]; then
    echo "  [dry-run] delete previous image $OLD_IMAGE_ID if the rebuild replaces it"
  else
    echo "  no previous image to delete"
  fi
elif [[ -n "$OLD_IMAGE_ID" && "$OLD_IMAGE_ID" != "$NEW_IMAGE_ID" ]]; then
  remove_image "$OLD_IMAGE_ID"
elif [[ -z "$OLD_IMAGE_ID" ]]; then
  echo "  no previous image to delete"
else
  echo "  rebuilt image matches the previous image id; nothing to delete"
fi

echo "4. Start $CONTAINER"
if [[ "$KEEP_RUNTIME" -eq 1 ]]; then
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '  [dry-run] docker run -d'
    printf ' %q' "${RUN_ARGS[@]}"
    printf ' %q\n' "$IMAGE"
  else
    docker run -d "${RUN_ARGS[@]}" "$IMAGE" >/dev/null
  fi
else
  run docker compose -f "$COMPOSE_FILE" up -d --no-build
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Dry run complete. No Docker state was changed."
  exit 0
fi

wait_for_health "$HOST_PORT"
rm -f "$STATE_FILE"
echo "Rebuild complete. cp-sync is using $IMAGE."
