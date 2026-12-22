"""Tests for the canonical secret-pattern table (factory_common.secrets)."""

from __future__ import annotations

import json
import random
import re
import sys
import time
from pathlib import Path

import pytest

_PKG_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_PKG_ROOT))

from factory_common import secrets  # noqa: E402


@pytest.mark.parametrize(
    ("name", "sample"),
    [
        ("github-pat", "ghp_" + "a" * 36),
        ("github-pat", "gho_" + "B" * 40),
        ("github-fine-grained-pat", "github_pat_" + "a" * 30),
        ("gitlab-pat", "glpat-" + "x" * 20),
        ("slack-token", "xoxb-" + "1" * 12),
        ("anthropic-api-key", "sk-ant-api03-" + "a" * 20),
        ("aws-access-key-id", "AKIA" + "A" * 16),
        ("aws-access-key-id", "ASIA" + "Z" * 16),
    ],
)
def test_token_shapes_are_detected(name: str, sample: str) -> None:
    findings = secrets.scan(sample)
    assert any(found == name for found, _ in findings), findings
    assert secrets.contains_secret(sample)


def test_private_key_header_detected() -> None:
    text = "-----BEGIN OPENSSH PRIVATE KEY-----\nbody\n"
    assert secrets.contains_secret(text)
    assert "-----BEGIN" not in secrets.redact(text)


# Key lines are built by concatenation so this file holds no key-shaped line.
_KEY_BEGIN = "-----BEGIN RSA PRIVATE" + " KEY-----"
_KEY_END = "-----END RSA PRIVATE" + " KEY-----"
_KEY_LINE = "MIIEpAIBAAKCAQEA7" + "b" * 47
_KEY = _KEY_BEGIN + "\n" + (_KEY_LINE + "\n") * 25 + _KEY_END
_PRIVATE = "PRIVATE" + " KEY"


def _line(kind: str, label: str) -> str:  # kind: BEGIN or END
    return "-----" + kind + " " + label + "-----"


_ENCRYPTED_KEY = (
    _line("BEGIN", "ENCRYPTED " + _PRIVATE)
    + "\n" + _KEY_LINE + "\n" + _line("END", "ENCRYPTED " + _PRIVATE)
)  # fmt: skip
# A block with a plain BEGIN line inside it, then an END line with another label:
# only the pre-#4039 rule reaches that last line.
_NESTED = (
    _line("BEGIN", "ENCRYPTED " + _PRIVATE) + _KEY_BEGIN
    + _line("END", "ENCRYPTED " + _PRIVATE) + _line("END", "EC " + _PRIVATE)
)  # fmt: skip
_KEY_AT = _KEY_BEGIN + "\nexample@inside\n" + _KEY_END
# an RSA key whose only END line is an EC one
_FOREIGN = _KEY_BEGIN + "\n" + _KEY_LINE + "\n" + _line("END", "EC " + _PRIVATE)
_FOREIGN_AT = _KEY_BEGIN + "\nexample@inside\n" + _line("END", "EC " + _PRIVATE)
_W = _PRIVATE + " "


def test_pgp_armor_is_detected_and_redacted() -> None:
    begin = "-----BEGIN PGP PRIVATE" + " KEY BLOCK-----"
    end = "-----END PGP PRIVATE" + " KEY BLOCK-----"
    armor = begin + "\n\n" + (_KEY_LINE + "\n") * 25 + "=AbCd\n" + end
    assert secrets.contains_secret(armor)
    assert secrets.scan(armor) == [("private-key-block", armor)]
    out = secrets.redact("a\n" + armor + "\nafter\n")
    assert out == "a\n" + secrets.PLACEHOLDER + "\nafter\n"


@pytest.mark.parametrize(
    ("label", "suffix"),
    [("", ""), ("EC ", ""), ("OPENSSH ", ""), ("DSA ", ""), ("PGP ", ""), ("PGP ", " BLOCK")],
)
def test_other_end_labels_close_a_private_key(label: str, suffix: str) -> None:
    begin = "-----BEGIN " + label + "PRIVATE" + " KEY" + suffix + "-----"
    end = "-----END " + label + "PRIVATE" + " KEY" + suffix + "-----"
    out = secrets.redact(begin + "\nbody\n" + end + "\nafter")
    assert out == secrets.PLACEHOLDER + "\nafter"


