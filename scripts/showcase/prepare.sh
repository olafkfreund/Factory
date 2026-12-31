#!/usr/bin/env bash
# prepare.sh <work dir>: the released code, web pages and Python environments the capture needs.
#
# Code comes from each product's origin/main, web pages from the images that run now, so a picture shows the
# released version. Needs the product checkouts next to this one, kubectl, uv and git.
set -euo pipefail
work=$(mkdir -p "$1" && realpath "$1")
# Folders below are replaced, so only an empty folder or one made here will do.
[ -e "$work/.showcase" ] || [ -z "$(ls -A "$work")" ] || { echo "not empty: $work" >&2; exit 2; }
touch "$work/.showcase"
here=$(cd "$(dirname "$0")/../.." && pwd)
repos=${REPOS:-$(dirname "$(git -C "$here" rev-parse --path-format=absolute --git-common-dir)")/..}
K=${KUBECTL:-kubectl -n factory}
mkdir -p "$work/src" "$work/env"

code() { # repository
    git -C "$repos/$1" fetch -q origin main
    rm -rf "${work:?}/src/$1" && mkdir -p "$work/src/$1"
    git -C "$repos/$1" archive origin/main | tar -xf - -C "$work/src/$1"
    git -C "$repos/$1" rev-parse origin/main >"$work/src/$1.commit"
}
env_() { # repository, requirements files
    local repo=$1 args=() f; shift
    for f in "$@"; do args+=(-r "$work/src/$repo/$f"); done
    [ -d "$work/env/$repo" ] || uv venv -q -p 3.12 "$work/env/$repo"
    uv pip install -q -p "$work/env/$repo/bin/python" "${args[@]}"
}
portal() { # repository, deployment
    code "$1"
    # shellcheck disable=SC2086  # KUBECTL is a command with arguments
    $K exec "deploy/$2" -c "$2" -- tar -cf - static </dev/null | tar -xf - -C "$work/src/$1/apps/web-server"
    env_ "$1" apps/backend/requirements.txt apps/web-server/requirements.txt
}
cockpit() {
    code CFactory
    mkdir -p "$work/src/CFactory/pages"
    # shellcheck disable=SC2086
    $K exec deploy/cfactory-frontend -- tar -C /usr/share/nginx/html -cf - . </dev/null | tar -xf - -C "$work/src/CFactory/pages"
    env_ CFactory apps/backend/requirements.txt
}
capture() {
    [ -d "$work/env/capture" ] || uv venv -q -p 3.12 "$work/env/capture"
    uv pip install -q -p "$work/env/capture/bin/python" playwright starlette uvicorn httpx websockets
}
pids=()
portal AIFactory aifactory & pids+=($!)
portal PFactory pfactory & pids+=($!)
portal TFactory tfactory & pids+=($!)
cockpit & pids+=($!)
capture & pids+=($!)
ok=1
for p in "${pids[@]}"; do wait "$p" || ok=; done
[ "$ok" ]
