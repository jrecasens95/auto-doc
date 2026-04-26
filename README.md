# GitHub Notion PR Docs MCP

Document Pull Requests automatically from GitHub into a Notion database.

This project provides:

- A Python MCP server exposing small deterministic tools for GitHub, Notion, PR URL parsing, and redaction.
- A CLI for collecting PR data or generating a structured review summary.
- Idempotent Notion upserts keyed by the `PR URL` database property.
- A dry-run friendly path that works without an LLM API key.

The goal is simple: given a GitHub Pull Request URL, collect metadata, changed files, patches, and comments; redact sensitive-looking content; produce a structured technical summary; and write a reviewer-friendly page in Notion.

## What It Writes To Notion

The generated Notion page includes these sections:

- TL;DR
- Technical Summary
- Files Touched (Highlights)
- Risks & Breaking Changes
- Test Plan
- Review Checklist
- Open Questions
- Follow-ups
- Metadata

The summarizer always emits this JSON shape and does not add extra fields:

```json
{
  "summary_short": ["..."],
  "summary_technical": ["..."],
  "files_highlights": [{ "file": "...", "why": "..." }],
  "breaking_changes": ["..."],
  "risk_assessment": { "level": "low|medium|high", "notes": ["..."] },
  "test_plan": ["..."],
  "review_checklist": ["..."],
  "open_questions": ["..."],
  "follow_ups": ["..."]
}
```

## Quick Demo

Collect PR data from a public GitHub PR without writing to Notion:

```bash
python -m app.cli \
  --pr-url https://github.com/openai/openai-python/pull/1234 \
  --mode collect
```

Generate a summary without an LLM key:

```bash
python -m app.cli \
  --pr-url https://github.com/openai/openai-python/pull/1234 \
  --mode summarize
```

Without `ANTHROPIC_API_KEY`, the project uses a heuristic summarizer based on file names, stats, labels, and patch availability. This is intentional so the repo remains useful in dry-run mode.

## Setup

### 1. Install Python Dependencies

Python 3.11+ is required.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Configure Environment

```bash
cp .env.example .env
```

Available variables:

```bash
GITHUB_TOKEN=
NOTION_TOKEN=
NOTION_DATABASE_ID=
ANTHROPIC_API_KEY=
LLM_PROVIDER=none
MAX_DIFF_CHARS=60000
LOG_LEVEL=INFO
```

`GITHUB_TOKEN` is optional for public repositories, but recommended because unauthenticated GitHub API limits are low. Use a token with the minimum repository read permissions needed for your target repos.

### 3. Create A Notion Integration

1. Go to `https://www.notion.so/my-integrations`.
2. Create an internal integration.
3. Copy the integration secret into `NOTION_TOKEN`.
4. Open your target database in Notion.
5. Share the database with your integration.
6. Copy the database ID from the Notion URL into `NOTION_DATABASE_ID`.

The code assumes the database already exists with these properties:

| Property | Type |
| --- | --- |
| Name | title |
| PR URL | url |
| Repo | rich_text or select |
| PR Number | number |
| Author | rich_text |
| Status | select: Open, Merged, Closed |
| Type | select |
| Risk | select: Low, Medium, High |
| Labels | multi_select |
| Last Head SHA | rich_text |
| Updated At | date |

Assumption: this project does not create or migrate the Notion database schema. It only queries and writes pages.

## Usage

### Collect Only

Collect GitHub metadata, files, patches, and comments. This does not call Notion and does not call an LLM.

```bash
python -m app.cli --pr-url <PR_URL> --mode collect
```

### Summarize

Generate the required JSON summary. If `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` is set, Claude is used. Otherwise, the heuristic summarizer is used.

```bash
python -m app.cli --pr-url <PR_URL> --mode summarize
```

### Write To Notion

Create or update the Notion page for the PR URL:

```bash
python -m app.cli \
  --pr-url <PR_URL> \
  --mode summarize \
  --write-notion
```

Idempotency is implemented by querying the Notion database for `PR URL == <PR_URL>`. If a page exists, the page properties are updated and page blocks are replaced. If not, a new page is created.

## MCP Server

Run the MCP server:

```bash
python -m app.mcp.server
```

Available tools:

- `parse_pr_url(pr_url)`
- `github_get_pr_metadata(owner, repo, pr_number)`
- `github_get_pr_files(owner, repo, pr_number)`
- `github_get_pr_patch(owner, repo, pr_number, filename)`
- `github_get_pr_comments(owner, repo, pr_number)`
- `redact_sensitive(text)`
- `notion_find_page_by_pr_url(pr_url)`
- `notion_upsert_pr_page(pr_url, properties, blocks)`

There is also a helper tool, `notion_build_pr_blocks`, which converts validated metadata and summary JSON into Notion blocks. It is intentionally separate from the upsert tool so agents can inspect or modify blocks before writing.

## Security Notes

This project is designed to avoid accidental credential exposure:

- Tokens are read from environment variables and `.env` is ignored by Git.
- Logs use a basic secret filter and do not intentionally print request headers or tokens.
- PR patches are passed through a redaction layer before summarization or Notion writes.
- Redaction catches common secret names and patterns such as `API_KEY`, `SECRET`, `TOKEN`, `PASSWORD`, `Authorization: Bearer ...`, `.env`, and private key file names.
- Redaction is best-effort, not a replacement for secret scanning. Run a proper secret scanner in CI for production use.

Recommended GitHub permissions:

- Public repositories: no token or a low-privilege token.
- Private repositories: read-only repository metadata and contents permissions sufficient for Pull Request file access.

Recommended Notion permissions:

- Grant the integration access only to the target database.

## GitHub API Behavior

The implementation uses GitHub REST API endpoints:

- `GET /repos/{owner}/{repo}/pulls/{pull_number}`
- `GET /repos/{owner}/{repo}/pulls/{pull_number}/files`
- `GET /repos/{owner}/{repo}/issues/{issue_number}/comments`
- `GET /repos/{owner}/{repo}/pulls/{pull_number}/comments`

PR files are paginated with `per_page=100`. The files endpoint includes `patch` when GitHub can provide it. Large or binary files may not include a patch; those are represented with a placeholder.

## Diff Size Limits

`MAX_DIFF_CHARS` limits total patch text used by the summarizer. Files with more changes are prioritized. Truncation notes are included in the summary context and in the Notion page metadata.

## Development

Run tests:

```bash
pytest
```

Format and lint:

```bash
black .
ruff check .
```

## Docker

Build:

```bash
docker build -t github-notion-pr-docs-mcp .
```

Run the MCP server:

```bash
docker run --rm --env-file .env github-notion-pr-docs-mcp
```

Run the CLI:

```bash
docker run --rm --env-file .env github-notion-pr-docs-mcp \
  python -m app.cli --pr-url <PR_URL> --mode summarize
```

## Roadmap

- GitHub Actions workflow that documents PRs automatically.
- Webhook receiver for PR opened/synchronized/closed events.
- Jira and Linear linking from branch names, labels, or PR body.
- Richer Notion block rendering for code owners, diagrams, and file groups.
- Optional persistent cache for rate limit friendliness.
- More LLM providers behind the `Summarizer` interface.

## License

MIT
