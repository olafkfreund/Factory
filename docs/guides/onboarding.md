---
layout: default
title: "Onboarding: from a card to a verified change"
permalink: /guides/onboarding/
---

# Onboarding

Take one small change through planning, building and testing. For this walkthrough, use a GitHub repository you can work in and a change you can verify with two or three clear checks.

## Before you start

Use [Get started]({{ '/run-locally/' | relative_url }}) for the local services, or ask your team for access to its portals. Connect the repository in CFactory. Use **Add Project** in AIFactory and TFactory to register the repository for building and testing. Then edit the repository in CFactory and select its **AIFactory project**: without that link, CFactory cannot send cards from this repository to the build. The [boards guide]({{ '/guides/boards/' | relative_url }}) covers repository connections.

## Step 1: confirm all four services answer

Run `factory doctor` using the [local API settings]({{ '/run-locally/' | relative_url }}#factory-cli), or the URLs your team provides. Check that each health endpoint answers before trying a card. PFactory, AIFactory and TFactory serve `/api/health`. CFactory serves `/health`.

## Step 2: register your project

Open the CFactory project and check that its board points to the intended source repository. If you have an existing issue, import it. Otherwise create a card in **Backlog**. Give it a title and select a tier. **Run all** includes planning at every tier.

## Step 3: write a spec PFactory will accept

Put the acceptance criteria in the card before starting the plan. For example:

```markdown
# Add a health endpoint

## Acceptance Criteria
- AC#1: GET /healthz returns 200.
- AC#2: The response body is {"status": "ok"}.
```

Choose **Run all**. Check that a plan attempt appears on the card.

## Step 4: review and approve the plan

Open the plan in PFactory. Read **Review** and **Readiness**, then use **Approval** when you agree with the plan. If it needs changes, revise it and run the review again before approving.

## Step 5: build

Go back to the card and follow the code attempt. Check the branch produced by the run. If pull-request creation is configured, open the pull request and review the diff. If a build waits in **Human Review**, open it in AIFactory and read the requested decision.

## Step 6: verify

Open the test attempt in TFactory. Read **Acceptance** to see which criteria have evidence and **Report** for the run summary. Use [Testing scenarios]({{ '/guides/testing/' | relative_url }}) to choose further checks for your project.

## Step 7: watch it in CFactory

Check the card’s plan, code and test attempts. A failed stage blocks the card. Read the failed attempt, address the cause and choose **Run all** to continue after the completed stages.

## What to do when a step does not behave

1. Read the failed attempt or the waiting reason on the card.
2. Check the upstream service is reachable and the card points at the intended repository.
3. Check that the build produced a branch and that TFactory can use it.

## Next

- [Working as a team]({{ '/guides/teams/' | relative_url }})
- [Boards and work items]({{ '/guides/boards/' | relative_url }})
