import pytest

from app.core.pr_url import parse_pr_url


def test_parse_pr_url() -> None:
    parsed = parse_pr_url("https://github.com/openai/openai-python/pull/123")

    assert parsed.owner == "openai"
    assert parsed.repo == "openai-python"
    assert parsed.pr_number == 123


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/openai/openai-python/pull/123",
        "https://github.com/openai/openai-python/issues/123",
        "https://github.com/openai/openai-python/pull/not-a-number",
    ],
)
def test_parse_pr_url_rejects_invalid_urls(url: str) -> None:
    with pytest.raises(ValueError):
        parse_pr_url(url)
