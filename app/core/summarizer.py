from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod

from anthropic import Anthropic
from pydantic import ValidationError

from app.config import Settings
from app.core.models import CollectedPullRequest, PullRequestFile, Summary
from app.core.redaction import redact_sensitive

logger = logging.getLogger(__name__)


class Summarizer(ABC):
    @abstractmethod
    def summarize(self, pr: CollectedPullRequest) -> Summary:
        raise NotImplementedError


class HeuristicSummarizer(Summarizer):
    def summarize(self, pr: CollectedPullRequest) -> Summary:
        files = sorted(pr.files, key=lambda item: item.changes, reverse=True)
        total_additions = sum(file.additions for file in files)
        total_deletions = sum(file.deletions for file in files)
        risk_level = _heuristic_risk(files, total_additions + total_deletions)
        highlighted = [
            {"file": file.filename, "why": _why_file_matters(file)}
            for file in files[: min(8, len(files))]
        ]
        labels = ", ".join(pr.metadata.labels) if pr.metadata.labels else "no labels"

        return Summary.model_validate(
            {
                "summary_short": [
                    f"PR #{pr.metadata.number} updates {len(files)} file(s) with {total_additions} additions and {total_deletions} deletions.",
                    f"Current status is {pr.metadata.notion_status}; labels: {labels}.",
                ],
                "summary_technical": [
                    "Generated without an LLM. Review the highlighted files and patches for detailed behavior changes.",
                    f"Base branch: {pr.metadata.base_branch}; head branch: {pr.metadata.head_branch}.",
                    *pr.truncation_notes,
                    *pr.redaction_notes,
                ],
                "files_highlights": highlighted,
                "breaking_changes": _guess_breaking_changes(files),
                "risk_assessment": {
                    "level": risk_level,
                    "notes": [
                        "Risk estimated heuristically from file count, change volume, and sensitive paths.",
                        "Use summarize mode with an LLM for richer semantic analysis.",
                    ],
                },
                "test_plan": [
                    "Run the project's automated test suite.",
                    "Manually verify behavior touched by the highlighted files.",
                ],
                "review_checklist": [
                    "Confirm the PR scope matches the linked issue or stated intent.",
                    "Check error handling, migrations/config changes, and backward compatibility.",
                    "Verify secrets or credentials are not present in diffs.",
                ],
                "open_questions": ["No semantic questions generated in heuristic mode."],
                "follow_ups": [
                    "Replace heuristic notes after a reviewer or LLM validates the change."
                ],
            }
        )


class AnthropicSummarizer(Summarizer):
    def __init__(self, settings: Settings) -> None:
        if not settings.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required for anthropic summarization")
        self._client = Anthropic(api_key=settings.anthropic_api_key)
        self._max_diff_chars = settings.max_diff_chars

    def summarize(self, pr: CollectedPullRequest) -> Summary:
        prompt = _build_prompt(pr, self._max_diff_chars)
        response = self._client.messages.create(
            model="claude-3-5-sonnet-latest",
            max_tokens=3000,
            temperature=0.1,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(
            block.text for block in response.content if getattr(block, "type", "") == "text"
        )
        try:
            payload = json.loads(_strip_code_fences(text))
            return Summary.model_validate(payload)
        except (json.JSONDecodeError, ValidationError) as exc:
            logger.warning(
                "LLM response did not match summary schema; falling back to heuristic: %s", exc
            )
            return HeuristicSummarizer().summarize(pr)


def get_summarizer(settings: Settings) -> Summarizer:
    if settings.llm_provider == "anthropic" and settings.anthropic_api_key:
        return AnthropicSummarizer(settings)
    return HeuristicSummarizer()


def _build_prompt(pr: CollectedPullRequest, max_diff_chars: int) -> str:
    files = sorted(pr.files, key=lambda item: item.changes, reverse=True)
    diff_chunks: list[str] = []
    used_chars = 0
    truncation_notes: list[str] = []

    for file in files:
        patch = (
            file.patch
            or "[Patch unavailable from GitHub files API, likely due to size or binary content.]"
        )
        patch = redact_sensitive(patch)
        chunk = (
            f"\nFILE: {file.filename}\n"
            f"STATUS: {file.status}; +{file.additions}/-{file.deletions}; changes={file.changes}\n"
            f"PATCH:\n{patch}\n"
        )
        if used_chars + len(chunk) > max_diff_chars:
            truncation_notes.append(
                f"Diff context truncated before {file.filename} due to MAX_DIFF_CHARS={max_diff_chars}."
            )
            break
        diff_chunks.append(chunk)
        used_chars += len(chunk)

    schema = {
        "summary_short": ["..."],
        "summary_technical": ["..."],
        "files_highlights": [{"file": "...", "why": "..."}],
        "breaking_changes": ["..."],
        "risk_assessment": {"level": "low|medium|high", "notes": ["..."]},
        "test_plan": ["..."],
        "review_checklist": ["..."],
        "open_questions": ["..."],
        "follow_ups": ["..."],
    }
    return (
        "You are a senior engineer documenting a GitHub Pull Request for reviewers.\n"
        "Return only valid JSON. Do not include markdown fences. Do not add fields.\n"
        f"Required JSON schema shape:\n{json.dumps(schema, indent=2)}\n\n"
        f"PR title: {pr.metadata.title}\n"
        f"PR URL: {pr.metadata.html_url}\n"
        f"Author: {pr.metadata.author}\n"
        f"Status: {pr.metadata.notion_status}\n"
        f"Labels: {', '.join(pr.metadata.labels)}\n"
        f"Truncation notes: {truncation_notes + pr.truncation_notes}\n"
        f"Redaction notes: {pr.redaction_notes}\n"
        f"Diffs:\n{''.join(diff_chunks)}"
    )


def _strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.removeprefix("```json").removeprefix("```").strip()
        cleaned = cleaned.removesuffix("```").strip()
    return cleaned


def _heuristic_risk(files: list[PullRequestFile], total_changes: int) -> str:
    sensitive_paths = ("migration", "auth", "security", "billing", "payment", "infra", "schema")
    touches_sensitive = any(
        any(part in file.filename.lower() for part in sensitive_paths) for file in files
    )
    if total_changes > 1000 or len(files) > 30 or touches_sensitive:
        return "high"
    if total_changes > 250 or len(files) > 10:
        return "medium"
    return "low"


def _why_file_matters(file: PullRequestFile) -> str:
    return f"{file.status} file with {file.changes} changed line(s) (+{file.additions}/-{file.deletions})."


def _guess_breaking_changes(files: list[PullRequestFile]) -> list[str]:
    candidates = [
        file.filename
        for file in files
        if any(part in file.filename.lower() for part in ("migration", "schema", "api", "contract"))
    ]
    if not candidates:
        return ["No obvious breaking changes detected heuristically."]
    return [f"Review potential compatibility impact in {name}." for name in candidates[:5]]
