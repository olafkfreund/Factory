---
layout: default
title: One run
permalink: /one-run/
---

# One run: Pulseboard

One card on the board asked for Pulseboard, a small service that watches web addresses and records
every outage. This page follows that card through the pipeline on 30 December 2026: what the
services did, where a person stepped in, and why the card stopped.

<p class="verdict" markdown="1">**Result: not passed.** The app works, but the card stopped as
blocked and needed a person. Eight later runs reached Done by themselves after the plan was
approved. [All fifteen runs](#all-runs) are listed below, the failed ones too.</p>

## What counts as passed

A run passes only when all three are true:

1. the hidden acceptance test passes,
2. TFactory runs all the tests it wrote,
3. the card reaches Done without help after a person has approved the plan. Merging the pull
   request comes after that and is not part of the test.

The hidden acceptance test was written and locked with a checksum before the build started. The
pipeline never sees it. A small reference version of the app passes it 22 of 22, and six
deliberately broken versions each fail the matching test. Its content is not published, so that it
stays hidden for later runs. Its SHA-256 is
`a9a0a196da005179eab71db9a7bc80a134eb367a739021433abecf3c1f282cb2`, the same for every
Pulseboard run, so it can be checked once the test is published.

## The card

The brief is one page: an uptime monitor in Python with FastAPI and SQLite, a web page without a
build step, and 14 acceptance criteria. Among them: check every monitor in the background, mark it
down after two failed checks in a row, open exactly one incident per outage, and keep everything
after a restart.

The repository was empty at the start. It is public:
[olafkfreund/e2e-20261230-pulseboard](https://github.com/olafkfreund/e2e-20261230-pulseboard).

<figure class="shot" markdown="0">
  <img src="{{ '/assets/showcase/cfactory-backlog.webp' | relative_url }}" alt="The Pulseboard card in the CFactory backlog with 14 acceptance criteria and the state of its three stages" loading="lazy">
  <figcaption>The card in the CFactory backlog, after the run.</figcaption>
</figure>

## Timeline

30 December 2026, times in UTC. Two parties outside the pipeline appear. The **owner** of the project approved
the plan personally. The **operator** is not a person but an AI assistant that runs these test runs for the owner:
it ran the card, fixed PFactory and ran the hidden test. It is not part of the pipeline.

<div class="table-wrap table-wrap--wide" markdown="1">

| Time | Who | What happened |
|---|---|---|
| 16:38 | Operator | Runs the card on the CFactory board. Planning only. |
| 16:38 | PFactory | Has a plan ready within seconds: 16 tasks, review score 0.98. |
| 16:38 | Operator | Does not pass it on for approval. Its test task asks for JavaScript test files in a Python service. |
| 17:15 | Operator | PFactory 0.11.2, with the fix, is live ([PFactory #1345](https://github.com/olafkfreund/PFactory/issues/1345)). |
| 17:25 | Operator | Has the same card planned again. The brief is unchanged. |
| 17:36 | Owner | Approves the plan. From here on nobody helps. |
| 17:36 | Pipeline | The code stage starts. |
| 18:11 | AIFactory | Code done after 35 minutes: 13 of 13 build steps, 95 tests of its own, its own review passed. Opens [pull request 1](https://github.com/olafkfreund/e2e-20261230-pulseboard/pull/1) and starts TFactory. |
| 19:01 | TFactory | Reports that 2 of its 21 tests did not run. |
| 19:01 | CFactory | Sets the card to blocked, 1 hour 25 minutes after the approval. |
| After | Operator | Runs the hidden acceptance test and tries the page in a browser. |

</div>

## The plan and its approval

PFactory wrote the plan and reviewed it itself. The first plan was turned down: the brief
says the web page is "plain HTML, CSS and JavaScript", and PFactory took that for the language of
the whole project. That was fixed in PFactory, not in the brief. The second plan had 16 tasks,
one for each of the 14 requirements plus one for tests and one for CI, and
was approved by the owner at 17:36:30. In these runs the approval is the one step a person is meant
to take. (A card marked low or medium difficulty can skip planning and go straight to code; these cards
were planned.)

<figure class="shot" markdown="0">
  <img src="{{ '/assets/showcase/pfactory-plan.webp' | relative_url }}" alt="The approved Pulseboard plan in PFactory with a review score of 0.9786 and seven review lenses" loading="lazy">
  <figcaption>The approved plan in PFactory with its own review.</figcaption>
</figure>

## The code

AIFactory divided the plan into 13 build steps of its own, finished them in 35 minutes and opened a pull request with 14 commits, 38 files and
4,232 added lines. It holds the service, the web page, a CI workflow and 95 tests. You can read all
of it in the [pull request](https://github.com/olafkfreund/e2e-20261230-pulseboard/pull/1), which
is still open: merging is left to a person.

## The tests

TFactory writes its own tests instead of relying on the coder's. Here it wrote 21 and ran them
against the build: 13 accepted, 6 flagged, 2 not run. The flagged ones passed, but mostly rely
on fixed waits, so they may be unreliable. Two tests that did not run are
enough to stop a card.

<figure class="shot" markdown="0">
  <img src="{{ '/assets/showcase/tfactory-verdicts.webp' | relative_url }}" alt="TFactory verdicts for Pulseboard: 6 flagged, 13 accepted, 0 rejected" loading="lazy">
  <figcaption>TFactory's verdict per test: 13 accepted, 6 flagged, none rejected. The two that did not run have no verdict.</figcaption>
</figure>

<figure class="shot" markdown="0">
  <img src="{{ '/assets/showcase/tfactory-acceptance.webp' | relative_url }}" alt="The Acceptance tab: 9 of 14 acceptance criteria verified, 3 flagged only, 2 unverified" loading="lazy">
  <figcaption>Each requirement next to its tests. 9 of 14 are verified, and the page says that this is not a full pass.</figcaption>
</figure>

## The app

After the card stopped, the hidden acceptance test ran against a fresh install of the last commit
of the build (`c3c16e3`): 22 of 22 passed, in 69 seconds. The web page was tried in a browser:
add a monitor, refused input shown with its reason, pause, resume, delete, state and open incident,
an update within 5 seconds, and HTML in a name shown as text. All worked.

<figure class="shot" markdown="0">
  <img src="{{ '/assets/showcase/pulseboard-page.webp' | relative_url }}" alt="The Pulseboard web page with three monitors, two up and one down, and one open incident" loading="lazy">
  <figcaption>The app the run built, started on 31 December 2026 with three sample monitors. One address does not answer, and the app has opened an incident for it.</figcaption>
</figure>

## Why the card was blocked

1. **Two tests never ran.** Another build on the same machine stopped the build of their test
  environment ([TFactory #2039](https://github.com/olafkfreund/TFactory/issues/2039)).
2. **Packages had no version limit.** The pipeline's rules ask for one, and AIFactory's final
  checks, which should have caught it, did not run for this plan
  ([AIFactory #2618](https://github.com/olafkfreund/AIFactory/issues/2618)).
3. **One of the two tests that did not run was also wrong.** It expected an incident after one failed check; the
  brief says two. The app was right.
4. **TFactory's tests broke the app's own test run.** With them added, `pytest` stopped before
  running anything ([TFactory #2041](https://github.com/olafkfreund/TFactory/issues/2041)).

Cause 1 or cause 2 alone is enough to block the card. Fixes for causes 1, 2 and 4 were released the same
evening, as AIFactory 3.30.1 and TFactory 0.15.6, before the next run was built. The fix for cause 2
uncovered another fault, which stopped run 4.

## Cost

Model cost as the services reported it: coding at least $6.10, testing $3.86. Planning is not
included.

## Every step from outside {#every-human-step}

The decision in step 4 was the owner's. Everything else was done by the operator, the AI assistant that runs these
test runs for the owner; they count as help from outside the pipeline all the same.

1. Wrote the brief and the hidden acceptance test, before the run.
2. Ran the card.
3. Turned down the first plan, fixed PFactory and had the card planned again.
4. Approved the second plan: the owner decided, the operator entered the approval.
5. After the card stopped: ran the hidden test, tried the page, and looked for the causes.

Between step 4 and step 5 nobody touched the run.

## All runs {#all-runs}

Fifteen runs up to 2 January 2027: six different apps in Python, Go, TypeScript and Rust, each run in its own public
repository.

- **Seven passed** by the three points above.
- Three of the seven are also **clean**: TFactory accepted every test it wrote, and we know of no wrong behaviour of the
  app. They are a Go, a TypeScript and a Rust app.
- **Eight did not pass.** No Python app has passed clean yet.

<div class="table-wrap table-wrap--wide" markdown="1">

| Run | Date | App | Hidden test | TFactory's tests | Finished by itself | Result |
|---|---|---|---|---|---|---|
| 1 | 28 Dec 2026 | [Roombook](https://github.com/olafkfreund/e2e-20261228-roombook), room booking | 18 of 18 | 2 of 17 rejected | No | Sent to a person: three packages without a version limit. A person also had to start the planning, reword the brief twice for the plan review and pass the plan on by hand. |
| 2 | 29 to 30 Dec 2026 | [Stockroom](https://github.com/olafkfreund/e2e-20261229-stockroom), stock keeping | 14 of 14 | 26 of 26 ran | No | Blocked for one reason: four packages without a version limit. No help after the approval. |
| 3 | 30 Dec 2026 | [Pulseboard](https://github.com/olafkfreund/e2e-20261230-pulseboard), uptime monitor | 22 of 22 | 19 of 21 ran | No | Blocked: two tests did not run. The story above. |
| 4 | 30 Dec 2026 | [Pulseboard](https://github.com/olafkfreund/e2e-20261230-pulseboard-2), same brief | Not run | 16 of 18 ran | No | AIFactory stopped after 2 of 9 steps and still reported the code as done. TFactory refused the unfinished app and blocked the card. |
| 5 | 30 to 31 Dec 2026 | [Pulseboard](https://github.com/olafkfreund/e2e-20261230-pulseboard-3), same brief | 22 of 22 | Not reached | No | Waited for an answer after 9 of 11 steps, went on with a release in between, then AIFactory's final checks crashed. The card was blocked. |
| 6 | 31 Dec 2026 | [Tally](https://github.com/olafkfreund/e2e-20261231-tally), log reports, Go | 21 of 21 | 14 of 16 accepted, 2 rejected | Yes | **Passed.** Both rejected tests were wrong, the app is right. |
| 7 | 31 Dec 2026 | [Splitpot](https://github.com/olafkfreund/e2e-20261231-splitpot), shared costs, TypeScript | 20 of 20, see below | 14 of 14 accepted | Yes | **Passed, clean.** |
| 8 | 31 Dec 2026 | [Pulseboard](https://github.com/olafkfreund/e2e-20261231-pulseboard-4), Python | 22 of 22 | 22 of 24 accepted, 1 flagged, 1 rejected | Yes | **Passed.** The rejected test was wrong, the app is right. |
| 9 | 31 Dec 2026 | [snapdiff](https://github.com/olafkfreund/e2e-20261231-snapdiff), folder snapshots, Rust | Not run | Not reached | No | Blocked: the job for the final checks ran out of disk space, twice. |
| 10 | 1 Jan 2027 | [snapdiff](https://github.com/olafkfreund/e2e-20261231-snapdiff-2), same brief | 28 of 28 | 14 of 14 accepted | Yes | **Passed**, not clean: the app replaces a symbolic link it should follow. The hidden test does not cover that. |
| 11 | 1 Jan 2027 | [Tally](https://github.com/olafkfreund/e2e-20270101-tally-2), same brief | 21 of 21 | 14 of 14 accepted | Yes | **Passed, clean.** |
| 12 | 1 Jan 2027 | [Pulseboard](https://github.com/olafkfreund/e2e-20270101-pulseboard-5), same brief | Not run | Not reached | No | The build took 57 minutes, its access to GitHub ended before it could push, and the app was lost. |
| 13 | 2 Jan 2027 | [Pulseboard](https://github.com/olafkfreund/e2e-20270102-pulseboard-6), same brief | 22 of 22 | 20 of 21 accepted, 1 not run | Yes | Done, but not passed: one test never ran, because the cluster did not answer for a moment. |
| 14 | 2 Jan 2027 | [snapdiff](https://github.com/olafkfreund/e2e-20270102-snapdiff-3), same brief | 28 of 28 | 14 of 14 accepted | Yes | **Passed, clean.** 42 minutes from the approval to Done. |
| 15 | 2 Jan 2027 | [Pulseboard](https://github.com/olafkfreund/e2e-20270102-pulseboard-7), Python, same brief | 22 of 22 | 21 of 23 accepted, 2 flagged | Yes | **Passed**, not clean: the app has faults in rare cases that the hidden test does not cover, see below. 1 hour 48 minutes from the approval to Done. |

</div>

What each run changed:

- **Run 1** needed a person to start the planning and to pass the approved plan on, and the card
  never showed where the work was.
- **Run 2** needed one piece of hand work before the approval: a sentence was taken out of the plan
  after a false privacy alarm in the plan review
  ([PFactory #1337](https://github.com/olafkfreund/PFactory/issues/1337)). After it, a check for
  version limits was added to the build ([AIFactory #2614](https://github.com/olafkfreund/AIFactory/issues/2614)).
- **Run 4** used the fixes from run 3. One of them let the build run steps in parallel for the first
  time, and that path failed ([AIFactory #2622](https://github.com/olafkfreund/AIFactory/issues/2622)).
  It cost $1.87 for coding and $3.03 for testing.
- **Run 5** built parallel steps for the first time. The coder's question expired after 30 minutes;
  as built at the time, the build then waited for a person and did not use the coder's suggested answer. The
  card did not show that it was waiting ([CFactory #771](https://github.com/olafkfreund/CFactory/issues/771)).
  AIFactory 3.30.3 changes that rule: a question nobody answers in time goes on with the coder's
  own suggestion, unless it asks for permission or has no suggestion. With it the build finished,
  and the final checks crashed on a valid project file ([AIFactory #2636](https://github.com/olafkfreund/AIFactory/issues/2636)).
- **Runs 6 to 9** were approved in the same minute. Two of them showed that TFactory could reject a right app because its
  own test was wrong. It now repairs such a test ([TFactory #2066](https://github.com/olafkfreund/TFactory/issues/2066)).
  Three of these four cards first stopped in the plan review, because PFactory misread words of the brief. Two were
  solved in PFactory, one by splitting a sentence of the brief in two.
- **Run 7**: on a machine with 128 cores one hidden test first ran into its time limit, 19 of 20, because the app's test
  tool takes long to stop there. With 4 cores it is 20 of 20.
- **Run 9** led to more disk space for the final checks ([AIFactory #2658](https://github.com/olafkfreund/AIFactory/issues/2658)).
- **Run 12** led to builds that keep their work and get new access when the old one ends
  ([AIFactory #2666](https://github.com/olafkfreund/AIFactory/issues/2666)).
- **Run 13** led to test jobs that survive a short outage of the cluster
  ([TFactory #2086](https://github.com/olafkfreund/TFactory/issues/2086)).
- **Run 14**: one test that TFactory added breaks a style rule of Rust's `clippy`. The app's own code does not.
- **Run 15**: the access to GitHub ended during the build again. This time AIFactory kept the work and delivered it by
  itself. Reading the app against its brief afterwards found faults in rare cases: it accepts an address with a space in
  the host name, a monitor number too large for the database gives error 500 instead of 404, and a redirect to an unusable
  address counts as a failed check. One of the two flagged tests only expects an error, a kind of test whose strength
  TFactory could not check ([TFactory #2091](https://github.com/olafkfreund/TFactory/issues/2091)).

From run 5 on, the operator entered the approval on the owner's standing permission; the owner did not read each plan.
All fifteen runs used the same installation, on one machine.

<!-- next run: add one row to the table above and one bullet here -->

## What comes next

Run 16 asks for a Python app again. Its row will be added to the table, whatever the result.

Want to try it? [Get started]({{ '/run-locally/' | relative_url }}).
