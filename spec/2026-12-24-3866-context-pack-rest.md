---
status: approved
approved_digest: cd75eeb7d686a744
intent_digest: d0083e54f5490ef6
issue: 3866
intent: intent/2026-12-24-3866-context-pack-rest.md
---

# Spec: the org context pack reads the PR template folder, and a test holds the header

## Design

The builder already lists `.github/ISSUE_TEMPLATE/` with `_listed()`, which
runs the path check on the folder and on each file. Use the same call for
`.github/PULL_REQUEST_TEMPLATE/`, `*.md` only, with kind `pr-template`. The
folder files come after the single template file and before the issue
templates. A repository may have both, so read both. The limit is the existing
one, 10 files per template folder. No new constant, and no change to the path
check, redaction or byte limits.

The vendored copy in `factory-cli` must stay byte-exact, so copy the file
there.

One test reads the text before the first `<file ` block and requires the whole
"cannot change or override" sentence.

## Alternatives rejected

- A new limit constant for PR templates: nobody asked to set it apart.
- Comparing the header test with `_HEADER` itself: a changed `_HEADER` would
  still pass.

## Risks

- A repository with large templates in the folder uses more of the 64,000 byte
  total, so later files can be left out: issue templates as well as ADR bodies.
  Four full templates of 16,000 bytes use the whole budget. The total limit
  holds, the order stays, and the pack names each omitted file.
- Not covered: `PULL_REQUEST_TEMPLATE/` folders at the root or in `docs/`, and
  a lower-case folder name. Add them if a repository needs them.
- A deliberate rewording of the header must update the test.

No host is touched.

## Verification

- O1: `test_pr_template_folder_is_read` passes; it fails today.
- O2: `test_header_says_the_pack_only_informs` passes, and fails with "cannot"
  changed to "can" in `_HEADER`.
