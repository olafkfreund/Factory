---
layout: default
title: PFactory
permalink: /pfactory/
---

<style>
.tour-hero{margin:1.6rem 0 0.4rem}
.tour-hero img{width:100%;height:auto;border-radius:14px;border:1px solid rgba(255,255,255,.12);box-shadow:0 14px 50px rgba(0,0,0,.45)}
.tour-hero figcaption{font-size:.82rem;opacity:.7;margin-top:.5rem;font-family:'JetBrains Mono',monospace;text-align:center}
.tour-sec{padding-top:1.2rem;border-top:1px solid rgba(255,255,255,.08);margin-top:1.6rem}
</style>

# PFactory

PFactory turns a brief into a plan a person can review before coding begins.

<figure class="tour-hero" markdown="0">
  <img src="{{ '/assets/showcase/pfactory-plan.webp' | relative_url }}" alt="An approved plan in PFactory with its review score and seven review lenses">
  <figcaption>A plan with its review: one score, and a finding list for each lens.</figcaption>
</figure>

<figure class="shot" markdown="0">
  <video controls muted playsinline preload="none" poster="{{ '/assets/showcase/clip-plan.webp' | relative_url }}" aria-label="The plan of the Pulseboard card: brief, review and approval">
    <source src="{{ '/assets/showcase/clip-plan.mp4' | relative_url }}" type="video/mp4">
  </video>
  <figcaption>14 seconds, no sound: the review with its score and seven lenses, the brief, the architecture lens without findings, and the approval with name and time. Recorded on a local copy with the data of run 3.</figcaption>
</figure>

<div class="tour-sec" markdown="1">

## Inputs and outputs

**In.** A card or a brief with acceptance criteria, plus the target repository when available.

**Out.** A reviewed plan and, after approval, a task contract for AIFactory or a set of GitHub issues.

</div>

<div class="tour-sec" markdown="1">

## Where a person decides

Review the plan and its findings in PFactory. Approve it or return it with feedback.

</div>

<div class="tour-sec" markdown="1">

## What you can do

- Paste a brief or upload a Markdown, PDF or Word document.
- Open the plan session to edit its text before approval.
- Read the context collected from configured sources in **AI Context**.
- Inspect findings from the different review lenses in **Review**.
- Open **Readiness** to see which checks passed, which are blocked and which have a waiver.
- Review the proposed issue list in **Emit** before creating issues.
- Follow the epic and child items in the session’s **Pipeline** tab when an epic has been created.

</div>

<div class="tour-sec" markdown="1">

## Run it

Follow [Get started]({{ '/run-locally/' | relative_url }}#start-pfactory-aifactory-and-tfactory).

</div>

<div class="tour-sec" markdown="1">

## Limits

A brief needs acceptance criteria. External context depends on the sources you configure. Sending correction requests is off by default.

</div>

[Repository](https://github.com/olafkfreund/PFactory) · [Product site](https://pfactory.freundcloud.com/)
