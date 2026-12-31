---
layout: default
title: Get started
permalink: /run-locally/
---

# Get started

Run the services from their own repositories in a local development environment. Start CFactory and the plan, code and test services for the board workflow. Start RFactory when you want to use the team-call app.

There is no single command that starts everything yet. You need one terminal for each service you start and one for most web pages, and an account with a model provider.

## Factory CLI

From the [Factory repository](https://github.com/olafkfreund/Factory), use Nix with flakes enabled, or use uv with Python 3.11 or newer.

```bash
nix run .#factory -- --help
```

Or install the CLI on your path:

```bash
uv tool install ./shared/factory-cli
```

After starting the services below, point the CLI at your local APIs and run its checks:

```bash
export AIFACTORY_API_URL=http://127.0.0.1:3101
export PFACTORY_API_URL=http://127.0.0.1:3114
export TFACTORY_API_URL=http://127.0.0.1:3103
export CFACTORY_API_URL=http://127.0.0.1:3111
factory doctor
```

If you used Nix, run `nix run .#factory -- doctor` in the same shell. Doctor checks both the health endpoints and a read that needs configured access. See the [CLI reference](https://github.com/olafkfreund/Factory/tree/main/shared/factory-cli#configuration-and-keys) for access settings.

## Canonical port map

| Service | Browser | API |
|---|---|---|
| AIFactory | `3100` | `3101` |
| PFactory | `3115` | `3114` |
| TFactory | `3102` | `3103` |
| CFactory | `3110` | `3111` |
| RFactory | `8080` | `8080` |

## Start each service

### Start PFactory, AIFactory and TFactory

Use Git, Bash, `just`, Python 3.12 with `venv`, Node 24 or newer and npm 10 or newer. In each repository, run `just install` to install the backend and frontend dependencies. To run planning, building or tests, choose a model provider and finish its setup in the portal. The [recorded runs]({{ '/one-run/' | relative_url }}) used Claude models; coding and testing one small app came to about $10.

On NixOS, work inside the repository's own shell, which provides the system libraries the Python packages need: `nix-shell` in AIFactory, `nix develop` in PFactory and TFactory.

For AIFactory and PFactory, run these commands from the repository root:

```bash
just install
source apps/backend/.venv/bin/activate
python -m pip install -r apps/web-server/requirements.txt
PYTHONPATH=$PWD/apps/backend APP_HOST=127.0.0.1 just backend
```

In a separate terminal, run `just frontend` from the AIFactory repository. In the PFactory repository, point the frontend at the API port used by its backend recipe:

```bash
VITE_API_URL=http://127.0.0.1:3114 VITE_WS_URL=ws://127.0.0.1:3114 just frontend
```

In TFactory, the backend recipe expects a virtual environment in the web server directory. On a fresh copy, link it to the environment installed by the setup script:

```bash
just install
ln -s ../backend/.venv apps/web-server/.venv
APP_HOST=127.0.0.1 APP_CORS_ORIGINS=http://localhost:3102 just backend
```

TFactory’s `just frontend` uses port 3100. To run it alongside AIFactory, use the same npm script with port 3102:

```bash
npm --prefix apps/frontend-web run dev -- --port 3102
```

The three APIs serve `/api/health`. Use each portal’s sign-in flow to set up local access.

### Start CFactory

From the CFactory repository, enter its Nix development shell, then install the API and UI dependencies:

```bash
nix develop
just bootstrap
just ui-install
```

Start the API in that shell with the command in the next section. In a second development shell, run `just ui` and open `http://localhost:3110`.

#### Wire CFactory to the three services

Set the addresses and keys of the three services when starting the CFactory API. The PFactory override matches the port used by PFactory’s `just backend`.

```bash
CFACTORY_AIFACTORY_API_URL=http://127.0.0.1:3101 \
CFACTORY_PFACTORY_API_URL=http://127.0.0.1:3114 \
CFACTORY_TFACTORY_API_URL=http://127.0.0.1:3103 \
CFACTORY_AIFACTORY_TOKEN=<AIFactory key> \
CFACTORY_PFACTORY_TOKEN=<PFactory key> \
CFACTORY_TFACTORY_TOKEN=<TFactory key> \
PYTHONPATH=apps/backend apps/backend/.venv/bin/python -m uvicorn cfactory.app:app --host 127.0.0.1 --port 3111
```

The development shell opens the CFactory API without a sign-in. The command above therefore listens on this machine only. `just run` listens on every network interface: use it only on a network you trust.

The three services ask for a key by default. Create an API key in the settings of each portal and pass it as shown. Without keys the health checks answer, but a card cannot start a stage.

CFactory serves `/health`. Use the cockpit to check upstream connectivity. A board run also needs a repository that is connected to the board and linked there to its AIFactory project, and a workspace available to the build and test services. For the planned route, configure matching task-contract signing settings in PFactory and AIFactory. See the [task contract configuration]({{ '/rfc/task-contract/' | relative_url }}) and [board setup]({{ '/guides/boards/' | relative_url }}).

For stage completion webhooks, use `http://127.0.0.1:3111/api/events/completion` for
`PFACTORY_COMPLETION_WEBHOOK`, `AIFACTORY_COMPLETION_WEBHOOK` and
`TFACTORY_COMPLETION_WEBHOOK` when all services run on the same machine.

### Start RFactory

Use Node 22 or newer and npm. From the RFactory repository, install the local packages:

```bash
npm --prefix core ci --omit=dev
npm --prefix web ci --omit=dev
```

For a read-only local Git standup, use Git 2.45 or newer and the [local Git scope format](https://github.com/olafkfreund/RFactory#local-git). Set `RFACTORY_SCOPE_FILE` to that scope file and `RFACTORY_ALLOWED_EMAILS` to the member list. Run the web app behind an identity proxy. It listens on loopback.

```bash
PORT=8080 node web/server.js
```

For team calls, use the [RFactory operator guide](https://github.com/olafkfreund/RFactory/blob/main/docs/operator-guide.md) to configure a CFactory MCP source, project membership, approvers and the call runner. Calls use `RFACTORY_CALLS=1` and require the bot package (`npm --prefix bot ci --omit=dev`).
