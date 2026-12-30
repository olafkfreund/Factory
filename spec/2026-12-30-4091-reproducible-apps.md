---
status: approved
approved_digest: 2263136d1788e641
intent_digest: 37acc52b6af41530
issue: 4091
intent: intent/2026-12-30-4091-reproducible-apps.md
---

# Spec: an app the Factory builds runs the same on any computer

## Design

**One switch.** The contract's `environment.provisioning` gets an optional field
`committed: true`. PFactory sets it only for a plan that starts from an empty repository.
AIFactory and TFactory read the same field. Without it everything works as today, so
existing repositories and older tasks do not change.

**The flake holds the tools, the language lock holds the packages.** Today's generated
shell takes Python packages from nixpkgs, in other versions than the app asks for. With
`committed`, `generate_flake` (`scripts/nix_provisioner.py`, shared by copy with AIFactory
and TFactory) writes a shell with the pinned interpreter and package manager only, for
`x86_64-linux`, `aarch64-linux`, `x86_64-darwin` and `aarch64-darwin`. nixpkgs stays at the
commit that `generate_lock` knows, so `flake.lock` needs no network. The interpreter
always comes from Nix; the package manager may not download another one.

| Language | Lock file | Installed with |
|---|---|---|
| Python | `uv.lock` | `uv sync --locked --all-extras` |
| JavaScript, TypeScript | `package-lock.json` | `npm ci` |
| Go | `go.sum` | `go mod verify`, builds with `-mod=readonly` |
| Rust | `Cargo.lock` | `cargo --locked` |

Another language gets no `committed` field: the plan says that its packages are not
locked. That is an honest gap and not a silent one.

**AIFactory writes and commits.** Before the first task it writes `flake.nix` and
`flake.lock`. After the last code change and before the final checks it creates or updates
the language lock inside the flake's shell, runs the checks with the locked install, and
commits the files in the pull request. A build that cannot create the lock stops with the
package manager's message.

**TFactory only reads.** With `committed` it generates nothing. It takes a fresh checkout
of the commit under test and stops with the name of the file when `flake.nix`,
`flake.lock` or the language lock is missing, not in git, or out of date (the locked
install says so). Packages come from the lock, not from `pip install -r` or nixpkgs.
Files that TFactory needs for its own tests stay outside the app's locks.

**The report** gets an `environment` block: the commit, the SHA-256 of each lock file and
the runner image with its digest. The image is already set by digest in the cluster.

**Without Nix.** The build adds a `Dockerfile` that starts from the official `nixos/nix`
image, pinned by digest, and uses the same flake and locks. So there is one source of
versions. `docker build` and `docker run` give the app; one more documented command runs
its tests.

**Other computers.** The app's CI file runs the same locked install and tests on GitHub's
runners for Linux x64, Linux ARM64 and macOS. They are available to public repositories,
so the proof needs no computer of our own.

**Order of delivery.** The schema and generator here, then the readers in AIFactory and
TFactory, and PFactory's field last. Until PFactory sends it, nothing changes.

## Alternatives rejected

- **devenv**: decided in #4091.
- **Packages from nixpkgs or uv2nix**: nixpkgs has other versions than the app asks for;
  uv2nix adds a tool to trust and works for Python only.
- **An image that the Factory publishes for each app**: needs a registry, rights and
  cleaning up for every app. A pinned `Dockerfile` gives the same versions.
- **TFactory repairs a missing lock**: then the test would prove files that are not in
  the pull request.
- **Always on, without a switch**: it would put new files in repositories that did not
  ask for them.

## Risks

- The check job may not be able to write the lock back to the build's working copy. The
  first step of the plan tests this in the cluster before any code depends on it.
- The locked install needs the package index. A run without a network works only with a
  filled cache. The report says it when the install failed because of the network.
- A Nix image is larger than a slim Python image. It is for repeating results, not for
  production.
- Browser tests on macOS use other browser files than on Linux. The promise is the same
  versions, not the same files.

## Verification

- O1: tests in AIFactory for each language; the pull request of one real build has all files.
- O2: a test evaluates the generated flake for the four systems, for each language of the table.
- O3: TFactory tests with a missing, an untracked and an outdated lock; each stops and names the file.
- O4: a test on the report, and the report of the real build.
- O5: `docker build` and the app's tests in the container, on a computer without Nix.
- O6: the CI run of the real build is green on the three runners.