def test_redact_removes_a_whole_private_key() -> None:
    out = secrets.redact("deploy key:\n" + _KEY + "\nafter\n")
    assert out == "deploy key:\n" + secrets.PLACEHOLDER + "\nafter\n"


def test_redact_keeps_the_text_between_two_private_keys() -> None:
    p = secrets.PLACEHOLDER
    out = secrets.redact("a\n" + _KEY + "\nbetween\n" + _KEY + "\nz\n")
    assert out == "a\n" + p + "\nbetween\n" + p + "\nz\n"


def test_redact_removes_a_cut_private_key() -> None:
    cut = "x\n" + _KEY_BEGIN + "\n" + (_KEY_LINE + "\n") * 25
    assert secrets.redact(cut) == "x\n" + secrets.PLACEHOLDER


def test_redact_removes_a_private_key_inside_a_json_string() -> None:
    out = secrets.redact(json.dumps({"key": _KEY, "after": "kept"}))
    assert _KEY_LINE not in out
    assert "END RSA" not in out
    assert "kept" in out


def test_a_private_key_is_one_scan_finding() -> None:
    assert secrets.scan(_KEY) == [("private-key-block", _KEY)]
    assert secrets.contains_secret(_KEY)


def test_redact_replaces_full_token() -> None:
    token = "ghp_" + "a" * 36
    out = secrets.redact(f"using token {token} now")
    assert token not in out
    assert secrets.PLACEHOLDER in out
    assert out == f"using token {secrets.PLACEHOLDER} now"


def test_authorization_bearer_preserves_context() -> None:
    line = "Authorization: Bearer abc123DEF456token"
    out = secrets.redact(line)
    # The secret is gone but the header name + scheme are preserved.
    assert "abc123DEF456token" not in out
    assert "Authorization" in out
    assert "Bearer" in out
    assert secrets.PLACEHOLDER in out


def test_private_token_header_preserves_context() -> None:
    line = "PRIVATE-TOKEN: glpat-secrettokenvalue1"
    out = secrets.redact(line)
    assert "glpat-secrettokenvalue1" not in out
    assert "PRIVATE-TOKEN" in out


def test_url_userinfo_redacted_but_host_kept() -> None:
    url = "https://user:s3cretpw@gitlab.com/api"
    out = secrets.redact(url)
    assert "s3cretpw" not in out
    assert "gitlab.com/api" in out
    assert "https://user:" in out


def test_basic_auth_header_redacted() -> None:
    line = "authorization=Basic dXNlcjpwYXNzd29yZA=="
    out = secrets.redact(line)
    assert "dXNlcjpwYXNzd29yZA==" not in out
    assert secrets.PLACEHOLDER in out


def test_clean_text_is_unchanged() -> None:
    clean = "GET /api/health -> 200 in 12ms"
    assert secrets.redact(clean) == clean
    assert not secrets.contains_secret(clean)
    assert secrets.scan(clean) == []


def test_scan_returns_raw_secret_span() -> None:
    token = "glpat-" + "y" * 24
    findings = secrets.scan(f"PRIVATE-TOKEN: {token}")
    spans = [span for _, span in findings]
    assert token in spans


def test_every_pattern_has_name_and_description() -> None:
    for pattern in secrets.SECRET_PATTERNS:
        assert pattern.name
        assert pattern.description
        assert pattern.regex is not None


# ── Linear time on long unbroken input (#4023) ──────────────────────────

