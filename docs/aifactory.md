---
layout: default
title: AIFactory
permalink: /aifactory/
---

<style>
.tour-hero{margin:1.6rem 0 0.4rem}
.tour-hero img{width:100%;height:auto;border-radius:14px;border:1px solid rgba(255,255,255,.12);box-shadow:0 14px 50px rgba(0,0,0,.45)}
.tour-hero figcaption{font-size:.82rem;opacity:.7;margin-top:.5rem;font-family:'JetBrains Mono',monospace;text-align:center}
.tour-sec{padding-top:1.2rem;border-top:1px solid rgba(255,255,255,.08);margin-top:1.6rem}
</style>

# AIFactory

AIFactory turns approved work into a code change on its own Git branch.

<figure class="tour-hero" markdown="0">
  <img src="{{ '/assets/showcase/aifactory-steps.webp' | relative_url }}" alt="An AIFactory task with 13 of 13 steps completed and an open pull request">
  <figcaption>A finished build: 13 steps, each with what it had to do, and an open pull request.</figcaption>
</figure>

<figure class="shot" markdown="0">
  <video controls muted playsinline preload="none" poster="{{ '/assets/showcase/clip-code.webp' | relative_url }}" aria-label="The Pulseboard build: brief, thirteen steps and token use">
    <source src="{{ '/assets/showcase/clip-code.mp4' | relative_url }}" type="video/mp4">
  </video>
  <figcaption>15 seconds, no sound: the brief, a scroll through the 13 finished steps, and the tokens and $6.10 they used. Recorded on a local copy with the data of run 3.</figcaption>
</figure>

<div class="tour-sec" markdown="1">

## Inputs and outputs

**In.** An approved task contract from PFactory, an issue or a task entered in the portal.

**Out.** A branch with the changes, plus a pull request when the build is configured to open one.

</div>

<div class="tour-sec" markdown="1">

## Where a person decides

Open a task in **Human Review** to review the change and choose what to do next. Review and merge pull requests under your repository’s rules.

</div>

<div class="tour-sec" markdown="1">

## What you can do

- Create a task from the portal.
- Watch tasks move across the board, including those waiting for a person.
- Open a task to see its subtasks and their progress.
- Read the task logs to follow what the builder did.
- Inspect the files changed in the task’s worktree.
- See token use and model details in **Observability** when the run reports them.
- Preview the worktree merge before applying the change.

</div>

<figure class="shot" markdown="0">
  <img src="{{ '/assets/showcase/aifactory-usage.webp' | relative_url }}" alt="The Observability tab with token use by type and a total of 6.10 dollars" loading="lazy">
  <figcaption>What a build used, by kind of token, and the estimated cost.</figcaption>
</figure>

<div class="tour-sec" markdown="1">

## Run it

Follow [Get started]({{ '/run-locally/' | relative_url }}#start-pfactory-aifactory-and-tfactory).

</div>

<div class="tour-sec" markdown="1">

## Limits

In project settings, enable **Auto-open a PR when a build finishes cleanly** for a GitHub project if you want the build to open the pull request. Automatic pull requests and automatic merge are off by default. Copilot dispatch also needs an explicit opt-in.

</div>

[Repository](https://github.com/olafkfreund/AIFactory) · [Product site](https://aifactory.freundcloud.com/)
