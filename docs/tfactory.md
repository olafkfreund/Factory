---
layout: default
title: TFactory
permalink: /tfactory/
---

<style>
.tour-hero{margin:1.6rem 0 0.4rem}
.tour-hero img{width:100%;height:auto;border-radius:14px;border:1px solid rgba(255,255,255,.12);box-shadow:0 14px 50px rgba(0,0,0,.45)}
.tour-hero figcaption{font-size:.82rem;opacity:.7;margin-top:.5rem;font-family:'JetBrains Mono',monospace;text-align:center}
.tour-sec{padding-top:1.2rem;border-top:1px solid rgba(255,255,255,.08);margin-top:1.6rem}
</style>

# TFactory

TFactory runs its own tests against a built change and shows what the tests proved.

<figure class="tour-hero" markdown="0">
  <img src="{{ '/assets/showcase/tfactory-verdicts.webp' | relative_url }}" alt="TFactory verdicts: 6 flagged, 13 accepted, 0 rejected tests with their signals">
  <figcaption>The verdict for each generated test, with the reason for every flag.</figcaption>
</figure>

<figure class="shot" markdown="0">
  <video controls muted playsinline preload="none" poster="{{ '/assets/showcase/clip-test.webp' | relative_url }}" aria-label="The Pulseboard tests: verdicts, acceptance criteria and recordings">
    <source src="{{ '/assets/showcase/clip-test.mp4' | relative_url }}" type="video/mp4">
  </video>
  <figcaption>13 seconds, no sound: the status of the run, 6 flagged and 13 accepted tests, the requirements with 9 of 14 verified, and the browser recordings. Recorded on a local copy with the data of run 3.</figcaption>
</figure>

<div class="tour-sec" markdown="1">

## Inputs and outputs

**In.** A branch or pull request and the acceptance criteria to verify.

**Out.** A verification verdict, a triage report and the available test evidence.

</div>

<div class="tour-sec" markdown="1">

## Where a person decides

Read the **Acceptance** and **Report** tabs before deciding whether the change is ready to merge. A failed stage leaves the card blocked.

</div>

<div class="tour-sec" markdown="1">

## What you can do

- Follow the run in **Status** and see which test lanes ran in **Lanes**.
- Open **Verdicts** to see which generated tests were accepted, flagged or rejected.
- Read the test signals, including stability and coverage when measured.
- Use **Acceptance** to see which criteria have evidence and which are still unverified.
- Open **Report** for the triage summary and **Logs** for the run details.
- See browser screenshots and recordings in **Evidence** when a run collected them.
- Open **Regression** to see the regression run history.

</div>

<figure class="shot" markdown="0">
  <img src="{{ '/assets/showcase/tfactory-evidence.webp' | relative_url }}" alt="The Evidence tab with browser recordings of the tested app" loading="lazy">
  <figcaption>Recordings that the browser tests made of the app under test.</figcaption>
</figure>

<div class="tour-sec" markdown="1">

## Run it

Follow [Get started]({{ '/run-locally/' | relative_url }}#start-pfactory-aifactory-and-tfactory).

</div>

<div class="tour-sec" markdown="1">

## Limits

Sending a failed-verification handback to AIFactory is off by default. The evidence available depends on the test lanes and what actually ran.

</div>

[Repository](https://github.com/olafkfreund/TFactory) · [Product site](https://tfactory.freundcloud.com/)
