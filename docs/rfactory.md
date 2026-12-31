---
layout: default
title: RFactory
permalink: /rfactory/
---

<style>
.tour-sec{padding-top:1.2rem;border-top:1px solid rgba(255,255,255,.08);margin-top:1.6rem}
</style>

# RFactory

RFactory brings an AI participant named Factory into Google Meet and Microsoft Teams calls.

<figure class="tour-hero" markdown="0">
  <img src="{{ '/assets/showcase/rfactory-standup.webp' | relative_url }}" alt="The RFactory standup page with one branch in progress for the Pulseboard repository" loading="lazy">
  <figcaption>The standup page in read-only mode, on a local clone of the public Pulseboard repository. No call was made.</figcaption>
</figure>

<div class="tour-sec" markdown="1">

## Inputs and outputs

**In.** A meeting link, the selected project and questions or requests from the people in the call. RFactory reads the CFactory board over MCP.

**Out.** A spoken standup or answer, a board share, or a proposed change for an approver to review.

</div>

<div class="tour-sec" markdown="1">

## Where a person decides

An approver accepts or rejects board changes, screen shares and investigations on the RFactory page.

</div>

<div class="tour-sec" markdown="1">

## What you can do

- Read a standup on the page or ask Factory to speak the headline in a call. **Available.**
- Ask “Factory, what’s next?” to hear up to three ready cards from the board. **Partly available (slice 1).**
- Ask a read-only question about CFactory or a configured GitHub repository. **Partly available (read-only lookups and provider choice).**
- Choose a project for a call and its page. **Partly available (slices A and B).**
- Ask Factory to propose a board change for approval. **Available.**
- Ask Factory to share the board in the call. **Available.**
- Request a read-only investigation of the repository. **Available.**
- Use RFactory’s own transcription in audio mode. **Available.**
- Ask a private typed question and read the approved recap on the meeting page. **Opt-in.**
- Review and edit standup notes and download the approved notes as Markdown. **Partly available (reviewed notes, Markdown download and task proposals).**

</div>

<div class="tour-sec" markdown="1">

## Run it

Follow [Get started]({{ '/run-locally/' | relative_url }}#start-rfactory).

</div>

<div class="tour-sec" markdown="1">

## Limits

RFactory joins the team call alongside the pipeline. Calls and notes require opt-in. Zoom guest calls are partly available (slice A) and off by default. Meet can refuse the first join from a fresh desktop, and the README records the Teams live rerun as unverified.

</div>

[Repository](https://github.com/olafkfreund/RFactory) · [Product site](https://rfactory.freundcloud.com/)
