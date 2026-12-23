import pytest
from app.guardrails import check_request, GuardrailError, redact_output, estimate_tokens

def test_accepts_normal_message():
    assert check_request([{"role":"user","content":"Where is my order?"}],100)

def test_rejects_empty_messages():
    with pytest.raises(GuardrailError):
        check_request([],100)

def test_rejects_oversized_input():
    with pytest.raises(GuardrailError):
        check_request([{"role":"user","content":"x"*1000}],10)

def test_redacts_email():
    assert redact_output("Contact me at person@example.com") == "Contact me at [redacted-email]"

def test_estimate_tokens():
    assert estimate_tokens([{"content":"12345678"}]) == 2
