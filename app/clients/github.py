from __future__ import annotations

import logging
from collections.abc import Iterator
from urllib.parse import urlparse

import httpx

from app.core.models import PullRequestComment, PullRequestFile, PullRequestMetadata

logger = logging.getLogger(__name__)


class GitHubClient:
    def __init__(self, token: str | None = None, base_url: str = "https://api.github.com") -> None:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "github-notion-pr-docs-mcp",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.Client(base_url=base_url, headers=headers, timeout=30.0)

    def close(self) -> None:
        self._client.close()

    def get_pr_metadata(self, owner: str, repo: str, pr_number: int) -> PullRequestMetadata:
        data = self._request("GET", f"/repos/{owner}/{repo}/pulls/{pr_number}")
        return PullRequestMetadata(
            url=data["url"],
            html_url=data["html_url"],
            title=data["title"],
            number=data["number"],
            state=data["state"],
            merged=bool(data.get("merged", False)),
            author=data["user"]["login"],
            labels=[label["name"] for label in data.get("labels", [])],
            head_sha=data["head"]["sha"],
            base_branch=data["base"]["ref"],
            head_branch=data["head"]["ref"],
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at"),
            merged_at=data.get("merged_at"),
        )

    def get_pr_files(self, owner: str, repo: str, pr_number: int) -> list[PullRequestFile]:
        files: list[PullRequestFile] = []
        for item in self._paginate(f"/repos/{owner}/{repo}/pulls/{pr_number}/files"):
            files.append(
                PullRequestFile(
                    filename=item["filename"],
                    status=item["status"],
                    additions=item.get("additions", 0),
                    deletions=item.get("deletions", 0),
                    changes=item.get("changes", 0),
                    patch=item.get("patch"),
                )
            )
        return files

    def get_pr_patch(self, owner: str, repo: str, pr_number: int, filename: str) -> str | None:
        for file in self.get_pr_files(owner, repo, pr_number):
            if file.filename == filename:
                return file.patch
        return None

    def get_pr_comments(self, owner: str, repo: str, pr_number: int) -> list[PullRequestComment]:
        comments: list[PullRequestComment] = []
        for endpoint in (
            f"/repos/{owner}/{repo}/issues/{pr_number}/comments",
            f"/repos/{owner}/{repo}/pulls/{pr_number}/comments",
        ):
            for item in self._paginate(endpoint):
                comments.append(
                    PullRequestComment(
                        author=item["user"]["login"],
                        body=item.get("body", ""),
                        url=item.get("html_url", item.get("url", "")),
                        created_at=item.get("created_at"),
                    )
                )
        return comments

    def _paginate(self, path: str) -> Iterator[dict]:
        url = path
        params = {"per_page": 100}
        while url:
            response = self._client.get(url, params=params)
            self._raise_for_status(response)
            data = response.json()
            if not isinstance(data, list):
                raise GitHubError(f"Expected list response from GitHub endpoint {path}")
            yield from data
            url = _next_link(response.headers.get("Link"))
            params = None

    def _request(self, method: str, path: str) -> dict:
        response = self._client.request(method, path)
        self._raise_for_status(response)
        data = response.json()
        if not isinstance(data, dict):
            raise GitHubError(f"Expected object response from GitHub endpoint {path}")
        return data

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        remaining = response.headers.get("X-RateLimit-Remaining")
        if remaining == "0":
            logger.warning(
                "GitHub rate limit is exhausted; retry after reset time from response headers"
            )
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            message = _extract_error_message(response)
            raise GitHubError(f"GitHub API error {response.status_code}: {message}") from exc


class GitHubError(RuntimeError):
    pass


def _next_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    for part in link_header.split(","):
        section = part.strip()
        if 'rel="next"' not in section:
            continue
        url = section.split(";", 1)[0].strip("<>")
        parsed = urlparse(url)
        return parsed.path + (f"?{parsed.query}" if parsed.query else "")
    return None


def _extract_error_message(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:200]
    if isinstance(payload, dict):
        return str(payload.get("message", payload))
    return str(payload)
