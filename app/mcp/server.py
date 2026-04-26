from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from app.clients.github import GitHubClient
from app.clients.notion import NotionClient, build_pr_page_blocks
from app.config import get_settings
from app.core.pr_url import parse_pr_url as parse_pr_url_impl
from app.core.redaction import redact_sensitive as redact_sensitive_impl
from app.logging import configure_logging

settings = get_settings()
configure_logging(settings.log_level)

mcp = FastMCP("github-notion-pr-docs")


def _github() -> GitHubClient:
    return GitHubClient(settings.github_token)


def _notion() -> NotionClient:
    if not settings.notion_token or not settings.notion_database_id:
        raise ValueError("NOTION_TOKEN and NOTION_DATABASE_ID are required for Notion tools")
    return NotionClient(settings.notion_token, settings.notion_database_id)


@mcp.tool()
def parse_pr_url(pr_url: str) -> dict[str, Any]:
    """Parse a GitHub Pull Request URL into owner, repo, and PR number."""
    return parse_pr_url_impl(pr_url).model_dump()


@mcp.tool()
def github_get_pr_metadata(owner: str, repo: str, pr_number: int) -> dict[str, Any]:
    """Fetch GitHub Pull Request metadata."""
    client = _github()
    try:
        return client.get_pr_metadata(owner, repo, pr_number).model_dump(mode="json")
    finally:
        client.close()


@mcp.tool()
def github_get_pr_files(owner: str, repo: str, pr_number: int) -> list[dict[str, Any]]:
    """Fetch paginated GitHub Pull Request files, including patches when GitHub provides them."""
    client = _github()
    try:
        return [
            item.model_dump(mode="json") for item in client.get_pr_files(owner, repo, pr_number)
        ]
    finally:
        client.close()


@mcp.tool()
def github_get_pr_patch(owner: str, repo: str, pr_number: int, filename: str) -> str | None:
    """Return the patch for a single Pull Request file when available."""
    client = _github()
    try:
        return client.get_pr_patch(owner, repo, pr_number, filename)
    finally:
        client.close()


@mcp.tool()
def github_get_pr_comments(owner: str, repo: str, pr_number: int) -> list[dict[str, Any]]:
    """Fetch issue and inline review comments for a Pull Request."""
    client = _github()
    try:
        return [
            item.model_dump(mode="json") for item in client.get_pr_comments(owner, repo, pr_number)
        ]
    finally:
        client.close()


@mcp.tool()
def redact_sensitive(text: str) -> str:
    """Redact sensitive-looking lines and assignments from text."""
    return redact_sensitive_impl(text)


@mcp.tool()
def notion_find_page_by_pr_url(pr_url: str) -> dict[str, Any] | None:
    """Find a Notion database page by the PR URL property."""
    client = _notion()
    try:
        return client.find_page_by_pr_url(pr_url)
    finally:
        client.close()


@mcp.tool()
def notion_upsert_pr_page(
    pr_url: str,
    properties: dict[str, Any],
    blocks: list[dict[str, Any]],
) -> dict[str, Any]:
    """Create or update a Notion page using PR URL idempotency."""
    client = _notion()
    try:
        return client.upsert_pr_page(pr_url, properties, blocks)
    finally:
        client.close()


@mcp.tool()
def notion_build_pr_blocks(
    metadata: dict[str, Any],
    summary: dict[str, Any],
    files_count: int,
    truncation_notes: list[str] | None = None,
    redaction_notes: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Build Notion blocks for a PR summary payload."""
    from app.core.models import PullRequestMetadata, Summary

    return build_pr_page_blocks(
        PullRequestMetadata.model_validate(metadata),
        Summary.model_validate(summary),
        files_count,
        truncation_notes or [],
        redaction_notes or [],
    )


if __name__ == "__main__":
    mcp.run()
