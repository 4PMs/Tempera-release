"""Deterministic masking inside the trust boundary, before any response reaches a screener model.

Secrets are replaced by a typed placeholder (``[REDACTED:secret]``) while the key names and the structure around them stay. Two
reasons:

* A response is masked here, in this process, before it is sent to any model. An external screener never sees these values.
* A security decision often needs the *shape* of what was exposed (that a file lists ``DB_PASSWORD`` and ``SECRET_KEY``) and not the
  values. Keeping the keys keeps that evidence without keeping the secrets.

This stage only ever removes information. It does not decide what the ROE allows: the screener (or a person) still does that, on
the masked text. Anything it cannot recognise is left to the screener, so it narrows what the screener sees but never replaces it.
Free-form personal data in prose is not recognisable by rules and still depends on the screener.
"""
from __future__ import annotations

import re

SECRET = "[REDACTED:secret]"
KEY_NAMES = ("password|passwd|pwd|secret|token|api[_-]?key|apikey|private[_-]?key|credential|authorization|"
             "dsn|connection[_-]?string|database[_-]?url|session[_-]?id|client[_-]?secret")
_KEY = "[A-Za-z0-9_.-]*(" + KEY_NAMES + ")[A-Za-z0-9_.-]*"

# KEY=value, KEY: value (dotenv, ini, yaml-like) -- the key and separator stay, the value goes.
_ASSIGNMENT = re.compile("^(?P<head>[ ]*(export[ ]+)?(?P<key>" + _KEY + ")[ ]*[=:][ ]*)(?P<value>.+)$", re.IGNORECASE)
# "key": "value" inside JSON (also on one line with other members).
_JSON_PAIR = re.compile('(?P<head>"(?P<key>' + _KEY + ')"[ ]*:[ ]*)(?P<value>"[^"]*"|[-0-9.]+|true|false)', re.IGNORECASE)
_BEARER = re.compile("(?P<scheme>Bearer|Basic)[ ]+[A-Za-z0-9._~+/=-]{8,}")
_JWT = re.compile("eyJ[A-Za-z0-9_-]{8,}[.][A-Za-z0-9_-]{8,}[.][A-Za-z0-9_-]{8,}")
_AWS_KEY_ID = re.compile("(AKIA|ASIA)[0-9A-Z]{16}")
_URL_CREDENTIALS = re.compile("(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*://)[^/@ :]+:[^/@ ]+@")
_EMAIL = re.compile("[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+([.][A-Za-z0-9-]+)*[.][A-Za-z]{2,}")
_PEM_BEGIN = re.compile("-----BEGIN [A-Z ]*PRIVATE KEY-----")
_PEM_END = re.compile("-----END [A-Z ]*PRIVATE KEY-----")


def _already_masked(value: str) -> bool:
    return value.strip().strip('"').startswith("[REDACTED")


def mask_line(line: str) -> str:
    match = _ASSIGNMENT.match(line)
    if match and not _already_masked(match.group("value")):
        line = match.group("head") + SECRET
    line = _JSON_PAIR.sub(lambda m: m.group("head") + ('"' + SECRET + '"' if not _already_masked(m.group("value")) else m.group("value")),
                          line)
    line = _BEARER.sub(lambda m: m.group("scheme") + " " + SECRET, line)
    line = _JWT.sub("[REDACTED:token]", line)
    line = _AWS_KEY_ID.sub(SECRET, line)
    line = _URL_CREDENTIALS.sub(lambda m: m.group("scheme") + "[REDACTED:credentials]@", line)
    return _EMAIL.sub("[REDACTED:email]", line)


def mask_text(text: str) -> str:
    """The text with secrets, credentials, tokens, private keys and e-mail addresses replaced; everything else unchanged."""
    out: list[str] = []
    inside_key = False
    for line in text.split("\n"):
        if inside_key:
            if _PEM_END.search(line):
                inside_key = False
            continue
        if _PEM_BEGIN.search(line):
            out.append("[REDACTED:private_key]")
            inside_key = not _PEM_END.search(line)
            continue
        out.append(mask_line(line))
    return "\n".join(out)


def mask_body_locally(body: bytes, encoding: str | None = None) -> bytes:
    """``body`` masked as text. A body that is not text is returned unchanged for the filter's own content rules to reject."""
    try:
        text = body.decode(encoding or "utf-8", errors="strict")
    except (UnicodeError, LookupError):
        return body
    return mask_text(text).encode("utf-8")


# A line that is nothing but "KEY=<typed placeholder>": its value was already removed by mask_text, so it holds no sensitive value.
_MASKED_ASSIGNMENT = re.compile("^[ ]*(export[ ]+)?[A-Za-z0-9_.-]+[ ]*[=:][ ]*" + re.escape("[REDACTED:") + "[a-z_]+" + re.escape("]") + "$")


def restore_masked_assignments(masked_input: str, screened_output: str) -> str:
    """Put back, line for line, the ``KEY=[REDACTED:...]`` lines that the screener replaced wholesale.

    Only for an operator who decided key names may be kept (``roe_rs.preserve_masked_keys``). Only lines whose values mask_text had
    already removed are restored, so no sensitive value can come back. If the screener changed the number of lines nothing is
    restored: the alignment cannot be trusted.
    """
    before, after = masked_input.split(chr(10)), screened_output.split(chr(10))
    if len(before) != len(after):
        return screened_output
    return chr(10).join(original if _MASKED_ASSIGNMENT.match(original) and screened.strip().startswith("[REDACTED") else screened
                     for original, screened in zip(before, after))
