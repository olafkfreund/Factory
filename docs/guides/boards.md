---
layout: default
title: "Boards and work items: GitHub, GitLab, Azure DevOps"
permalink: /guides/boards/
---

# Boards and work items

Use CFactory to manage the Factory card and its stages. Connect the repository if you also want to import and sync work items from the provider your team uses.

## What is supported today

| Provider | CFactory board |
|---|---|
| GitHub | Link and sync issues. |
| GitLab | Link and sync issues. |
| Azure DevOps | Link and sync work items. |
| Bitbucket Cloud | Code provider for pull requests, disabled by default. See the [Bitbucket guide]({{ '/guides/bitbucket-code-provider/' | relative_url }}). |
| Jira | Off by default (`CFACTORY_JIRA_ENABLED`) and not offered in the cockpit's provider list. RFactory has a separate Jira standup option. |
| Gitea | No CFactory board connection. |

## The model: one board, one thread

A linked work item and the Factory stage results share a correlation key. CFactory records stage attempts separately on the card, so another attempt keeps its own history.

Configure a connection in CFactory’s settings, add the repository, and select the connection’s repository in the project view. Use the board’s import action. Open issues arrive in **Backlog** and closed issues arrive as **Done**.

## Setting up GitHub

Use an `owner/repository` path. A deployment configured for GitHub App installation can connect through the app. The repository settings can also point issue imports at a different repository.

## Setting up GitLab

Use the full project path, including any nested groups, such as `group/subgroup/project`. A deployment configured for GitLab OAuth can start the connection from CFactory.

## Setting up Azure DevOps

Use the `organization/project/repository` path. Add it to an Azure DevOps connection in CFactory.

## Driving development from the board

1. Create a card or import an issue.
2. Add acceptance criteria and choose a tier. Import can copy a tier label such as `factory:hard`. An unlabelled issue can still be imported.
3. Choose **Run all** to plan, build and test at any tier. Moving a card to **Ready** starts planning for hard-tier cards and starts code for low- or medium-tier cards.
4. Approve a plan in PFactory when it is ready. Watch code and test attempts on the CFactory card.

## Issue comments

CFactory imports and refreshes issue discussion with the card. Check the import status if the discussion looks out of date.

## Common problems

**An issue never becomes a card.** Check the connection and which repository is selected for issue imports.

**An imported card did not start a build.** Import places open work in the backlog. To start it, choose **Run all** or set a tier and move it to **Ready**.