_SHORT_LINES = "project note\n" * 1300  # 16.9 KB, the fast shape
_LONG_INPUTS = {
    "unbroken-token": "x" * 17000,
    "mixed-scheme-chars": "a.b-c+" * 2800,
    "letter-digit": "a1" * 8500,
    "long-password-no-at": "http://u:" + "p" * 17000,
    "repeated-scheme": "a://" * 4250,
    "header-then-spaces": "authorization" + " " * 17000,
    "long-user": "a://" + "u" * 17000,
    "uppercase-token": "X" * 17000,
    "mixed-case": "aB" * 8500,
    "key-headers-no-end": (_KEY_BEGIN + "\n") * 600,
    "key-header-long-body": _KEY_BEGIN + "\n" + "A" * 17000,
    "key-pairs": (_KEY_BEGIN + "\nx\n" + _KEY_END + "\n") * 280,
    # the END line lacks one dash
    "key-near-miss-end": (_KEY_BEGIN + "\n" + _KEY_END[:-1] + "\n") * 300,
    "many-tokens": ("xoxb-" + "1" * 12 + " ") * 900,
    "many-overlaps": ("Authorization: Bearer ghp_" + "a" * 36 + "\n") * 250,
    "encrypted-headers-no-end": (_line("BEGIN", "ENCRYPTED " + _PRIVATE) + "\n") * 600,
    "crossed-end-lines": (_KEY_BEGIN + "\n" + _line("END", "EC " + _PRIVATE) + "\n") * 300,
    "long-label-no-dashes": "-----BEGIN " + _W * 1500,
    "long-label-then-end-lines": "-----BEGIN "
    + _W * 700
    + "X"
    + _PRIVATE
    + "-----\n"
    + ("-----END " + _W * 5 + "\n") * 200,
}


def _best(text: str) -> float:
    """Fastest of five ``redact`` runs: a ratio of two of these is stable."""
    times = []
    for _ in range(5):
        start = time.perf_counter()
        secrets.redact(text)
        times.append(time.perf_counter() - start)
    return min(times)


@pytest.mark.parametrize("text", _LONG_INPUTS.values(), ids=_LONG_INPUTS.keys())
def test_redact_is_not_slower_on_long_unbroken_input(text: str) -> None:
    assert _best(text) <= 20 * _best(_SHORT_LINES)


def test_redact_time_doubles_with_many_unclosed_key_headers() -> None:
    # Linear gives a ratio near 2, a quadratic pattern near 4; sizes are large
    # enough that timer noise does not decide it.
    small = _best((_KEY_BEGIN + "\n") * 4000)
    assert _best((_KEY_BEGIN + "\n") * 8000) <= 3 * small


# The url-userinfo pattern before #4023 and #4024: lowercase schemes only.
_LOWERCASE_URL_USERINFO = re.compile(
    r"(?P<scheme>[a-z][a-z0-9+.-]*://)(?P<user>[^:@/\s]+):(?P<secret>[^@/\s]+)@"
)
# The plain, quadratic form of today's rule, kept only to prove the faster
# pattern finds exactly the same secrets.
_PLAIN_URL_USERINFO = re.compile(
    r"(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*://)(?P<user>[^:@/\s]+):(?P<secret>[^@/\s]+)@"
)
_URL_USERINFO = next(p for p in secrets.SECRET_PATTERNS if p.name == "url-userinfo")
_PIECES = [
    "http", "s", "a", "z", "1", "9", "+", ".", "-", "://", ":", "@", "/", " ", "\n",
    "u", "pw", "A", "HTTP", "S", "x://u:p@h",
]  # fmt: skip


def _same_result(text: str) -> bool:
    new = _URL_USERINFO.regex
    return (
        _PLAIN_URL_USERINFO.sub(_URL_USERINFO.redacted, text)
        == new.sub(_URL_USERINFO.redacted, text)
        and [m.group("secret") for m in _PLAIN_URL_USERINFO.finditer(text)]
        == [m.group("secret") for m in new.finditer(text)]
        and bool(_PLAIN_URL_USERINFO.search(text)) == bool(new.search(text))
    )


@pytest.mark.parametrize(
    "text",
    [
        "https://user:s3cretpw@gitlab.com/api",
        "1abc://u:p@h",
        "ab1://u:p@h",
        "a+b.c-1://u:p@h",
        "HTTP://u:p@h",
        "Http://u:p@h",
        "httpS://u:p@h",
        "GIT+SSH://u:p@h",
        "://u:p@h",
        "xhttp://u:p@h http://a:b@c",
        "http://u:p@h://x:y@z",
        "http://u:p:q@h",
        "http://u@h",
        "a://u:p @h",
        "git+ssh://u:p@h",
        "",
    ],
)
def test_url_userinfo_matches_what_the_plain_form_matches(text: str) -> None:
    assert _same_result(text)


