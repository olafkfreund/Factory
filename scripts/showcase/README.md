# Showcase capture

Takes the pictures and clips on the website from a local copy of the released portals, loaded with one recorded public run.
The live portals are only read, and only that project's files and rows.

```bash
W=/some/work/folder
scripts/showcase/record.sh owner/repo $W/run 240   # during a run: its state, once a minute
scripts/showcase/prepare.sh $W                     # released code, pages and Python environments
scripts/showcase/up.sh $W $W/run                   # the copy on 127.0.0.1, until Ctrl+C
$W/env/capture/bin/python scripts/showcase/shots.py $W/out    # pictures
$W/env/capture/bin/python scripts/showcase/clips.py $W/clips  # clips, MP4 with a first picture
```

`git -C $W/run checkout <commit>` picks an earlier minute of the run.

Needs the product checkouts next to this one, `kubectl` access, `uv`, `bwrap` and Chromium. `load.py` replaces
home paths and internal addresses and refuses a file that looks like it holds a credential. That is a filter, not a
proof: look at every picture before it is published.
