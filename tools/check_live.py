"""Verify production pages after a daily blog commit."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


BASE = "https://bankersvascular.com"


def featured_home_url(homepage: str) -> str:
    """Return the URL in the homepage's large latest-blog card."""
    match = re.search(
        r'(?s)class="blog-list-left[^\"]*".*?href="(/blog/[^\"]+)"',
        homepage,
    )
    return match.group(1) if match else ""


def fetch(url: str) -> tuple[int, str]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "bankers-daily-blog-live-check/1.0",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError) as exc:
        return 0, str(exc)


def check(source: dict) -> dict:
    """Check the live article, listing, sitemap, and homepage highlight."""
    checks = []
    homepage_status, homepage = fetch(f"{BASE}/")
    homepage_featured_url = featured_home_url(homepage)
    for item in source.get("results", []):
        if item.get("status") not in {"Prepared", "Already Published"}:
            continue
        slug = item["slug"]
        url = f"{BASE}/blog/{slug}"
        status, body = fetch(url)
        checks.append({
            "title": item["title"],
            "url": url,
            "status": status,
            "has_slug": slug in body,
            "has_thumbnail": f"/images/blog/{slug}." in body,
        })
    for item in checks:
        slug = item["url"].rsplit("/", 1)[-1]
        item["listing_status"], listing = fetch(f"{BASE}/blog")
        item["linked_from_blog"] = f"/blog/{slug}" in listing
        item["sitemap_status"], sitemap = fetch(f"{BASE}/sitemap.xml")
        item["in_sitemap"] = f"{BASE}/blog/{slug}" in sitemap
        item["homepage_status"] = homepage_status
        item["homepage_featured_url"] = homepage_featured_url
        item["featured_on_home"] = homepage_featured_url == f"/blog/{slug}"
        item["ok"] = all((item["status"] == 200, item["has_slug"], item["listing_status"] == 200,
                          item["linked_from_blog"], item["sitemap_status"] == 200, item["in_sitemap"],
                          item["homepage_status"] == 200, item["featured_on_home"]))
    return {"base": BASE, "checks": checks, "ok": bool(checks) and all(item["ok"] for item in checks)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("live-report.json"))
    parser.add_argument(
        "--wait-seconds", type=int, default=0,
        help="Retry failed live checks for this long while deployment propagates.",
    )
    parser.add_argument(
        "--retry-seconds", type=int, default=60,
        help="Delay between live-check attempts (default: 60).",
    )
    args = parser.parse_args()
    source = json.loads(args.report.read_text(encoding="utf-8"))
    deadline = time.monotonic() + max(0, args.wait_seconds)
    result = check(source)
    while (not result["ok"] and result["checks"]
           and time.monotonic() < deadline):
        delay = min(max(1, args.retry_seconds), max(0, deadline - time.monotonic()))
        print("Live deployment is not ready; retrying in %.0f seconds." % delay,
              file=sys.stderr)
        time.sleep(delay)
        result = check(source)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