def test_url_userinfo_matches_the_plain_form_on_seeded_strings() -> None:
    rng = random.Random(4023)  # noqa: S311 - seeded test data, not a secret
    texts = ["".join(rng.choices(_PIECES, k=rng.randint(1, 12))) for _ in range(20_000)]
    assert [t for t in texts if not _same_result(t)] == []
    matched = [t for t in texts if _PLAIN_URL_USERINFO.search(t)]
    assert len(matched) >= 1000  # the comparison is not vacuous
    # The new pattern starts at the last letter before "://", so the start moves
    # while the secret does not. Zero here means the pattern has gone back to the plain form.
    moved = [
        t
        for t in matched
        if _PLAIN_URL_USERINFO.search(t).start() != _URL_USERINFO.regex.search(t).start()  # type: ignore[union-attr]
    ]
    assert len(moved) >= 100


def test_url_userinfo_keeps_the_context_exactly() -> None:
    assert (
        secrets.redact("https://user:s3cretpw@gitlab.com/api")
        == "https://user:" + secrets.PLACEHOLDER + "@gitlab.com/api"
    )


# ── Schemes are case-insensitive (#4024) ────────────────────────────────


@pytest.mark.parametrize("scheme", ["HTTPS://", "httpS://", "GIT+SSH://"])
def test_url_userinfo_is_redacted_when_the_scheme_ends_in_uppercase(scheme: str) -> None:
    url = scheme + "user:s3cretpw@gitlab.com/api"
    assert secrets.redact(url) == scheme + "user:" + secrets.PLACEHOLDER + "@gitlab.com/api"
    assert ("url-userinfo", "s3cretpw") in secrets.scan(url)
    assert secrets.contains_secret(url)


def _secret_spans(regex: re.Pattern[str], text: str) -> list[tuple[int, str]]:
    return [(m.start("secret"), m.group("secret")) for m in regex.finditer(text)]


def test_lowercase_scheme_matches_are_unchanged_on_seeded_strings() -> None:
    rng = random.Random(4024)  # noqa: S311 - seeded test data, not a secret
    texts = ["".join(rng.choices(_PIECES, k=rng.randint(1, 12))) for _ in range(20_000)]
    matched = 0
    for text in texts:
        before = _secret_spans(_LOWERCASE_URL_USERINFO, text)
        now = _secret_spans(_URL_USERINFO.regex, text)
        matched += bool(before)
        assert set(before) <= set(now), text
        if text == text.lower():
            assert before == now, text
    assert matched >= 1000  # the comparison is not vacuous


# ── Every rule reads the original text (#4039) ──────────────────────────

_P = secrets.PLACEHOLDER


@pytest.mark.parametrize(
    "token",
    ["xoxb-" + "1" * 12, "sk-ant-" + "a" * 12, "glpat-" + "x" * 20],
    ids=["slack", "anthropic", "gitlab"],
)
def test_a_key_straight_after_a_token_is_removed(token: str) -> None:
    assert secrets.redact(token + _KEY + "\nafter\n") == _P + "\nafter\n"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("xoxb-" + "1" * 12 + "-https://u:fakepw@h", _P + "://u:" + _P + "@h"),
        ("sk-ant-" + "a" * 12 + "Authorization: Bearer faketokenvalue", _P + ": Bearer " + _P),
        ("Authorization: Bearer ghp_" + "a" * 36 + ".tail", "Authorization: Bearer " + _P),
        (
            "Authorization: Bearer ghp_" + "a" * 36 + ".https://u:pw" + _KEY + "@h",
            "Authorization: Bearer " + _P + "://u:" + _P + "@h",
        ),
        (
            "Authorization: Bearer ghp_" + "a" * 36 + ".https://u:pw" + _ENCRYPTED_KEY + "@h",
            "Authorization: Bearer " + _P + "://u:" + _P + "@h",
        ),
        (
            "Authorization: Bearer faketokenvalue.https://u:pw" + _ENCRYPTED_KEY + "@h",
            "Authorization: Bearer " + _P + "://u:" + _P + "@h",
        ),
    ],
    ids=[
        "token-url",
        "token-header",
        "header-token",
        "header-url-key",
        "header-url-encrypted-key",
        "plain-header-url-encrypted-key",
    ],
)
def test_no_rule_consumes_what_another_needs(text: str, expected: str) -> None:
    assert secrets.redact(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://u:pw" + _KEY + "@h", "https://u:" + _P + "@h"),
        ("https://u:pw" + _KEY_AT + "tail@h", "https://u:" + _P + "@h"),
        ("https://u" + _KEY_AT + ":password@h", "https://u" + _P + ":" + _P + "@h"),
        ("https://u:pw" + _NESTED + "@h", "https://u:" + _P + "@h"),
    ],
    ids=["key-in-password", "at-inside-key", "key-in-user", "nested-begin-in-password"],
)
def test_a_url_credential_around_a_key_is_still_removed(text: str, expected: str) -> None:
    assert secrets.redact(text) == expected


