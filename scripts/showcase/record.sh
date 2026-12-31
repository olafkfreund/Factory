#!/usr/bin/env bash
# record.sh <owner/repo> <output dir> [minutes]: save the state of one public project's run, read-only.
#
# Reads the four portals through kubectl (KUBECTL can hold another command) once a minute and commits what
# changed to a git repository in the output dir. Only this project's files and rows are read: no connections,
# settings, tokens or other projects. A round is saved only when all four answered and none of it looks like a
# credential. The recording stays local; capture pictures from it with up.sh.
set -uo pipefail
repo=$1 minutes=${3:-240} here=$(cd "$(dirname "$0")" && pwd)
[[ $repo =~ ^[A-Za-z0-9_-]+/[A-Za-z0-9._-]+$ ]] || { echo "not an owner/repo: $repo" >&2; exit 2; }
[ "$(curl -s -o /dev/null -w '%{http_code}' "https://github.com/$repo")" = 200 ] || { echo "not public: $repo" >&2; exit 2; }
out=$(mkdir -p "$2" && realpath "$2")
if [ -e "$out/.recording" ]; then
    [ "$(cat "$out/.recording")" = "$repo" ] || { echo "$out records another project" >&2; exit 2; }
elif [ -n "$(ls -A "$out")" ]; then
    echo "not empty: $out" >&2; exit 2
else
    git init -q "$out" && echo "$repo" >"$out/.recording"
fi
new=$out/.git/round
slug=${repo/\//-}
K=${KUBECTL:-kubectl -n factory}

# shellcheck disable=SC2086  # KUBECTL is a command with arguments
pod() { local app=$1; shift; timeout 50 $K exec "deploy/$app" -c "$app" -- "$@" </dev/null 2>/dev/null; }

# Python for the pod: a tar of the project's own folders below ~/.<app>, regular files only.
TAR='
import json, os, sys, tarfile
app, repo, slug = sys.argv[1:]
os.chdir(os.path.expanduser("~/." + app))
if app == "pfactory":
    def own(p):
        try: return json.load(open(p)).get("repo") == repo
        except (OSError, ValueError): return False
    paths = [p for p in (f"plan-sessions/{n}" for n in os.listdir("plan-sessions") if n.endswith(".json")) if own(p)]
else:
    paths = ["workspaces/" + slug]
    if app == "tfactory":
        known = json.load(open("projects.json"))
        paths += ["workspaces/" + k for k, v in known.items() if slug in v.get("aliases", [])]
SKIP = {".git", "node_modules", ".env", ".venv", "__pycache__"}
def keep(m): return m if (m.isdir() or m.isfile()) and os.path.basename(m.name) not in SKIP else None
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
    for p in paths:
        if os.path.exists(p): tar.add(p, filter=keep)
'
ROWS='
import json, os, sqlite3, sys
db = sqlite3.connect("file:" + os.path.expanduser("~/.cfactory/cfactory.db") + "?mode=ro", uri=True)
db.row_factory = sqlite3.Row
def q(sql, *args): return [dict(r) for r in db.execute(sql, args)]
repos = q("select id,project,default_labels,aifactory_project_id from git_repository where project=?", sys.argv[1])
cards = [c for r in repos for c in q("select * from cards where repository_id=? and deleted_at is null", r["id"])]
keys = {c["correlation_key"] for c in cards if c["correlation_key"]}
items = [w for k in keys for w in q("select * from work_items where correlation_key=?", k)]
print(json.dumps({"repos": repos, "cards": cards, "work_items": items}, default=str, indent=1))'

once() {
    local app pids=() ok=1
    rm -rf "$new" && mkdir -p "$new/cfactory"
    for app in aifactory pfactory tfactory; do
        mkdir "$new/$app"
        pod "$app" python3 -c "$TAR" "$app" "$repo" "$slug" | tar -xf - -C "$new/$app" & pids+=($!)
    done
    pod cfactory python3 -c "$ROWS" "$repo" >"$new/cfactory/rows.json" & pids+=($!)
    for app in "${pids[@]}"; do wait "$app" || ok=; done
    [ "$ok" ] && python3 -I "$here/load.py" check "$new" || return 1
    for app in aifactory pfactory tfactory cfactory; do rm -rf "${out:?}/$app" && mv "$new/$app" "$out/$app"; done
    git -C "$out" add -A
    git -C "$out" diff --cached --quiet ||
        git -C "$out" -c user.name=recorder -c user.email=recorder@localhost commit -qm "$(date -u +%FT%TZ)"
}

good=0
for ((i = 0; i < minutes; i++)); do
    start=$SECONDS
    if once; then good=$((good + 1)); else echo "$(date -u +%FT%TZ) round not saved" >&2; fi
    left=$((60 - SECONDS + start))
    ((i + 1 < minutes && left > 0)) && sleep "$left"
done
echo "$good of $minutes rounds saved"
[ "$good" -gt 0 ]
