from __future__ import annotations

import logging

SENSITIVE_WORDS = ("token", "secret", "key", "authorization", "bearer")


class SecretFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for word in SENSITIVE_WORDS:
            message = _mask_assignment_like_text(message, word)
        record.msg = message
        record.args = ()
        return True


def _mask_assignment_like_text(value: str, word: str) -> str:
    lowered = value.lower()
    index = lowered.find(word)
    if index == -1:
        return value
    return value[: index + len(word)] + "=***"


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logging.getLogger().addFilter(SecretFilter())
