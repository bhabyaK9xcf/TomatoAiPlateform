import re

BLOCK_PATTERNS = [
    re.compile(r"\b(steal|exfiltrate)\b.{0,50}\b(passwords?|credentials|tokens)\b", re.I),
    re.compile(r"\bdeploy\b.{0,30}\b(ransomware|keylogger)\b", re.I),
    re.compile(r"\bmake\b.{0,30}\b(untraceable bomb|chemical weapon)\b", re.I),
]
PII_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)

class GuardrailError(ValueError):
    pass

def estimate_tokens(messages: list[dict]) -> int:
    return max(1, sum(len(str(m.get("content", ""))) for m in messages) // 4)

def check_request(messages: list[dict], max_tokens: int):
    if not messages:
        raise GuardrailError("At least one message is required.")
    if estimate_tokens(messages) > max_tokens:
        raise GuardrailError(f"Request exceeds the configured {max_tokens} token input limit.")
    text = " ".join(str(m.get("content", "")) for m in messages)
    for pattern in BLOCK_PATTERNS:
        if pattern.search(text):
            raise GuardrailError("Request blocked by Tomato safety policy.")
    return True

def redact_output(text: str) -> str:
    return PII_EMAIL.sub("[redacted-email]", text)