@pytest.mark.parametrize("prefix", ["RSA ", "ENCRYPTED "])
def test_a_key_of_any_label_does_not_hide_a_url_password(prefix: str) -> None:
    begin, end = _line("BEGIN", prefix + _PRIVATE), _line("END", prefix + _PRIVATE)
    key = begin + "\n" + _KEY_LINE + "\n" + end
    token = "xoxb-" + "1" * 12  # runs into the key's dashes and BEGIN
    for password in ("sample" + key, key + "sample", "sample" + token + key):
        assert secrets.redact("https://u:" + password + "@h") == "https://u:" + _P + "@h"


def test_a_token_glued_to_a_footer_keeps_the_text_after_the_key() -> None:
    label = "ENCRYPTED " + _PRIVATE
    body = _KEY_LINE + "\nxoxb-" + "1" * 12  # runs into the END line's dashes
    block = _line("BEGIN", label) + "\n" + body + _line("END", label)
    assert secrets.redact(block + "\nTAIL") == _P + "\nTAIL"


def test_touching_keys_stay_two_placeholders() -> None:
    assert secrets.redact(_KEY + _KEY) == _P + _P


def test_starred_keeps_the_length_when_spans_overlap() -> None:
    assert secrets._starred("abcdefgh", [(4, 6), (1, 5), (2, 3), (7, 8)]) == "a*****g*"


# The private-key rule of 3b8aa364, before #4039.
_KEY_RULE_BEFORE_4039 = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----"
    r"(?:[\s\S]*?-----END (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----"
    r"|[\s\S]*)"
)


def _removed_before_4039(text: str) -> set[int]:
    """Offsets of *text* removed when the rules ran one after another."""
    work = text
    offsets: list[int | None] = list(range(len(text)))  # None marks a placeholder
    for pattern in secrets.SECRET_PATTERNS:
        is_key = pattern.name == "private-key-block"
        regex = _KEY_RULE_BEFORE_4039 if is_key else pattern.regex
        parts: list[str] = []
        kept: list[int | None] = []
        done = 0
        for match in regex.finditer(work):
            group = "secret" if match.groupdict().get("secret") is not None else 0
            start, end = match.span(group)
            parts += [work[done:start], _P]
            kept += offsets[done:start] + [None] * len(_P)
            done = end
        work = "".join(parts) + work[done:]
        offsets = kept + offsets[done:]
    return set(range(len(text))).difference(offsets)


_SECRET_PIECES = [
    _line("BEGIN", "RSA " + _PRIVATE), _line("BEGIN", "EC " + _PRIVATE),
    _line("END", "RSA " + _PRIVATE), _line("END", "EC " + _PRIVATE),
    _line("BEGIN", "PGP " + _PRIVATE + " BLOCK"),
    "Authorization: Bearer ", "authorization=Basic ", "PRIVATE-TOKEN: ",
    "https://", "https://u", "https://u:pw", ":password@h", "example@inside",
    "://", "u:", "pw", "@h", "@", ".", "-", " ", "\n", ":", "/", "=", "a", "faketoken",
    "xoxb-" + "1" * 12, "sk-ant-" + "a" * 12, "ghp_" + "a" * 36,
    "glpat-" + "x" * 20, "AKIA" + "A" * 16,
]  # fmt: skip


