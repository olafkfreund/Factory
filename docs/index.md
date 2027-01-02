---
layout: default
title: Home
---

<div class="hero hero--left" markdown="0">
  <h1 class="hero__title">A software pipeline you run yourself, with a person at the gates</h1>
  <p class="hero__subtitle">Factory is an open, self-hosted pipeline that takes a card on a board
  through a reviewed plan, code and independently run tests, with a person approving at the gates.</p>
  <p>AI agents write the plan, the code and the tests. A person approves the plan and merges the result. It is for software teams that want to run
  this on their own machines, with their own repositories and model accounts.</p>
  <div class="btn-row">
    <a class="hero__cta" href="{{ '/one-run/' | relative_url }}">See one run</a>
    <a class="hero__cta hero__cta--ghost" href="{{ '/run-locally/' | relative_url }}">Run it yourself</a>
  </div>
</div>

<figure class="shot" markdown="0">
  <video controls muted playsinline preload="none" poster="{{ '/assets/showcase/clip-board.webp' | relative_url }}" aria-label="A walk through the four portals: the card, the plan, the build and the tests">
    <source src="{{ '/assets/showcase/clip-tour.mp4' | relative_url }}" type="video/mp4">
  </video>
  <figcaption>The four portals in 54 seconds, no sound: the card on the board, blocked in the test stage; its plan, which PFactory's own review scored 0.98 of 1, and the owner's approval; the build with 13 finished steps and a cost of $6.10; the tests with 13 accepted, 6 flagged and 9 of 14 requirements verified. Recorded on a local copy with the data of run 3.</figcaption>
</figure>

## One run in five frames

On 30 December 2026 one card asked for Pulseboard, a small uptime monitor. This is what happened
to it. Times are UTC.

<figure class="shot" markdown="0">
  <img src="{{ '/assets/showcase/cfactory-board.webp' | relative_url }}" alt="The CFactory planning board with one card, Pulseboard, in the Blocked column: plan done, code done, test failed" loading="lazy">
  <figcaption>The card on the CFactory board at the end of the run: plan done, code done, test failed. Run 3, 30 December 2026.</figcaption>
</figure>

<ol class="frames" markdown="0">
  <li><span class="when">16:38</span><b>1. A card</b>A brief with 14 acceptance criteria goes on a card, and the card is run on the CFactory board.</li>
  <li><span class="when">17:36</span><b>2. A plan</b>PFactory writes a plan with 16 tasks: one for each requirement, plus tests and CI. The first plan is turned down; the owner approves the second.</li>
  <li><span class="when">18:11</span><b>3. Code</b>AIFactory divides the work into 13 build steps and finishes in 35 minutes, with 95 tests of its own, and opens a pull request.</li>
  <li><span class="when">18:11 to 19:01</span><b>4. Tests</b>TFactory writes 21 tests of its own. It accepts 13 and flags 6. Two never run.</li>
  <li class="is-stop"><span class="when">19:01</span><b>5. Blocked</b>The card stops and waits for a person. The app itself passes a separate acceptance test, 22 of 22.</li>
</ol>

The run did not pass: the card has to finish without help after the plan is approved, and it did
not. [The full story, with every human step]({{ '/one-run/' | relative_url }}).

## Status on 2 January 2027 {#status}

