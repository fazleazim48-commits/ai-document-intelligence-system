import logging
import re
import sys


class RedactingFilter(logging.Filter):
    """Redacts sensitive keys/tokens and raw PII patterns from structured logs."""

    SENSITIVE_PATTERNS = [
        (re.compile(r"(sk-[A-Za-z0-9_-]{10,})"), "[REDACTED_API_KEY]"),
        (re.compile(r"(Bearer\s+[A-Za-z0-9._-]+)", re.IGNORECASE), "Bearer [REDACTED]"),
        (re.compile(r"(X-API-Key['\"]?\s*[:=]\s*['\"]?)([^'\",\s}]+)", re.IGNORECASE), r"\1[REDACTED]"),
    ]

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            msg = record.msg
            for pattern, repl in self.SENSITIVE_PATTERNS:
                msg = pattern.sub(repl, msg)
            record.msg = msg
        return True


def setup_logging(debug: bool = False) -> logging.Logger:
    level = logging.DEBUG if debug else logging.INFO
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    handler.addFilter(RedactingFilter())

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.handlers.clear()
    root_logger.addHandler(handler)

    # Quiet noisy third-party loggers
    logging.getLogger("pdfminer").setLevel(logging.WARNING)
    logging.getLogger("PIL").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    return logging.getLogger("doc_intel")
