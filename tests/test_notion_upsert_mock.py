import httpx

from app.clients.notion import NotionClient


def test_upsert_updates_existing_page() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/query"):
            return httpx.Response(200, json={"results": [{"id": "page-1"}]})
        if request.url.path.endswith("/pages/page-1"):
            return httpx.Response(200, json={"id": "page-1", "object": "page"})
        if request.url.path.endswith("/blocks/page-1/children") and request.method == "GET":
            return httpx.Response(200, json={"results": [], "has_more": False})
        if request.url.path.endswith("/blocks/page-1/children") and request.method == "PATCH":
            return httpx.Response(200, json={"results": []})
        return httpx.Response(404, json={"message": "not found"})

    client = NotionClient("secret_token", "database-id")
    client._client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://api.notion.com/v1"
    )

    result = client.upsert_pr_page(
        "https://github.com/acme/repo/pull/1",
        {"Name": {"title": [{"text": {"content": "PR"}}]}},
        [],
    )

    assert result["id"] == "page-1"
    assert [request.method for request in requests] == ["POST", "PATCH", "GET"]


def test_upsert_creates_when_missing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/query"):
            return httpx.Response(200, json={"results": []})
        if request.url.path.endswith("/pages"):
            return httpx.Response(200, json={"id": "new-page", "object": "page"})
        return httpx.Response(404, json={"message": "not found"})

    client = NotionClient("secret_token", "database-id")
    client._client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="https://api.notion.com/v1"
    )

    result = client.upsert_pr_page(
        "https://github.com/acme/repo/pull/1",
        {"Name": {"title": [{"text": {"content": "PR"}}]}},
        [],
    )

    assert result["id"] == "new-page"