Taken from [fourteen recorded runs]({{ '/one-run/' | relative_url }}#all-runs) between 28 December 2026 and 2 January 2027.

<div class="status-strip" markdown="0">
  <div>
    <h3>Works</h3>
    <ul>
      <li>A card starts planning, and an approved plan starts the build.</li>
      <li>A clean build opens a pull request and hands over to testing.</li>
      <li>A card can go from an approved plan to Done without help: seven of fourteen runs did, and six of them passed every check.</li>
      <li>Three of these runs were clean, with an app in Go, in TypeScript and in Rust: every test accepted, no known fault.</li>
      <li>All eleven builds that were measured pass an acceptance test the pipeline never saw.</li>
      <li>Testing stopped a build that was not finished.</li>
    </ul>
  </div>
  <div class="is-person">
    <h3>Needs a person</h3>
    <ul>
      <li>Approving the plan, when a card is planned.</li>
      <li>Answering a coder's question. From AIFactory 3.30.3 on, a question that has a suggested answer and asks for no permission goes on with that answer after the time limit.</li>
      <li>Deciding what happens to a blocked card.</li>
      <li>Merging the pull request.</li>
    </ul>
  </div>
  <div class="is-open">
    <h3>Not proven yet</h3>
    <ul>
      <li>A clean run every time: eight of fourteen runs did not pass, and no Python app has had a clean run yet.</li>
      <li>Deployment: no run deployed anything.</li>
      <li>RFactory took no part in these runs.</li>
    </ul>
  </div>
</div>

## Five services {#services}

Each one has its own repository.

<div class="table-wrap" markdown="1">

| Service | Its job |
|---|---|
| <img class="svc-logo" src="{{ '/assets/logos/pfactory.svg' | relative_url }}" alt="" width="28" height="28"> [PFactory]({{ '/pfactory/' | relative_url }}) | Plans. Turns a brief into a plan with tasks, reviews it and waits for a person to approve. |
| <img class="svc-logo" src="{{ '/assets/logos/aifactory.svg' | relative_url }}" alt="" width="28" height="28"> [AIFactory]({{ '/aifactory/' | relative_url }}) | Codes. Builds the approved plan on its own branch and can open a pull request. |
| <img class="svc-logo" src="{{ '/assets/logos/tfactory.svg' | relative_url }}" alt="" width="28" height="28"> [TFactory]({{ '/tfactory/' | relative_url }}) | Tests. Writes and runs its own tests against the build, apart from the coder. |
| <img class="svc-logo" src="{{ '/assets/logos/cfactory.svg' | relative_url }}" alt="" width="28" height="28"> [CFactory]({{ '/cfactory/' | relative_url }}) | The cockpit. A board of cards; each card shows its plan, code and test stage. |
| <img class="svc-logo" src="{{ '/assets/logos/rfactory.svg' | relative_url }}" alt="" width="28" height="28"> [RFactory]({{ '/rfactory/' | relative_url }}) | The voice way in. A bot that joins team calls, runs standups from the board and proposes changes that need approval. |

</div>

## Where a person decides {#gates}

1. **The plan.** A card that is planned is not built before a person approves its plan. A card
   marked low or medium difficulty can also be moved straight to Ready; then the code starts without a plan.
2. **Questions.** When the coder asks, the build waits. From AIFactory 3.30.3 on, a question nobody
   answers within the time limit goes on with the coder's own suggestion. A question that asks for
   permission, or has no suggestion, keeps waiting for a person.
3. **A blocked card.** When testing or a check stops a card, a person decides what comes next.
4. **The merge.** The pipeline can open a pull request. In the recorded runs a person has to merge it.
5. **Changes proposed in a call.** RFactory applies them only after an approver agrees.

## Start {#start}

The `factory` command line tool talks to the services. From a clone of the
[Factory repository](https://github.com/olafkfreund/Factory):

```bash
nix run .#factory -- --help                # with Nix
uv tool install ./shared/factory-cli       # without Nix, installs `factory`
```

Give it the [addresses of your services]({{ '/run-locally/' | relative_url }}#factory-cli) first. Then
`factory doctor` (with Nix: `nix run .#factory -- doctor`) shows which of them answer.
[Get started]({{ '/run-locally/' | relative_url }}) has the full steps, and
[How it works]({{ '/architecture/' | relative_url }}) shows how the services talk to each other.

<div class="btn-row" markdown="0">
  <a class="hero__cta" href="{{ '/one-run/' | relative_url }}">See one run</a>
  <a class="hero__cta hero__cta--ghost" href="{{ '/run-locally/' | relative_url }}">Run it yourself</a>
</div>
