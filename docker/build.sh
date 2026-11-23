#!/usr/bin/env bash
set -euo pipefail

raiz=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
imagen=${1:-lydarr:dev}
zona=${TZ:-$(readlink /etc/localtime 2>/dev/null | sed "s:.*/zoneinfo/::")}
zona=${zona:-UTC}

VERSION_BUILD=$(TZ=$zona date +%Y.%m.%d.%H%M)
BUILD_DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ)
GIT_SHA=$(git -C "$raiz" rev-parse --short=7 HEAD)
VERSION_TAG=$(git -C "$raiz" describe --tags --exact-match HEAD 2>/dev/null || echo "")

docker build \
    --platform linux/amd64 \
    -f "$raiz/docker/Dockerfile" \
    --build-arg VERSION_BUILD="$VERSION_BUILD" \
    --build-arg GIT_SHA="$GIT_SHA" \
    --build-arg VERSION_TAG="$VERSION_TAG" \
    --build-arg BUILD_DATE="$BUILD_DATE" \
    -t "$imagen" \
    "$raiz"