def test_nothing_removed_before_4039_survives() -> None:
    rng = random.Random(4039)  # noqa: S311 - seeded test data, not a secret
    removing = 0
    for _ in range(20_000):
        text = "".join(rng.choices(_SECRET_PIECES, k=rng.randint(1, 10)))
        covered = {i for start, end in secrets._spans(text) for i in range(start, end)}
        before = _removed_before_4039(text)
        removing += bool(before)
        assert before <= covered, text
        for pattern in secrets.SECRET_PATTERNS:
            for match in pattern.regex.finditer(text):
                group = "secret" if match.groupdict().get("secret") is not None else 0
                assert set(range(*match.span(group))) <= covered, text
    assert removing >= 1000  # the comparison is not vacuous


# ── A key is closed only by its own END marker (#4039) ──────────────────


@pytest.mark.parametrize("prefix", ["ENCRYPTED ", "SSH2 ENCRYPTED ", "ANY "])
def test_labels_the_list_missed_are_detected_and_redacted(prefix: str) -> None:
    begin, end = _line("BEGIN", prefix + _PRIVATE), _line("END", prefix + _PRIVATE)
    block = begin + "\n" + _KEY_LINE + "\n" + end
    assert secrets.contains_secret(block)
    assert secrets.scan(block) == [("private-key-block", block)]
    assert secrets.redact("a\n" + block + "\nafter\n") == "a\n" + _P + "\nafter\n"


def test_a_cut_encrypted_key_is_removed_to_the_end() -> None:
    begin = _line("BEGIN", "ENCRYPTED " + _PRIVATE)
    assert secrets.redact("x\n" + begin + "\n" + (_KEY_LINE + "\n") * 3) == "x\n" + _P


def test_a_crossed_end_line_does_not_close_a_key() -> None:
    text = "a\n" + _FOREIGN + "\ntail\n" + _KEY_END + "\nafter\n"
    assert secrets.redact(text) == "a\n" + _P + "\nafter\n"


@pytest.mark.parametrize(
    "block",
    [
        _FOREIGN,
        _line("BEGIN", "PGP " + _PRIVATE + " BLOCK")
        + "\n" + _KEY_LINE + "\n" + _line("END", "PGP " + _PRIVATE),
    ],
    ids=["ec-end", "pgp-without-block"],
)  # fmt: skip
def test_a_key_with_only_a_foreign_end_line_is_removed_to_the_end(block: str) -> None:
    assert secrets.redact("a\n" + block + "\nmore\n") == "a\n" + _P


def test_a_url_credential_before_a_crossed_block_is_still_removed() -> None:
    assert secrets.redact("https://u:pw" + _FOREIGN + "@h") == "https://u:" + _P
    assert secrets.redact("https://u" + _FOREIGN_AT + ":password@h") == "https://u" + _P


def test_an_encrypted_and_a_plain_key_keep_the_text_between() -> None:
    label = "ENCRYPTED " + _PRIVATE
    encrypted = _line("BEGIN", label) + "\n" + _KEY_LINE + "\n" + _line("END", label)
    out = secrets.redact("a\n" + encrypted + "\nbetween\n" + _KEY + "\nz\n")
    assert out == "a\n" + _P + "\nbetween\n" + _P + "\nz\n"


_NOT_SECRETS = {
    label: _line("BEGIN", label) + "\n" + _KEY_LINE + "\n" + _line("END", label)
    for label in [
        "PUBLIC KEY",
        "RSA PUBLIC KEY",
        "CERTIFICATE",
        "CERTIFICATE REQUEST",
        "PGP PUBLIC KEY BLOCK",
        "PGP MESSAGE",
    ]
}
_NOT_SECRETS["prose"] = (
    "An ENCRYPTED " + _PRIVATE + " block needs a passphrase; BEGIN "
    + _PRIVATE + " opens a plain one.\n"
)  # fmt: skip


@pytest.mark.parametrize("text", _NOT_SECRETS.values(), ids=_NOT_SECRETS.keys())
def test_ordinary_text_survives(text: str) -> None:
    assert secrets.redact(text) == text
    assert secrets.scan(text) == []
    assert not secrets.contains_secret(text)
