from __future__ import annotations

from urllib.parse import urlparse

from app.core.models import PullRequestRef


def parse_pr_url(pr_url: str) -> PullRequestRef:
    parsed = urlparse(pr_url)
    if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        raise ValueError("PR URL must use github.com")

    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) != 4 or parts[2] != "pull":
        raise ValueError(
            "Expected GitHub PR URL format: https://github.com/{owner}/{repo}/pull/{number}"
        )

    try:
        pr_number = int(parts[3])
    except ValueError as exc:
        raise ValueError("PR number must be an integer") from exc

    return PullRequestRef(owner=parts[0], repo=parts[1], pr_number=pr_number)
