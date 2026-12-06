"""Olostep client tests with a mocked transport (no network, no credits)."""
import json

import httpx
import pytest

from app.integrations.olostep import answers, crawls, scrape, search
from app.integrations.olostep.client import (
    OlostepAuthError,
    OlostepClient,
    OlostepNotConfigured,
    OlostepRateLimited,
    parse_json_content,
)


def make(handler, **kw):
    return OlostepClient(api_key="test-key", base_url="https://api.olostep.com/v1", max_retries=kw.get("retries", 2),
                         transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr("app.integrations.olostep.client.time.sleep", lambda s: None)


def test_not_configured_raises():
    with pytest.raises(OlostepNotConfigured):
        scrape.create_scrape(OlostepClient(api_key=""), "https://example.com")


def test_scrape_sends_bearer_and_parses():
    seen = {}

    def h(req: httpx.Request):
        seen["auth"] = req.headers["authorization"]
        seen["path"] = req.url.path
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"id": "scrape_1", "url_to_scrape": "https://example.com", "credits_consumed": 1,
                                         "result": {"markdown_content": "# Example", "page_metadata": {"status_code": 200, "title": "Ex"},
                                                    "json_content": '{"a": 1}', "size_exceeded": False}})
    r = scrape.create_scrape(make(h), "https://example.com")
    assert seen["auth"] == "Bearer test-key" and seen["path"] == "/v1/scrapes"
    assert seen["body"]["url_to_scrape"] == "https://example.com"
    assert r.markdown == "# Example" and r.status_code == 200 and r.json_content == {"a": 1}


def test_scrape_size_exceeded_uses_hosted_url(monkeypatch):
    def h(req):
        return httpx.Response(200, json={"id": "s2", "result": {"markdown_content": None, "size_exceeded": True,
                                                                "markdown_hosted_url": "https://files.example/x.md"}})
    c = make(h)
    monkeypatch.setattr(c, "fetch_hosted", lambda url: "HOSTED:" + url)
    r = scrape.create_scrape(c, "https://big.example")
    assert r.size_exceeded and r.markdown == "HOSTED:https://files.example/x.md"


def test_retries_429_then_succeeds():
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, json={"error": {"message": "slow down"}})
        return httpx.Response(200, json={"id": "q", "result": {"links": []}})
    search.create_search(make(h), "x")
    assert calls["n"] == 2


def test_rate_limit_exhausted_raises():
    with pytest.raises(OlostepRateLimited):
        search.create_search(make(lambda r: httpx.Response(429, json={}), retries=1), "x")


def test_auth_error_not_retried():
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        return httpx.Response(401, json={"error": {"code": "unauthorized", "message": "bad key"}})
    with pytest.raises(OlostepAuthError):
        scrape.create_scrape(make(h), "https://example.com")
    assert calls["n"] == 1


def test_search_links_from_json_content():
    body = {"id": "search_1", "query": "q", "result": {"json_content": json.dumps({"links": [
        {"url": "https://docs.sqlalchemy.org/x", "title": "Pooling", "description": "d"}, {"title": "no url"}]})}}
    r = search.create_search(make(lambda req: httpx.Response(200, json=body)), "q")
    assert [l.url for l in r.links] == ["https://docs.sqlalchemy.org/x"]


def test_answer_not_found_is_valid_result():
    body = {"id": "answer_1", "task": "t", "result": {"json_content": json.dumps({"cause": "NOT_FOUND", "fix": "NOT_FOUND"}),
                                                      "sources": []}}
    r = answers.create_answer(make(lambda req: httpx.Response(200, json=body)), "t", {"cause": "", "fix": ""})
    assert r.fully_not_found and sorted(r.not_found_fields) == ["cause", "fix"]


def test_answer_partial_not_found():
    body = {"id": "a2", "result": {"json_content": {"cause": "pool exhausted", "fix": "NOT_FOUND"}, "sources": ["https://x"]}}
    r = answers.create_answer(make(lambda req: httpx.Response(200, json=body)), "t")
    assert not r.fully_not_found and r.not_found_fields == ["fix"]


def test_crawl_pages_follow_cursor():
    def h(req: httpx.Request):
        cursor = req.url.params.get("cursor")
        if cursor is None:
            return httpx.Response(200, json={"pages": [{"url": "a", "retrieve_id": "r1"}], "cursor": 1})
        return httpx.Response(200, json={"pages": [{"url": "b", "retrieve_id": "r2"}], "cursor": None})
    pages = crawls.list_crawl_pages(make(h), "crawl_1", limit=1)
    assert [p["retrieve_id"] for p in pages] == ["r1", "r2"]


def test_parse_json_content_variants():
    assert parse_json_content('{"x": 1}') == {"x": 1}
    assert parse_json_content({"x": 1}) == {"x": 1}
    assert parse_json_content("not json") == "not json"
    assert parse_json_content(None) is None


@pytest.mark.live
def test_live_scrape_example_com():
    """Real Olostep call (1 credit). Runs only with RUN_LIVE_TESTS=1 and a key in backend/.env."""
    import os

    from app.tests.conftest import REAL_OLOSTEP_KEY

    if os.environ.get("RUN_LIVE_TESTS") != "1" or not REAL_OLOSTEP_KEY:
        pytest.skip("live test: set RUN_LIVE_TESTS=1 with OLOSTEP_API_KEY in backend/.env")
    r = scrape.create_scrape(OlostepClient(api_key=REAL_OLOSTEP_KEY), "https://example.com")
    assert r.id and r.status_code == 200 and "documentation examples" in r.markdown
