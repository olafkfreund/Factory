#!/usr/bin/env bash
# record.sh <owner/repo> <output dir> [minutes]: save the state of one public project's run, read-only.
#
# Reads the four portals through kubectl (KUBECTL can hold another command) once a minute and commits what
# changed to a git repository in the output dir. Only this project's files and rows are read: no connections,
# settings, tokens or other projects. The recording stays local; capture pictures from it with up.sh.
set -uo pipefail
repo=$1 out=$2 minutes=${3:-240}
[[ $repo =~ ^[A-Za-z0-9_-]+/[A-Za-z0-9._-]+$ ]] || { echo "not an owner/repo: $repo" >&2; exit 2; }
slug=${repo/\//-}
K=${KUBECTL:-kubectl -n factory}
mkdir -p "$out" && cd "$out" || exit 1
[ -d .git ] || git init -q .

# shellcheck disable=SC2086  # KUBECTL is a command with arguments
pod() { local app=$1; shift; timeout 50 $K exec "deploy/$app" -c "$app" -- "$@" </dev/null 2>/dev/null; }

files() { # app, shell command that prints the paths below ~/.<app> to save
    local app=$1 tmp
    tmp=$(mktemp -d "$out/.new.XXXX")
    if pod "$app" sh -c "cd ~/.$app && tar -cf - --exclude=.git --exclude=node_modules \$($2)" | tar -xf - -C "$tmp" 2>/dev/null &&
        [ -n "$(ls -A "$tmp")" ]; then
        rm -rf "${out:?}/$app" && mv "$tmp" "$out/$app"
    else
        rm -rf "$tmp"
    fi
}

rows() {
    pod cfactory python3 -c '
import json, os, sqlite3, sys
db = sqlite3.connect("file:" + os.path.expanduser("~/.cfactory/cfactory.db") + "?mode=ro", uri=True)
db.row_factory = sqlite3.Row
def q(sql, *args): return [dict(r) for r in db.execute(sql, args)]
repos = q("select id,project,default_labels,aifactory_project_id from git_repository where project=?", sys.argv[1])
cards = [c for r in repos for c in q("select * from cards where repository_id=? and deleted_at is null", r["id"])]
keys = {c["correlation_key"] for c in cards}
items = [w for k in keys for w in q("select * from work_items where correlation_key=?", k)]
print(json.dumps({"repos": repos, "cards": cards, "work_items": items}, default=str, indent=1))' "$repo" >rows.tmp &&
        [ -s rows.tmp ] && mkdir -p cfactory && mv rows.tmp cfactory/rows.json
    rm -f rows.tmp
}

once() {
    files aifactory "ls -d workspaces/$slug" &
    files pfactory "grep -rlF '\"$repo\"' plan-sessions" &
    files tfactory "ls -d workspaces/$slug; python3 -c 'import json;print(*[\"workspaces/\"+k for k,v in json.load(open(\"projects.json\")).items() if \"$slug\" in v.get(\"aliases\",[])])'" &
    rows &
    wait
    git add -A aifactory pfactory tfactory cfactory 2>/dev/null
    git diff --cached --quiet || git -c user.name=recorder -c user.email=recorder@localhost commit -qm "$(date -u +%FT%TZ)"
}

for ((i = 0; i < minutes; i++)); do
    start=$SECONDS
    once
    left=$((60 - SECONDS + start))
    ((i + 1 < minutes && left > 0)) && sleep "$left"
done
git log --oneline | wc -l
