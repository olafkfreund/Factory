---
status: approved
approved_digest: 61b925a6a931f234
intent_digest: eee767c961e791f2
issue: 4056
intent: intent/2026-12-23-4056-gitlab-exact-member.md
---

# Spec: GitLab check_permissions looks up the exact member

Decided by the manager on the owner's pre-approval of 2026-12-23.

## Design

All in `GitLabProvider.check_permissions`.

1. An empty name returns `none` with no request.
2. `GET /api/v4/users?username=<name>`. Accept only a 200 list with exactly one
   object whose `id` is an integer and whose `username` equals the name,
   ignoring case.
3. `GET /api/v4/projects/{project}/members/all/{user_id}`. This route includes
   inherited and invited-group members.
4. Accept only a 200 object with that `id`, `state` `active`,
   `membership_state` absent, null or `active`, the same `username`, and `expires_at` absent, null or an
   ISO date after today (UTC). Anything else in `expires_at` is `none`.
5. An integer `access_level` maps as before: 40 and up `admin`, 30 `write`,
   10 `read`, else `none`.
6. A non-200 logs a warning with the status code. The member 404 (not a
   member) stays quiet.
7. `httpx.HTTPError` and `ValueError` (bad JSON) log the error type and return
   `none`. Redirects stay off, so a 3xx is a non-200 and gives `none`.

### GitLab behaviour, and how it was checked

Read on 2026-12-24 from docs.gitlab.com and the `master` source on gitlab.com,
through a summarising fetch tool. No GitLab instance was contacted.

- `username=`: the users API doc says "Get a single user with a specific
  username" and "Username search is case-insensitive". It does not say
  "exact". The source does: `scope :by_username` is `iwhere(username: ...)`
  in `app/models/user.rb`, an exact case-insensitive match.
- `state` on a member: present. `API::Entities::Member` merges `UserBasic`,
  which exposes `state`. It is the state of the **account**, not of the
  membership.
- `membership_state`: added by the Enterprise entity
  (`ee/lib/ee/api/entities/member.rb`). Within one row type the members finder sorts awaiting rows
  after active ones but does not remove them, so `state: active` alone would
  accept a member who is still awaiting a seat.
- Expiry: the members guide says access ends on the expiration date. Expired
  rows are removed by a daily job (`RemoveExpiredMembersWorker`), and the
  members finder shows no expiry filter, so a row may still be listed for a
  while. Hence the `expires_at` check.

Not verified: the live response of either route; what `members/all/{id}`
returns for an expired membership (not documented); older self-managed
versions; the expiry of a group share, which the member object may not show.

### Comparison with PFactory

PFactory `apps/backend/plan/stage_policy.py` (`origin/dev`, b90825bf,
`verify_bound_approval`) already asks `members/all/{user_id}` with the comment
author's id and checks `id` and `username`. It reads no `state`,
`membership_state` or `expires_at`. `check_permissions` gets a name, not an id,
so it needs the `users?username=` call first. PFactory is not changed here.

## Alternatives rejected

- Filter the `query=` results for the exact name: the list is paged, so the
  right member can be missed, and it needs a paging loop.
- Page through all of `members/all`: many requests for one answer.
- Raise on failure: the issue asks for `none`.
- Skip the `membership_state` and `expires_at` checks: both leave a member
  without access reading as active.

## Risks

- Two requests instead of one, and the member lookup is rate limited by GitLab.
  A 429 gives `none`.
- A GitLab outage, a bad token or a rate limit now reads as `none` rather than
  an exception. The warning log tells them apart from "no access".
- `members/all` keeps one row per user: a project row before a group row, then
  active before awaiting (`distinct_on` in `members_finder.rb`). An expired or
  awaiting direct row can therefore hide an active group row. That user reads
  as `none`, which fails closed.
- `expires_at` is compared with the UTC date; an instance in another time zone
  can differ for some hours on the last day.
- An account with `locked: true` (temporary sign-in lock) still counts.
- No product reads the GitLab answer today, so nothing that works now stops.

## Verification

- O1: `tests/test_gitlab_check_permissions.py`, exact member, level mapping and similar-name cases.
- O2: the same file, the `none` cases.
- O3: the paragraph in `docs/dev/provider-capability-matrix.md`.
