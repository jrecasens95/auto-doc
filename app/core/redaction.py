from __future__ import annotations

import re

SECRET_PATTERNS = [
    re.compile(
        r"(?i)(api[_-]?key|secret|token|password|passwd|private[_-]?key)\s*[:=]\s*['\"]?[^'\"\s]+"
    ),
    re.compile(r"(?i)(authorization:\s*bearer\s+)[A-Za-z0-9._~+/=-]+"),
    re.compile(r"(?i)(x-api-key:\s*)[A-Za-z0-9._~+/=-]+"),
    re.compile(r"(?i)(\.env(\.[A-Za-z0-9_-]+)?|id_rsa|id_ed25519)"),
]


def redact_sensitive(text: str) -> str:
    redacted_lines: list[str] = []
    for line in text.splitlines():
        if _line_looks_sensitive(line):
            redacted_lines.append("[REDACTED: possible secret]")
            continue
        redacted = line
        for pattern in SECRET_PATTERNS:
            redacted = pattern.sub(_replacement, redacted)
        redacted_lines.append(redacted)
    return "\n".join(redacted_lines)


def has_sensitive_content(text: str) -> bool:
    return redact_sensitive(text) != text


def _line_looks_sensitive(line: str) -> bool:
    lowered = line.lower()
    secret_name = any(
        word in lowered
        for word in (
            "api_key",
            "apikey",
            "secret",
            "token",
            "password",
            "private_key",
            "authorization: bearer",
            ".env",
        )
    )
    return secret_name and line.startswith(("+", "-"))


def _replacement(match: re.Match[str]) -> str:
    text = match.group(0)
    if ":" in text:
        return text.split(":", 1)[0] + ": [REDACTED]"
    if "=" in text:
        return text.split("=", 1)[0] + "=[REDACTED]"
    return "[REDACTED]"
