from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.models import PullRequestMetadata, Summary

NOTION_VERSION = "2022-06-28"


class NotionClient:
    def __init__(
        self, token: str, database_id: str, base_url: str = "https://api.notion.com/v1"
    ) -> None:
        self.database_id = database_id
        self._client = httpx.Client(
            base_url=base_url,
            headers={
                "Authorization": f"Bearer {token}",
                "Notion-Version": NOTION_VERSION,
                "Content-Type": "application/json",
                "User-Agent": "github-notion-pr-docs-mcp",
            },
            timeout=30.0,
        )

    def close(self) -> None:
        self._client.close()

    def find_page_by_pr_url(self, pr_url: str) -> dict[str, Any] | None:
        payload = {"filter": {"property": "PR URL", "url": {"equals": pr_url}}, "page_size": 1}
        response = self._client.post(f"/databases/{self.database_id}/query", json=payload)
        self._raise_for_status(response)
        results = response.json().get("results", [])
        return results[0] if results else None

    def upsert_pr_page(
        self,
        pr_url: str,
        properties: dict[str, Any],
        blocks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        existing = self.find_page_by_pr_url(pr_url)
        if existing:
            page_id = existing["id"]
            page = self._patch(f"/pages/{page_id}", {"properties": properties})
            self.replace_page_blocks(page_id, blocks)
            return page

        response = self._client.post(
            "/pages",
            json={
                "parent": {"database_id": self.database_id},
                "properties": properties,
                "children": blocks[:100],
            },
        )
        self._raise_for_status(response)
        return response.json()

    def replace_page_blocks(self, page_id: str, blocks: list[dict[str, Any]]) -> None:
        children = self._list_block_children(page_id)
        for child in children:
            self._delete(f"/blocks/{child['id']}")
        for chunk in _chunks(blocks, 100):
            response = self._client.patch(f"/blocks/{page_id}/children", json={"children": chunk})
            self._raise_for_status(response)

    def _list_block_children(self, block_id: str) -> list[dict[str, Any]]:
        children: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params = {"page_size": 100}
            if cursor:
                params["start_cursor"] = cursor
            response = self._client.get(f"/blocks/{block_id}/children", params=params)
            self._raise_for_status(response)
            payload = response.json()
            children.extend(payload.get("results", []))
            if not payload.get("has_more"):
                break
            cursor = payload.get("next_cursor")
        return children

    def _patch(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = self._client.patch(path, json=payload)
        self._raise_for_status(response)
        return response.json()

    def _delete(self, path: str) -> None:
        response = self._client.delete(path)
        self._raise_for_status(response)

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            message = _extract_error_message(response)
            raise NotionError(f"Notion API error {response.status_code}: {message}") from exc


class NotionError(RuntimeError):
    pass


def build_notion_properties(
    pr_url: str,
    owner: str,
    repo: str,
    metadata: PullRequestMetadata,
    summary: Summary,
) -> dict[str, Any]:
    return {
        "Name": {
            "title": [{"text": {"content": f"{owner}/{repo}#{metadata.number}: {metadata.title}"}}]
        },
        "PR URL": {"url": pr_url},
        "Repo": {"rich_text": [{"text": {"content": f"{owner}/{repo}"}}]},
        "PR Number": {"number": metadata.number},
        "Author": {"rich_text": [{"text": {"content": metadata.author}}]},
        "Status": {"select": {"name": metadata.notion_status}},
        "Type": {"select": {"name": _type_from_labels(metadata.labels)}},
        "Risk": {"select": {"name": summary.risk_assessment.level.title()}},
        "Labels": {"multi_select": [{"name": label[:100]} for label in metadata.labels]},
        "Last Head SHA": {"rich_text": [{"text": {"content": metadata.head_sha}}]},
        "Updated At": {"date": {"start": datetime.now(tz=UTC).isoformat()}},
    }


def build_pr_page_blocks(
    metadata: PullRequestMetadata,
    summary: Summary,
    files_count: int,
    truncation_notes: list[str],
    redaction_notes: list[str],
) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    blocks.extend(_section("TL;DR", summary.summary_short))
    blocks.extend(_section("Technical Summary", summary.summary_technical))
    blocks.extend(
        _section(
            "Files Touched (Highlights)",
            [f"{item.file}: {item.why}" for item in summary.files_highlights],
        )
    )
    blocks.extend(
        _section(
            "Risks & Breaking Changes",
            [
                f"Risk: {summary.risk_assessment.level.title()}",
                *summary.risk_assessment.notes,
                *summary.breaking_changes,
            ],
        )
    )
    blocks.extend(_section("Test Plan", summary.test_plan, checked=False))
    blocks.extend(_section("Review Checklist", summary.review_checklist, checked=False, todo=True))
    blocks.extend(_section("Open Questions", summary.open_questions))
    blocks.extend(_section("Follow-ups", summary.follow_ups))
    blocks.extend(
        _section(
            "Metadata",
            [
                f"Status: {metadata.notion_status}",
                f"Author: {metadata.author}",
                f"Head SHA: {metadata.head_sha}",
                f"Base branch: {metadata.base_branch}",
                f"Head branch: {metadata.head_branch}",
                f"Files changed: {files_count}",
                *truncation_notes,
                *redaction_notes,
            ],
        )
    )
    return blocks


def _section(
    title: str, items: list[str], checked: bool = False, todo: bool = False
) -> list[dict[str, Any]]:
    blocks = [_heading(title)]
    if not items:
        items = ["None."]
    for item in items:
        blocks.append(_todo(item, checked) if todo else _bullet(item))
    return blocks


def _heading(text: str) -> dict[str, Any]:
    return {"object": "block", "type": "heading_2", "heading_2": {"rich_text": [_text(text)]}}


def _bullet(text: str) -> dict[str, Any]:
    return {
        "object": "block",
        "type": "bulleted_list_item",
        "bulleted_list_item": {"rich_text": [_text(text[:1900])]},
    }


def _todo(text: str, checked: bool) -> dict[str, Any]:
    return {
        "object": "block",
        "type": "to_do",
        "to_do": {"rich_text": [_text(text[:1900])], "checked": checked},
    }


def _text(content: str) -> dict[str, Any]:
    return {"type": "text", "text": {"content": content}}


def _type_from_labels(labels: list[str]) -> str:
    lowered = {label.lower() for label in labels}
    for candidate in ("bug", "feature", "docs", "refactor", "chore"):
        if candidate in lowered:
            return candidate.title()
    return "PR"


def _chunks(items: list[dict[str, Any]], size: int) -> list[list[dict[str, Any]]]:
    return [items[index : index + size] for index in range(0, len(items), size)]


def _extract_error_message(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:200]
    if isinstance(payload, dict):
        return str(payload.get("message", payload))
    return str(payload)
