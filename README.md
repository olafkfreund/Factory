<div align="center">

<img src="docs/assets/logo.svg" width="84" alt="Factory">

# Factory

Factory is an open, self-hosted pipeline that takes a card on a board through a reviewed plan,
code and independently run tests, with a person approving at the gates.

[Website](https://factory.freundcloud.com/) ·
[One run](https://factory.freundcloud.com/one-run/) ·
[Get started](https://factory.freundcloud.com/run-locally/) ·
[Blog](https://factory.freundcloud.com/blog/)

<img src="docs/assets/showcase/tour.gif" width="880" alt="A walk through the four portals: a card on the board, its reviewed plan, the build steps and the test verdicts">

<sub>One real card, recorded on a local copy with the data of the run of 30 December 2026.</sub>

</div>

---

AI agents write the plan, the code and the tests. A person approves the plan and merges the result.

This repository is the hub of the project. It holds what the services share: the website, the
contracts between the services, the coding standards, the CI scripts and the `factory` command line
tool. Each service has its own repository.

## Status on 2 January 2027

Between 28 December 2026 and 2 January 2027 the pipeline was given fourteen cards, each asking for a small,
complete app in an empty repository.

- **Works:** a card starts planning, an approved plan starts the build, a clean build opens a pull
  request and hands over to testing. Seven of the fourteen cards reached Done without help after the plan was approved.
  Six of them passed every check, and three were clean: every test accepted, no known fault (an app in Go, one in TypeScript, one
  in Rust). All eleven builds that were measured pass an acceptance test the pipeline never saw.
- **Needs a person:** approving the plan of a planned card (a card marked low or medium
  difficulty and moved straight to Ready is coded without a plan), answering a coder's question, deciding about a blocked
  card, merging the pull request. From AIFactory 3.30.3 on, a question that has a suggested answer
  and asks for no permission goes on with that answer after the time limit.
- **Not proven yet:** a clean run every time. Eight of the fourteen runs did not pass, and no Python app has had a clean
  run yet. No run deployed anything, and RFactory took no part in the runs.

The versions are on the release page of each service's repository.

## The five services

| Service | Its job |
|---|---|
| [PFactory](https://github.com/olafkfreund/PFactory) | Plans. Turns a brief into a plan with tasks, reviews it and waits for a person to approve. |
| [AIFactory](https://github.com/olafkfreund/AIFactory) | Codes. Builds the approved plan on its own branch and can open a pull request. |
| [TFactory](https://github.com/olafkfreund/TFactory) | Tests. Writes and runs its own tests against the build, apart from the coder. |
| [CFactory](https://github.com/olafkfreund/CFactory) | The cockpit. A board of cards; each card shows its plan, code and test stage. |
| [RFactory](https://github.com/olafkfreund/RFactory) | The voice way in. A bot that joins team calls, runs standups from the board and proposes changes that need approval. |

```
            card             plan            code             tests
CFactory ──────▶ PFactory ──────▶ AIFactory ──────▶ TFactory
   ▲                  a person approves the plan
   └── RFactory: the same board, from a team call
```

## See one run

[One run](https://factory.freundcloud.com/one-run/) follows one card, an uptime monitor called
Pulseboard, from the brief to the point where it stopped: the times, the plan, the code, the tests,
the cost, every step a person took, and a table of all fourteen runs. The code of each run is public,
for example [e2e-20261230-pulseboard](https://github.com/olafkfreund/e2e-20261230-pulseboard).

## Quick start

The `factory` command line tool talks to the services.

```bash
git clone https://github.com/olafkfreund/Factory && cd Factory
nix run .#factory -- --help                # with Nix
uv tool install ./shared/factory-cli       # without Nix, installs `factory`
```

Give it the [addresses of your services](https://factory.freundcloud.com/run-locally/#factory-cli)
first. Then `factory doctor` (with Nix: `nix run .#factory -- doctor`) shows which of them answer.

To start the services themselves, follow
[Get started](https://factory.freundcloud.com/run-locally/).

## Repository layout

- `docs/`: the website at [factory.freundcloud.com](https://factory.freundcloud.com/) (Jekyll).
- `shared/`: code the services share, among it `factory-cli` (the `factory` tool),
  `factory-contracts`, `factory-common` and `factory-ui`.
- `apis/`, `contracts/`: the written interfaces between the services (OpenAPI, MCP, events) and the
  language descriptors.
- `standards/`: the code and CI baseline every service copies. Start with
  [`standards/README.md`](standards/README.md); CI comments cite
  [`coding-standards.md`](standards/coding-standards.md) by rule number.
- `scripts/`: the CI scripts. Several are copied into the service repositories, so fix them here.
- `intent/`, `spec/`, `plan/`: the why, what and how of each task, one
  `YYYY-MM-DD-<issue>-<slug>.md` per task.
- `tests/`, `verify/`: tests for the scripts, and the verification ledger.
- `techdocs/`, `mkdocs.yml`, `catalog-info.yaml`, `product-catalogs/`: Backstage catalog and docs.
- `review/`, `templates/`, `prototypes/`, `benchmarks/`: review checklists, a deploy template,
  experiments and benchmark data.

## How work is tracked

- Work that touches more than one service is an [issue here](https://github.com/olafkfreund/Factory/issues).
  Work on one service is an issue in its repository. One
  [project board](https://github.com/users/olafkfreund/projects/1) shows them all.
- In this repository, a task that has an issue or touches more than one file goes through `intent/`,
  `spec/` and `plan/`. Each is approved before the next is written, and all before any code changes.
- A design that was turned down is kept, with the reason, under `## Alternatives rejected` in its
  spec or RFC. Search before proposing one again:
  `git grep -n -A40 '^## .*Alternatives' spec docs/rfc`.

## Licence

This repository is under the [MIT licence](LICENSE). Each service carries its own licence file;
RFactory is under AGPL-3.0.
