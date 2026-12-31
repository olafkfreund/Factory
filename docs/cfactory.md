---
layout: default
title: CFactory
permalink: /cfactory/
---

<style>
.tour-hero{margin:1.6rem 0 0.4rem}
.tour-hero img{width:100%;height:auto;border-radius:14px;border:1px solid rgba(255,255,255,.12);box-shadow:0 14px 50px rgba(0,0,0,.45)}
.tour-hero figcaption{font-size:.82rem;opacity:.7;margin-top:.5rem;font-family:'JetBrains Mono',monospace;text-align:center}
.tour-sec{padding-top:1.2rem;border-top:1px solid rgba(255,255,255,.08);margin-top:1.6rem}
</style>

# CFactory

CFactory keeps the board and coordinates the plan, code and test stages for each card.

<figure class="tour-hero" markdown="0">
  <img src="{{ '/assets/showcase/cfactory-board.webp' | relative_url }}" alt="The CFactory planning board with a blocked card that shows its three stages">
  <figcaption>The board. A card shows where its plan, code and test stages stand.</figcaption>
</figure>

<figure class="shot" markdown="0">
  <video controls muted playsinline preload="none" poster="{{ '/assets/showcase/clip-board.webp' | relative_url }}" aria-label="The CFactory backlog, the form for a new card and the planning board">
    <source src="{{ '/assets/showcase/clip-board.mp4' | relative_url }}" type="video/mp4">
  </video>
  <figcaption>12 seconds, no sound: the backlog with one card, the form for a new card with title, acceptance criteria, project and tier, and the board with the card under Blocked. Recorded on a local copy with the data of run 3.</figcaption>
</figure>

<div class="tour-sec" markdown="1">

## Inputs and outputs

**In.** Cards you create or import from an issue tracker, plus progress and results from the other services.

**Out.** A board with the current state of each card, its stage attempts and the actions you can take.

</div>

<div class="tour-sec" markdown="1">

## Where a person decides

Open **Needs you** to find work awaiting a decision. Review the proposed action before confirming it in the cockpit.

</div>

<div class="tour-sec" markdown="1">

## What you can do

- Create cards or import issues into the backlog.
- Move and reorder cards on the **Planning board**.
- Run Plan, Code or Test on a card, or use **Run all** to continue from the first unfinished stage.
- Stop a particular running stage from its card.
- Open a work item to see the plan, code and test timeline.
- Follow reported token use in **Tokens**.
- Ask Copilot a question about the board when a model is configured.
- Open **Audit** to review recorded actions.

</div>

<div class="tour-sec" markdown="1">

## Run it

Follow [Get started]({{ '/run-locally/' | relative_url }}#start-cfactory).

</div>

<div class="tour-sec" markdown="1">

## Limits

Issue sync needs a configured repository connection. Imports put open issues in the backlog so they do not start builds.

</div>

[Repository](https://github.com/olafkfreund/CFactory) · [Product site](https://cfactory.freundcloud.com/)
