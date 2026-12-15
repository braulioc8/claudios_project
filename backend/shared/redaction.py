"""Best-effort redaction for log messages before they leave the backend.

Keep this as the final transformation on every provider's log message. Structured
fields must not be sent separately without applying the same policy.
"""

import re


_PRIVATE_KEY = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]* )?PRIVATE KEY-----.*?-----END (?:[A-Z0-9 ]* )?PRIVATE KEY-----",
    re.IGNORECASE | re.DOTALL,
)
_FIELD = (r"(?:password|passwd|pwd|token|access[_-]?token|refresh[_-]?token|"
          r"session[_-]?token|api[_-]?key|apikey|secret|client[_-]?secret|"
          r"(?:aws[_-]?)?secret[_-]?access[_-]?key|(?:aws[_-]?)?access[_-]?key[_-]?id|"
          r"private[_-]?key|authorization|x[_-]?claudios[_-]?key|team[_-]?key|write[_-]?key|"
          r"x-api-key|x-amz-security-token)")
_QUOTED_FIELD = re.compile(
    rf"(?i)(?P<key>[\"']?\b{_FIELD}\b[\"']?\s*[=:]\s*)(?P<quote>[\"'])(?P<value>(?:\\.|[^\\])*?)(?P=quote)"
)
_UNQUOTED_FIELD = re.compile(
    rf"(?i)(?P<key>[\"']?\b{_FIELD}\b[\"']?\s*[=:]\s*)(?P<value>[^\s\"'&,;}}>]+)"
)
_BEARER = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+")
_AWS_KEY = re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")
_AWS_ACCOUNT = re.compile(r"(?<!\d)\d{12}(?!\d)")   # in ARNs and error messages; anyone can read /logs
_KNOWN_TOKEN = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|sb_(?:secret|publishable)_[A-Za-z0-9_-]{12,}|"
    r"AIza[0-9A-Za-z_-]{35}|ya29\.[A-Za-z0-9._~-]{20,}|sk-[A-Za-z0-9_-]{20,})\b"
)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_EMAIL = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")


def redact_message(message: str) -> str:
    """Replace common credentials, AWS account IDs and email addresses with ``[redacted]``.

    This is defense in depth, not a substitute for avoiding secrets in logs.
    """
    if not isinstance(message, str):
        raise TypeError("log message must be a string")
    result = _PRIVATE_KEY.sub("[redacted]", message)
    result = _BEARER.sub(lambda match: f"{match.group(1)} [redacted]", result)
    result = _QUOTED_FIELD.sub(
        lambda match: f"{match.group('key')}{match.group('quote')}[redacted]{match.group('quote')}", result
    )

    def redact_unquoted_field(match: re.Match[str]) -> str:
        prefix = result[:match.start("key")].rstrip()
        value = match.group("value")
        closing = (
            ")" if prefix.endswith("(") and value.endswith(")") else
            "]" if prefix.endswith("[") and value.endswith("]") else
            ""
        )
        return f"{match.group('key')}[redacted]{closing}"

    result = _UNQUOTED_FIELD.sub(redact_unquoted_field, result)
    result = _AWS_KEY.sub("[redacted]", result)
    result = _AWS_ACCOUNT.sub("[redacted]", result)
    result = _KNOWN_TOKEN.sub("[redacted]", result)
    result = _JWT.sub("[redacted]", result)
    return _EMAIL.sub("[redacted]", result)
