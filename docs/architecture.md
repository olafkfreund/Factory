---
layout: default
title: How it works
permalink: /architecture/
mermaid: true
---

# How it works

Factory takes a board card through planning, coding and independent testing. CFactory runs the sequence and keeps a record of each stage attempt.

## The path of a card {#the-parr-flow}

Older documents and some labels in the portals call this path PARR.

1. Create a card with acceptance criteria or import an issue into CFactory. Choose **Run all** on the card.
2. PFactory prepares a plan and runs its review checks. Open the plan, read the findings and approve it once it is ready.
3. CFactory sends the approved plan to AIFactory. AIFactory builds in a separate Git worktree on a branch and can open a pull request. Set up pull-request creation for the repository before running this path.
4. AIFactory hands the finished build to TFactory, and CFactory attaches that test run to the card. When the test stage is started from the card itself, CFactory sends the branch. TFactory runs tests against the acceptance criteria and records a verdict and evidence.
5. A failed stage blocks the card. Open the attempt to see what happened. Once you address the problem, **Run all** resumes at the first unfinished stage and skips completed stages.

```mermaid
flowchart TD
    Card["Create a card or import an issue"] --> Run["CFactory records stage attempts"]
    Run --> Plan["PFactory prepares a plan"]
    Plan --> Approval{"A person approves the plan"}
    Approval --> Build["AIFactory builds a branch and can open a pull request"]
    Build --> Test["TFactory tests the build branch"]
    Test -->|Pass| Review["Review the evidence and pull request"]
    Plan -->|Failed| Blocked["CFactory blocks the card"]
    Build -->|Failed| Blocked
    Test -->|Failed| Blocked
    Blocked -->|Run all skips completed stages| Run
```

## The gates

| Gate | What happens |
|---|---|
| Acceptance criteria | PFactory requires a checkable description of what the change should do. |
| Plan review | PFactory shows findings and readiness checks. A person approves the plan before CFactory dispatches the build on the planned path. |
| Build handoff | CFactory gets the signed task contract from PFactory. AIFactory checks it before using the approved-plan path. The builder works in a separate Git worktree. |
| Verification | TFactory records the tests it ran and links evidence to the criteria. A completion needs evidence before it counts as a pass. |
| Pull request | Review the diff and test results under your repository’s merge rules. AIFactory’s automatic merge setting is off by default. |

The board also exposes separate **Plan**, **Code** and **Test** actions. Moving a low- or medium-tier card to **Ready** starts with code. **Run all** includes planning on every tier. TFactory and PFactory can send correction requests when their handback switches are enabled. Sending is off by default.

## CFactory: the control tower

CFactory both dispatches and observes work. It stores the current attempt and its history on the card, reads upstream state, and also accepts completion events. The cockpit shows the state the services report, including a plan waiting for a person and a test that could not verify a criterion.

## The correlation key — the thread through everything

The correlation key lets the services join their records to the same work item. For an issue it includes the repository and issue number, so the same issue number in two repositories does not join the two. The stage attempt identifies a particular run. CFactory uses the event ID to recognize a retried delivery.

## The services

| Service | Part in the workflow |
|---|---|
| [PFactory]({{ '/pfactory/' | relative_url }}) | Prepares and reviews the plan. |
| [AIFactory]({{ '/aifactory/' | relative_url }}) | Implements the change on a branch. |
| [TFactory]({{ '/tfactory/' | relative_url }}) | Runs tests and records the verdict. |
| [CFactory]({{ '/cfactory/' | relative_url }}) | Holds the board, coordinates attempts and shows their results. |
| [RFactory]({{ '/rfactory/' | relative_url }}) | Joins the team call. It reads the board and relays approved changes through CFactory over MCP. |

## Canonical local port map

[Get started]({{ '/run-locally/' | relative_url }}#canonical-port-map) gives each service’s portal and API ports.

## Going deeper

- [RFC-0001 · Correlation keys and completion events]({{ '/rfc/correlation-key/' | relative_url }})
- [RFC-0001a · Completion evidence]({{ '/rfc/evidence-gates/' | relative_url }})
- [RFC-0002 · Task contract]({{ '/rfc/task-contract/' | relative_url }})
- [RFC-0005 · Build and test environments]({{ '/rfc/environment-provisioning/' | relative_url }})
- [RFC-0006 · Verification assurance]({{ '/rfc/verification-assurance/' | relative_url }})
- [RFC-0007 · Access for authenticated tests]({{ '/rfc/access-provisioning/' | relative_url }})
- [RFC-0009 · CI-gated merge design]({{ '/rfc/ci-gated-auto-merge/' | relative_url }})
- [RFC-0010 · Planning over an existing repository]({{ '/rfc/code-aware-planning/' | relative_url }})
- [RFC-0020 · Board sync and pipeline actions]({{ '/rfc/multi-provider-git-integration/' | relative_url }})
- [All RFCs]({{ '/rfc/' | relative_url }})
