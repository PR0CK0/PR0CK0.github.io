"""
Extracts URLs from tyler-procko.yaml and checks them with HTTP HEAD requests,
using public APIs for ORCID records and YouTube videos. Exits with code 1 and
prints a report if any links fail, so GitHub Actions reports the failure.
"""

import re
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

YAML_PATH = Path(__file__).resolve().parents[2] / "public/data/tyler-procko.yaml"

# Fields that contain URLs
URL_FIELDS = re.compile(
    r'^\s+(?:url|repo_url|org_url|doi|thesis_url|advisor_url|website)\s*:\s*(.+)$'
)

TIMEOUT = 10  # seconds per request
RETRY_CODES = {429, 503}  # retry once on rate-limit / temporary unavailable
SKIP_PREFIXES = ("mailto:",)

# Domains that reliably block headless requests with 403/405 — not real link rot
BOT_BLOCKED_DOMAINS = {
    "linkedin.com",
    "ssrn.com",
    "papers.ssrn.com",
    "researchgate.net",
    "upwork.com",
    "fiverr.com",
    "medium.com",
    "substack.com",
    "acm.org",
    "dl.acm.org",
    "mdpi.com",
    "arc.aiaa.org",
    "peer.asee.org",
    "asee.org",
    "crates.io",
    "doi.org",
    "scholar.google.com",
    "ldjam.com",  # Ludum Dare jam pages return 400; site unreliable
    "ieeexplore.ieee.org",  # returns 418 to headless requests intermittently
}

# Sites that are live but have broken/self-signed SSL certs — check with SSL verification disabled.
SSL_SKIP_DOMAINS = {
    "quietprofessionalsllc.com",
}

def extract_urls(path: Path) -> list[tuple[str, str]]:
    """Return list of (url, context_line) pairs from the YAML."""
    results = []
    text = path.read_text(encoding="utf-8")
    for line in text.splitlines():
        m = URL_FIELDS.match(line)
        if not m:
            continue
        raw = m.group(1).strip().strip("'\"")
        if not raw or any(raw.startswith(p) for p in SKIP_PREFIXES):
            continue
        # doi fields are sometimes bare DOI strings, not full URLs
        if raw.startswith("10."):
            raw = f"https://doi.org/{raw}"
        if raw.startswith("http"):
            results.append((raw, line.strip()))
    return results


def check_url(url: str, verify_ssl: bool = True) -> tuple[int | None, str]:
    """Return (status_code, error_message). status_code None means request failed."""
    import ssl as _ssl
    headers = {"User-Agent": "Mozilla/5.0 (link-checker; procko.pro)"}
    method = "HEAD"
    parsed = urllib.parse.urlparse(url)
    domain = (parsed.hostname or "").removeprefix("www.")
    record_id = parsed.path.strip("/")
    if domain == "orcid.org" and re.fullmatch(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]", record_id):
        url = f"https://pub.orcid.org/v3.0/{record_id}/person"
        headers["Accept"] = "application/json"
        method = "GET"
    video_id = ""
    if domain == "youtu.be":
        video_id = record_id
    elif domain == "youtube.com" and parsed.path == "/watch":
        video_id = urllib.parse.parse_qs(parsed.query).get("v", [""])[0]
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        query = urllib.parse.urlencode({
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "format": "json",
        })
        url = f"https://www.youtube.com/oembed?{query}"
        method = "GET"
    req = urllib.request.Request(url, headers=headers, method=method)
    ctx = None if verify_ssl else _ssl.create_default_context()
    if ctx:
        ctx.check_hostname = False
        ctx.verify_mode = _ssl.CERT_NONE
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
            return resp.status, ""
    except urllib.error.HTTPError as e:
        if e.code in RETRY_CODES:
            time.sleep(3)
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
                    return resp.status, ""
            except urllib.error.HTTPError as e2:
                return e2.code, str(e2)
            except Exception as e2:
                return None, str(e2)
        return e.code, str(e)
    except Exception as e:
        return None, str(e)


def main() -> int:
    urls = extract_urls(YAML_PATH)
    print(f"Checking {len(urls)} URLs from {YAML_PATH.name}...")

    broken: list[tuple[str, str, int | None, str]] = []

    for url, context in urls:
        domain = urllib.parse.urlparse(url).netloc.removeprefix("www.")
        if domain in BOT_BLOCKED_DOMAINS:
            print(f"  –  [SKIP]  {url}")
            continue
        verify_ssl = domain not in SSL_SKIP_DOMAINS
        status, err = check_url(url, verify_ssl=verify_ssl)
        symbol = "✓" if status and 200 <= status < 400 else "✗"
        print(f"  {symbol}  [{status or 'ERR'}]  {url}")
        if not status or status >= 400:
            broken.append((url, context, status, err))

    if broken:
        print(f"\n{'─'*60}")
        print(f"❌  {len(broken)} broken link(s) found:\n")
        for url, ctx, status, err in broken:
            print(f"  URL    : {url}")
            print(f"  Status : {status or 'connection error'}")
            if err:
                print(f"  Error  : {err}")
            print(f"  Source : {ctx}")
            print()
        return 1

    print(f"\n✅  All {len(urls)} links OK.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
