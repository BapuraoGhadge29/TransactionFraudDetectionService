import logging
import os
from contextlib import contextmanager

from langsmith import trace

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("fraud-service")

SENSITIVE_METADATA_KEYS = {
    "acc_no",
    "account",
    "account_number",
    "remarks",
}


def _safe_metadata(metadata: dict) -> dict:
    return {
        key: value
        for key, value in metadata.items()
        if key.lower() not in SENSITIVE_METADATA_KEYS
    }


@contextmanager
def trace_span(name: str, **metadata):
    safe_metadata = _safe_metadata(metadata)
    logger.info("span_start name=%s metadata=%s", name, safe_metadata)
    api_key = os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY")
    tracing_enabled = os.getenv("LANGSMITH_TRACING", "").lower() in {"true", "1", "yes"}
    tracing_enabled = tracing_enabled and bool(api_key)

    try:
        if tracing_enabled:
            with trace(
                name,
                run_type="chain",
                project_name=os.getenv(
                    "LANGSMITH_PROJECT",
                    os.getenv("LANGCHAIN_PROJECT", "transaction-fraud-detection"),
                ),
                inputs=safe_metadata,
            ):
                yield
        else:
            yield
    finally:
        logger.info("span_end name=%s", name)


def langsmith_status() -> dict:
    api_key = os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY")
    enabled = bool(api_key) and os.getenv("LANGSMITH_TRACING", "").lower() in {"true", "1", "yes"}
    return {
        "enabled": enabled,
        "project": os.getenv("LANGSMITH_PROJECT", os.getenv("LANGCHAIN_PROJECT", "transaction-fraud-detection")),
        "endpoint": os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com"),
    }
