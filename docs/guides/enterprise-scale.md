---
layout: default
title: Enterprise scale
permalink: /guides/enterprise-scale/
---

# Enterprise scale

When several teams share Factory, decide how you will scope projects, run workers and retain evidence before you add more repositories.

## Capabilities

| Concern | Available option |
|---|---|
| Concurrency | AIFactory supports Kubernetes Job execution. Its chart can also scale API replicas when Redis is configured. |
| Tenancy | CFactory’s multi-tenant mode is opt-in. Repository connections and board cards can be scoped to a tenant. |
| Evidence | CFactory records confirmed cockpit actions and provides an audit chain report. Test evidence remains with the verification run in TFactory. |

## Concurrency: what actually limits you

Check the worker queue and workspace storage before changing replica counts. If workers on different nodes need to mount the same workspace volume, check that the configured storage class supports shared access. AIFactory’s chart leaves autoscaling off by default.

## Tenancy

In a multi-tenant CFactory deployment, configure the project and its repository connections for the tenant that owns them. Check that you can select the project and that its cards point to the intended repositories.

## Evidence and audit

Open **Audit** in CFactory to see recorded cockpit actions. Use the card’s stage attempts to find the plan, branch and verification run. Open the TFactory report and acceptance ledger for the results of individual checks.

If your deployment exports audit records, check its own export schedule and retention. Check that the last planned export completed.

## Operating at scale: the failures worth instrumenting

- Watch for builds still marked active after the worker exits. AIFactory’s `GET /api/maintenance/stale-tasks` report identifies candidates. A task awaiting review can legitimately stay open.
- Compare the running version with the revision you intended to deploy.
- For any scheduled export or maintenance job you configured, track when it last completed.

## Next

- [Testing scenarios]({{ '/guides/testing/' | relative_url }})
- [Cloud development]({{ '/guides/cloud-development/' | relative_url }})
