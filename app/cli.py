from __future__ import annotations

import argparse
import json
import logging
from typing import Any

from app.clients.github import GitHubClient
from app.clients.notion import NotionClient
from app.config import get_settings
from app.core.summarizer import get_summarizer
from app.core.use_case import DocumentPullRequestUseCase
from app.logging import configure_logging

logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Document GitHub Pull Requests into Notion.")
    parser.add_argument("--pr-url", required=True, help="GitHub Pull Request URL")
    parser.add_argument("--mode", choices=["summarize", "collect"], default="summarize")
    parser.add_argument(
        "--write-notion",
        action="store_true",
        help="Create or update the Notion page. Without this flag, output JSON only.",
    )
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    github = GitHubClient(settings.github_token)
    notion = (
        NotionClient(settings.notion_token, settings.notion_database_id)
        if settings.notion_token and settings.notion_database_id
        else None
    )
    use_case = DocumentPullRequestUseCase(
        github=github,
        notion=notion,
        summarizer=get_summarizer(settings),
        max_diff_chars=settings.max_diff_chars,
    )

    try:
        if args.mode == "collect":
            result: Any = use_case.collect(args.pr_url).model_dump(mode="json")
        elif args.write_notion:
            result = use_case.document(args.pr_url)
        else:
            result = use_case.summarize(args.pr_url).model_dump(mode="json")
        print(json.dumps(result, indent=2, ensure_ascii=False))
    finally:
        github.close()
        if notion:
            notion.close()


if __name__ == "__main__":
    main()
