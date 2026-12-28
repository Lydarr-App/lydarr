#!/usr/bin/env bash
set -euo pipefail

raiz=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
imagen=${1:-lydarr:dev}
zona=${TZ:-$(readlink /etc/localtime 2>/dev/null | sed "s:.*/zoneinfo/::")}
zona=${zona:-UTC}

if [[ $imagen == ghcr.io/lydarr-app/* ]]; then
    no_publica() {
        echo "build.sh: $imagen is a public image, and $1" >&2
        exit 1
    }
    origen=$(git -C "$raiz" config --get remote.origin.url 2>/dev/null || echo "")
    [[ ${origen,,} =~ ^(https://([^@/]+@)?|ssh://git@|git@)github\.com[:/]lydarr-app/lydarr(\.git)?$ ]] ||
        no_publica "this is not the public repository: origin is '$(sed 's#://[^/]*@#://#' <<<"${origen:-none}")'."
    [[ -z $(git -C "$raiz" status --porcelain) ]] ||
        no_publica "the working tree has uncommitted changes."
    declarada=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$raiz/backend/app/__init__.py")
    etiqueta=$(git -C "$raiz" describe --tags --exact-match HEAD 2>/dev/null || echo "")
    [[ -n $declarada && $etiqueta == "v$declarada" ]] ||
        no_publica "HEAD must carry the tag v$declarada, and it has '${etiqueta:-none}'."
    for privado in CLAUDE.md docs backend/tests; do
        [[ ! -e $raiz/$privado ]] ||
            no_publica "$privado is here, and it never goes public."
    done
fi

VERSION_BUILD=$(TZ=$zona date +%Y.%m.%d.%H%M)
BUILD_DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ)
GIT_SHA=$(git -C "$raiz" rev-parse --short=7 HEAD)
VERSION_TAG=$(git -C "$raiz" describe --tags --exact-match HEAD 2>/dev/null || echo "")

docker build \
    --platform linux/amd64 \
    --provenance=false \
    -f "$raiz/docker/Dockerfile" \
    --build-arg VERSION_BUILD="$VERSION_BUILD" \
    --build-arg GIT_SHA="$GIT_SHA" \
    --build-arg VERSION_TAG="$VERSION_TAG" \
    --build-arg BUILD_DATE="$BUILD_DATE" \
    -t "$imagen" \
    "$raiz"
