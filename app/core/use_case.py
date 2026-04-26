from __future__ import annotations

import logging

from app.clients.github import GitHubClient
from app.clients.notion import NotionClient, build_notion_properties, build_pr_page_blocks
from app.core.models import CollectedPullRequest, Summary
from app.core.pr_url import parse_pr_url
from app.core.redaction import has_sensitive_content, redact_sensitive
from app.core.summarizer import Summarizer

logger = logging.getLogger(__name__)


class DocumentPullRequestUseCase:
    def __init__(
        self,
        github: GitHubClient,
        notion: NotionClient | None,
        summarizer: Summarizer,
        max_diff_chars: int,
    ) -> None:
        self.github = github
        self.notion = notion
        self.summarizer = summarizer
        self.max_diff_chars = max_diff_chars

    def collect(self, pr_url: str, include_comments: bool = True) -> CollectedPullRequest:
        ref = parse_pr_url(pr_url)
        metadata = self.github.get_pr_metadata(ref.owner, ref.repo, ref.pr_number)
        files = self.github.get_pr_files(ref.owner, ref.repo, ref.pr_number)
        comments = (
            self.github.get_pr_comments(ref.owner, ref.repo, ref.pr_number)
            if include_comments
            else []
        )

        redaction_notes: list[str] = []
        for file in files:
            if not file.patch:
                file.patch = "[Patch unavailable from GitHub files API.]"
                continue
            if has_sensitive_content(file.patch):
                redaction_notes.append(f"Sensitive-looking content redacted in {file.filename}.")
                file.patch = redact_sensitive(file.patch)

        truncation_notes = _apply_diff_budget(files, self.max_diff_chars)
        return CollectedPullRequest(
            ref=ref,
            metadata=metadata,
            files=files,
            comments=comments,
            truncation_notes=truncation_notes,
            redaction_notes=redaction_notes,
        )

    def summarize(self, pr_url: str) -> Summary:
        return self.summarizer.summarize(self.collect(pr_url))

    def document(self, pr_url: str) -> dict:
        if self.notion is None:
            raise ValueError("NOTION_TOKEN and NOTION_DATABASE_ID are required to write to Notion")
        collected = self.collect(pr_url)
        summary = self.summarizer.summarize(collected)
        properties = build_notion_properties(
            pr_url,
            collected.ref.owner,
            collected.ref.repo,
            collected.metadata,
            summary,
        )
        blocks = build_pr_page_blocks(
            collected.metadata,
            summary,
            files_count=len(collected.files),
            truncation_notes=collected.truncation_notes,
            redaction_notes=collected.redaction_notes,
        )
        return self.notion.upsert_pr_page(pr_url, properties, blocks)


def _apply_diff_budget(files: list, max_chars: int) -> list[str]:
    notes: list[str] = []
    used = 0
    for file in sorted(files, key=lambda item: item.changes, reverse=True):
        patch = file.patch or ""
        if used + len(patch) <= max_chars:
            used += len(patch)
            continue
        remaining = max(max_chars - used, 0)
        if remaining > 0:
            file.patch = patch[:remaining] + "\n[TRUNCATED due to MAX_DIFF_CHARS]"
            used = max_chars
        else:
            file.patch = "[TRUNCATED due to MAX_DIFF_CHARS]"
        notes.append(f"Patch for {file.filename} was truncated due to MAX_DIFF_CHARS={max_chars}.")
    return notes
