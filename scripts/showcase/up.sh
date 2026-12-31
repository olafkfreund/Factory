#!/usr/bin/env bash
# up.sh <work dir> <recording>: run the released portals on 127.0.0.1 with one recorded project. Ctrl+C stops them.
#
# Ports: AIFactory 4101, PFactory 4114, TFactory 4103, CFactory 4110 (API 4111). Sign-in is off, which the portals
# allow on 127.0.0.1 only. Each process sees an empty /home with its own folder, so no real settings, sign-ins or
# tokens are in reach, and a clean environment.
set -euo pipefail
work=$(realpath "$1") recording=$(realpath "$2") here=$(cd "$(dirname "$0")" && pwd)
home=$work/home
mkdir -p "$work/log" "$home/cfactory/.cfactory"
rm -f "$home/cfactory/.cfactory/"*
python3 -I "$here/load.py" "$recording" "$home"
uv_python=$(dirname "$(dirname "$(dirname "$(realpath "$work/env/CFactory/bin/python")")")")
for port in 4101 4103 4110 4111 4114; do
    ! (: <"/dev/tcp/127.0.0.1/$port") 2>/dev/null || { echo "port $port is in use" >&2; exit 2; }
done
trap 'kill $(jobs -p) 2>/dev/null; wait' EXIT

run() { # app, repository, folder, NAME=value..., -- command
    local app=$1 repo=$2 folder=$3 envs=(); shift 3
    while [ "$1" != -- ]; do envs+=(--setenv "${1%%=*}" "${1#*=}"); shift; done; shift
    exec bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --ro-bind "$work" "$work" --tmpfs /home --ro-bind "$uv_python" "$uv_python" --bind "$home/$app" /home/demo \
        --chdir "$work/src/$repo/$folder" --die-with-parent --clearenv --setenv HOME /home/demo --setenv LANG C.UTF-8 \
        --setenv PATH "$work/env/$repo/bin:/run/current-system/sw/bin:/usr/bin:/bin" "${envs[@]}" \
        "$work/env/$repo/bin/python" "$@" >"$work/log/$app.log" 2>&1
}
portal() { # app, repository, port
    run "$1" "$2" apps/web-server "PYTHONPATH=$work/src/$2/apps/backend" APP_HOST=127.0.0.1 "APP_PORT=$3" \
        APP_DISABLE_AUTH=true PFACTORY_PLAN_PERSIST=1 -- -m server.main
}
portal aifactory AIFactory 4101 &
portal pfactory PFactory 4114 &
portal tfactory TFactory 4103 &
run cfactory CFactory apps/backend CFACTORY_API_DEV_OPEN=true CFACTORY_IMPORT_POLL=false \
    CFACTORY_AIFACTORY_API_URL=http://127.0.0.1:4101 CFACTORY_PFACTORY_API_URL=http://127.0.0.1:4114 \
    CFACTORY_TFACTORY_API_URL=http://127.0.0.1:4103 -- -m uvicorn cfactory.app:app --host 127.0.0.1 --port 4111 &
"$work/env/capture/bin/python" "$here/pages.py" 4110 "$work/src/CFactory/pages" http://127.0.0.1:4111 >"$work/log/pages.log" 2>&1 &

up() { curl -sf -o /dev/null "http://127.0.0.1:$1"; }
for _ in $(seq 90); do
    up 4101/ && up 4114/ && up 4103/ && up 4111/health && up 4110/ && ready=1 && break
    sleep 1
done
[ "${ready:-}" ] && [ "$(jobs -rp | wc -l)" = 5 ] || { echo "not up, see $work/log" >&2; exit 1; }
python3 -I "$here/load.py" cards "$home/rows/rows.json" "$home/cfactory/.cfactory/cfactory.db"
echo READY
wait
