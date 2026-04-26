from app.core.redaction import has_sensitive_content, redact_sensitive


def test_redacts_secret_lines_in_diff() -> None:
    text = "+API_KEY=sk-live-secret\n+normal = True"

    result = redact_sensitive(text)

    assert "sk-live-secret" not in result
    assert "[REDACTED" in result
    assert "+normal = True" in result
    assert has_sensitive_content(text)


def test_redacts_authorization_header() -> None:
    text = "Authorization: Bearer abc.def.ghi"

    result = redact_sensitive(text)

    assert "abc.def.ghi" not in result
    assert "Authorization" in result
