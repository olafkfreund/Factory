---
layout: default
title: Working as a team
permalink: /guides/teams/
---

# Working as a team

Agree who requests work, who approves plans and who reviews pull requests.

## Where humans are in the loop

| Gate | Who acts | What you see while it waits |
|---|---|---|
| Plan approval | Plan approver | PFactory shows the plan awaiting review. |
| Build review | Build reviewer, when the task asks for one | AIFactory shows `human_review`. |
| Merge | Repository reviewer or maintainer | The pull request stays open under the repository’s rules. |

An approved plan lets the planned build proceed. Review the pull request separately using the repository’s review rules and the test evidence from TFactory.

## Roles

- The **requester** files the card and writes the acceptance criteria.
- The **approver** checks the plan against the criteria and approves it in PFactory.
- The **reviewer** reads the diff and verification evidence before deciding what to merge.

If your team uses RFactory, its approver role also controls proposed board changes and screen sharing during a call. See [RFactory]({{ '/rfactory/' | relative_url }}).

## Acceptance criteria are the contract

The requester writes the criteria. TFactory uses them to decide what to verify. Give each criterion an observable result:

```markdown
## Acceptance Criteria
- AC#1: GET /healthz returns 200 within 500 ms.
- AC#2: The response body is {"status": "ok"}.
- AC#3: An unauthenticated request returns 401.
```

## Reading the cockpit honestly

| You see | What to look up |
|---|---|
| The plan is waiting | Read the PFactory review findings or the approval request. |
| The build is in `human_review` | Open the task and read the requested decision. |
| A stage failed | Read the attempt before resuming the card. |
| A build still shows active after its worker exited | Use AIFactory’s `GET /api/maintenance/stale-tasks` report. |

AIFactory’s stale-task report looks for work without a live worker. It excludes
tasks awaiting human review. The default idle threshold is four hours. The
`POST /api/maintenance/stale-tasks/reap` endpoint defaults to a dry run. A reap
requested with `dry_run=false` marks the identified tasks as cancelled.

## Conventions worth agreeing early

- Use one card for one goal. Its correlation key joins the plan, build and test records.
- Agree who can set the tier. Moving a card to **Ready** starts planning on a hard tier and starts code on low or medium.
- Write the acceptance criteria before starting the plan and read the verification evidence before merging.

## Next

- [Boards and work items]({{ '/guides/boards/' | relative_url }})
- [Testing scenarios]({{ '/guides/testing/' | relative_url }})
