---
status: approved
approved_digest: ec4d95b8e0cc83c9
spec_digest: 2cd914bca347403b
issue: 1959
spec: spec/2026-11-16-1959-aifactory-build-gateway.md
coders:
  1: you
  2: you
reviewers:
  - codex
---

# Plan: AIFactory build Jobs through the model gateway (flag, default off)

Approved spec decisions, carried over. Code lands in olafkfreund/AIFactory (base `dev`);
these artifacts live in Factory. In `build_job_env()`: read `AIFACTORY_MODEL_GATEWAY_URL`
(strip, drop trailing `/`) and `AIFACTORY_MODEL_GATEWAY_TOKEN` (strip). Flag unset: no
change. Flag set: skip `OPENAI_COMPATIBLE_API_KEY`, `OPENAI_COMPATIBLE_BASE_URL`,
`OLLAMA_API_KEY` in the passthrough loop; set `OPENAI_COMPATIBLE_BASE_URL` = origin and
`OPENAI_COMPATIBLE_API_KEY` = token or `gateway-token-not-configured`. Keep
`OPENAI_API_KEY`, `OLLAMA_BASE_URL`, `OLLAMA_CLOUD_BASE_URL`. Guarantee is only "the replaced
credentials (OpenAI-compatible key/URL, Ollama key) are absent from the Job env"; `OPENAI_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY` stay (saved endpoints and native Ollama are not rerouted).

## Steps

1. `apps/web-server/server/services/build_backend.py` `build_job_env` (~line 358): add a
   `_GATEWAY_REPLACED` frozenset, skip those names when the flag is set, then set the two
   gateway entries. Placeholder never a direct key. → verify by
   `ruff check` and the step 2 tests. Traps: ruff `S105` noqa on token-name constants; use
   plain imports; never log the token.
2. `tests/test_build_backend_kubejob.py`: tests for flag off, flag on, empty or whitespace
   token, a whitespace-only URL (= flag off), a trailing slash, and a token without a URL (= flag off). Add an autouse fixture that clears both gateway vars for the whole module. Clear the flag vars and `_PASSTHROUGH_BUILD_ENV` with monkeypatch. → verify by
   `pytest tests/test_build_backend_kubejob.py -q`.

## Tests

`pytest tests/test_build_backend_kubejob.py -q` (confirm run, not skipped), `ruff check`
and `ruff format --check` on touched files. Expect green.

## Rollback

Revert the AIFactory PR; the flag is unset everywhere, so behaviour is unchanged.

## Deviations (implementation, 2026-11-16)

None to the code. Final `codex review` raised one P1: with the flag on, the native
`ollama-cloud` runtime (`OLLAMA_CLOUD_BASE_URL` + `OLLAMA_API_KEY`) loses its key and still
points at ollama.com. This is the limit the spec already states; not routed here because
the gateway path for that runtime is unproven. Owner action: route such builds as
OpenAI-compatible, or leave the flag off for them. All steps were done by the lead; no
external coder was used.
