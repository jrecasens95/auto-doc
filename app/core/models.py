from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


class PullRequestRef(BaseModel):
    owner: str
    repo: str
    pr_number: int = Field(gt=0)


class PullRequestMetadata(BaseModel):
    url: str
    html_url: str
    title: str
    number: int
    state: str
    merged: bool = False
    author: str
    labels: list[str] = Field(default_factory=list)
    head_sha: str
    base_branch: str
    head_branch: str
    created_at: datetime | None = None
    updated_at: datetime | None = None
    merged_at: datetime | None = None

    @property
    def notion_status(self) -> str:
        if self.merged:
            return "Merged"
        if self.state.lower() == "closed":
            return "Closed"
        return "Open"


class PullRequestFile(BaseModel):
    filename: str
    status: str
    additions: int = 0
    deletions: int = 0
    changes: int = 0
    patch: str | None = None


class PullRequestComment(BaseModel):
    author: str
    body: str
    url: HttpUrl | str
    created_at: datetime | None = None


class RiskAssessment(BaseModel):
    level: Literal["low", "medium", "high"]
    notes: list[str] = Field(default_factory=list)


class FileHighlight(BaseModel):
    file: str
    why: str


class Summary(BaseModel):
    summary_short: list[str]
    summary_technical: list[str]
    files_highlights: list[FileHighlight]
    breaking_changes: list[str]
    risk_assessment: RiskAssessment
    test_plan: list[str]
    review_checklist: list[str]
    open_questions: list[str]
    follow_ups: list[str]


class CollectedPullRequest(BaseModel):
    ref: PullRequestRef
    metadata: PullRequestMetadata
    files: list[PullRequestFile]
    comments: list[PullRequestComment] = Field(default_factory=list)
    truncation_notes: list[str] = Field(default_factory=list)
    redaction_notes: list[str] = Field(default_factory=list)
