import importlib.util
from pathlib import Path
from unittest.mock import MagicMock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse

import pytest


SCRIPT_PATH = Path(__file__).parents[1] / ".github" / "scripts" / "check_links.py"
SPEC = importlib.util.spec_from_file_location("check_links", SCRIPT_PATH)
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)


@pytest.fixture
def opener(monkeypatch):
    mock = MagicMock()
    mock.return_value.__enter__.return_value.status = 200
    monkeypatch.setattr(checker.urllib.request, "urlopen", mock)
    monkeypatch.setattr(checker.time, "sleep", lambda _: None)
    return mock


def test_orcid_record_is_checked_through_public_api(opener):
    url = "https://orcid.org/0000-0002-1825-0097"
    assert checker.check_url(url) == (200, "")
    request = opener.call_args.args[0]
    assert request.full_url == "https://pub.orcid.org/v3.0/0000-0002-1825-0097/person"
    assert request.get_method() == "GET"
    assert request.get_header("Accept") == "application/json"


@pytest.mark.parametrize("url", [
    "https://youtu.be/abcdefghijk",
    "https://www.youtube.com/watch?v=abcdefghijk&t=30",
])
def test_youtube_video_is_checked_through_oembed(opener, url):
    assert checker.check_url(url) == (200, "")
    request = opener.call_args.args[0]
    endpoint = urlparse(request.full_url)
    assert endpoint.netloc == "www.youtube.com"
    assert endpoint.path == "/oembed"
    assert parse_qs(endpoint.query) == {
        "url": ["https://www.youtube.com/watch?v=abcdefghijk"],
        "format": ["json"],
    }
    assert request.get_method() == "GET"


@pytest.mark.parametrize("url", [
    "https://orcid.org/0000-0002-1825-0097",
    "https://youtu.be/abcdefghijk",
    "https://example.org/missing",
])
def test_missing_records_and_pages_still_fail(opener, url):
    opener.side_effect = HTTPError(url, 404, "Not Found", {}, None)
    status, error = checker.check_url(url)
    assert status == 404
    assert "404" in error
    assert opener.call_count == 1


def test_regular_pages_keep_their_original_url(opener):
    url = "https://example.org/page"
    assert checker.check_url(url) == (200, "")
    request = opener.call_args.args[0]
    assert request.full_url == url
    assert request.get_method() == "HEAD"


@pytest.mark.parametrize("status", [429, 503])
def test_retry_preserves_final_http_status(opener, status):
    opener.side_effect = HTTPError("https://example.org", status, "Retry later", {}, None)
    actual, error = checker.check_url("https://example.org")
    assert actual == status
    assert str(status) in error
    assert opener.call_count == 2


def test_retry_can_recover(opener):
    opener.side_effect = [
        HTTPError("https://example.org", 503, "Retry later", {}, None),
        opener.return_value,
    ]
    assert checker.check_url("https://example.org") == (200, "")
    assert opener.call_count == 2


def test_retry_connection_error_is_reported(opener):
    opener.side_effect = [
        HTTPError("https://example.org", 429, "Retry later", {}, None),
        URLError("Connection failed"),
    ]
    status, error = checker.check_url("https://example.org")
    assert status is None
    assert "Connection failed" in error


def test_main_reports_failed_original_link(opener, monkeypatch, capsys):
    url = "https://youtu.be/abcdefghijk"
    monkeypatch.setattr(checker, "extract_urls", lambda _: [(url, "url: " + url)])
    opener.side_effect = HTTPError(url, 404, "Not Found", {}, None)
    assert checker.main() == 1
    assert f"URL    : {url}" in capsys.readouterr().out
