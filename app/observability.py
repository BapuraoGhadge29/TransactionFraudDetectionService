import logging
import os
from contextlib import contextmanager

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("fraud-service")


@contextmanager
def trace_span(name: str, **metadata):
    logger.info("span_start name=%s metadata=%s", name, metadata)
    try:
        yield
    finally:
        logger.info("span_end name=%s", name)


def langsmith_status() -> dict:
    enabled = bool(os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY"))
    return {
        "enabled": enabled,
        "project": os.getenv("LANGSMITH_PROJECT", os.getenv("LANGCHAIN_PROJECT", "transaction-fraud-detection")),
    }
