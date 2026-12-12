---
status: approved
approved_digest: b948605db6781167
issue: 4024
author: olafkfreund
---

# Intent: a URL credential is redacted whatever the case of its scheme

## Problem

`factory_common.secrets.redact` leaves `HTTPS://user:s3cretpw@gitlab.com` as it is. The `url-userinfo` pattern accepts only a lowercase ASCII letter at the start of its scheme part, and the pattern table compiles without flags. Since #4023 that part starts at the last letter before `://`, so what leaks is a scheme whose **last letter is uppercase**: `HTTPS://`, `httpS://`, `GIT+SSH://`. `Https://` is already redacted, because its last letter is lowercase. URL schemes are case-insensitive (RFC 3986 §3.1).

So a credential in a URL with such a scheme passes through `redact`, `scan` and `contains_secret` unseen: in every portal's log redaction, in the leak gates built on `scan`, and in the org context pack. Found in the plan review for #4023.

`factory_cli.transport._URL_USERINFO_RE` already accepts both cases and is not affected.

## Proposed outcome

- **O1.** `redact` replaces the password in `HTTPS://user:pw@host`, `httpS://user:pw@host` and `GIT+SSH://user:pw@host`, and keeps the scheme, user and host. `scan` and `contains_secret` report them.
- **O2.** Lowercase schemes behave exactly as before, and redaction stays linear on long input (the #4023 bound holds, also for a long uppercase run).
- **O3.** The copy vendored into `factory-cli` is byte-identical to the canonical file.

## Affected users and systems

The Factory hub: `shared/factory-common/factory_common/secrets.py` and the copy in `shared/factory-cli/factory_cli/_vendor/factory_common/`. AIFactory, CFactory, PFactory and TFactory get the change through their normal pin bump.

## Constraints

- Stacked on the #4023 branch: it changes the same pattern line and must keep its linear shape.
- Only the scheme part of `url-userinfo` changes. No other pattern, no `re.IGNORECASE` on the whole table.
- Standard library only.
- Re-vendoring into the portals is not part of this change.

## Open questions

None.
