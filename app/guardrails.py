import re

SENSITIVE_PATTERNS = [
    r"\b\d{16,19}\b",
    r"(?i)\b(?:dob|date of birth|address|ssn|password|pin)\b",
]


def sanitize_account_data(text: str) -> str:
    sanitized = text
    for pattern in SENSITIVE_PATTERNS:
        sanitized = re.sub(pattern, "[REDACTED]", sanitized)
    return sanitized


def validate_outbound_payload(payload: dict) -> dict:
    allowed_top_level = {"rule_id", "rule_name", "institution_context"}
    return {key: payload[key] for key in allowed_top_level if key in payload}
