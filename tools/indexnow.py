"""IndexNow (Bing, Yandex, Seznam … and through Bing, DuckDuckGo and Yahoo): tell search engines which pages changed.

Two steps, split around the GitHub Pages deploy so engines never fetch a page before it is live:
  python3 tools/indexnow.py diff --site _site --site-url https://lotteryliveusa.com --out indexnow-urls.txt
      (in the build job: compares the new sitemap with the live one; new pages and pages whose lastmod changed)
  python3 tools/indexnow.py submit --urls indexnow-urls.txt --site-url https://lotteryliveusa.com
      (after deploy: POSTs them to api.indexnow.org, at most 10,000 per request)
The key is public by design; build.py serves it at /<key>.txt to prove the site owns it."""
import argparse
import json
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse

KEY = "b3e67979844940710d8c44d30c83911d"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def entries(xml_text: str, fetch=None) -> dict[str, str]:
    """url -> lastmod of a sitemap; for a sitemap index, of every sitemap it lists (read with fetch(url))."""
    root = ET.fromstring(xml_text)
    if root.tag.endswith("sitemapindex"):
        out: dict[str, str] = {}
        for sm in root.findall("s:sitemap", NS):
            out.update(entries(fetch(sm.findtext("s:loc", namespaces=NS)), fetch))
        return out
    return {u.findtext("s:loc", namespaces=NS): (u.findtext("s:lastmod", namespaces=NS) or "") for u in root.findall("s:url", NS)}


def _get(url: str) -> str:
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read().decode()


def diff(site: Path, site_url: str, out: Path) -> None:
    local = lambda url: (site / url.rsplit("/", 1)[1]).read_text()  # noqa: E731  (this build's own sitemap files)
    new = entries((site / "sitemap.xml").read_text(), local)
    try:
        old = entries(_get(f"{site_url}/sitemap.xml"), _get)
    except Exception as e:  # noqa: BLE001  (first deploy, or the live site is down: submit nothing rather than everything)
        print(f"live sitemap unavailable ({e}); nothing to submit")
        old = new
    changed = [u for u, m in new.items() if old.get(u) != m]
    out.write_text("\n".join(changed) + ("\n" if changed else ""))
    print(f"{len(changed)} of {len(new)} sitemap pages new or changed")


def submit(urls_file: Path, site_url: str) -> None:
    urls = [u for u in urls_file.read_text().split() if u]
    host = urlparse(site_url).hostname
    if not urls:
        print("no changed pages")
        return
    for i in range(0, len(urls), 10000):
        body = json.dumps({"host": host, "key": KEY, "keyLocation": f"{site_url}/{KEY}.txt", "urlList": urls[i:i + 10000]}).encode()
        req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body, method="POST",
                                     headers={"Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                print(f"IndexNow: {len(urls[i:i + 10000])} URLs, HTTP {r.status}")
        except urllib.error.HTTPError as e:
            # 202 Accepted is success; 403 = key not found yet, 422 = URLs not on this host, 429 = too many requests.
            print(f"::warning::IndexNow answered HTTP {e.code}: {e.read()[:200]!r}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("diff"); d.add_argument("--site", required=True); d.add_argument("--site-url", required=True); d.add_argument("--out", required=True)
    s = sub.add_parser("submit"); s.add_argument("--urls", required=True); s.add_argument("--site-url", required=True)
    a = ap.parse_args()
    site_url = a.site_url.rstrip("/")
    if a.cmd == "diff":
        diff(Path(a.site), site_url, Path(a.out))
    else:
        submit(Path(a.urls), site_url)


if __name__ == "__main__":
    sys.exit(main())
