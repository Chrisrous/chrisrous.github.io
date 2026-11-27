#!/usr/bin/env python3
"""Check this static portfolio. Remote checks use public sources only."""
import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, unquote
from urllib.request import HTTPRedirectHandler, Request, build_opener
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://chrisrous.github.io/"
PUBLIC_LINKS = {
    "https://github.com/Chrisrous",
    "https://github.com/Chrisrous-Projects",
    "https://github.com/Chrisrous/chrisrous.github.io",
    "https://github.com/Chrisrous/Chris-Sound-Module",
    "https://github.com/Chrisrous/Chris-Narratives-Hits",
    "https://github.com/Chrisrous/Chris-Sound-Module/releases/latest",
    "https://github.com/Chrisrous/Chris-Narratives-Hits/releases/latest",
    "https://www.nexusmods.com/stellaris/mods/176",
    "https://www.nexusmods.com/stellaris/mods/180",
    "https://www.nexusmods.com/starfield/mods/17800",
    "https://steamcommunity.com/sharedfiles/filedetails/?id=3496262792",
    "https://steamcommunity.com/sharedfiles/filedetails/?id=3656155518",
}
PUBLIC_REPOS = {"Chrisrous/Chris-Sound-Module", "Chrisrous/Chris-Narratives-Hits"}
ALLOWED_HOSTS = {"github.com", "api.github.com", "www.nexusmods.com",
                 "nexusmods.com", "steamcommunity.com", "chrisrous.github.io"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.ids = set()
        self.links = []
        self.assets = []
        self.releases = {}
        self.errors = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        ident = a.get("id")
        if ident:
            if ident in self.ids:
                self.errors.append(f"Duplicate ID: {ident}")
            self.ids.add(ident)
        if tag not in VOID:
            self.stack.append(tag)
        if tag == "a":
            self.links.append(a.get("href", ""))
        if tag == "img":
            if "alt" not in a:
                self.errors.append("Image without alt attribute")
            self.assets.append(a.get("src", ""))
        if tag == "link" and a.get("rel") in ("stylesheet", "icon", "apple-touch-icon"):
            self.assets.append(a.get("href", ""))
        if tag in {"script", "iframe", "object", "embed", "form"}:
            self.errors.append(f"Unexpected active or embedded content: {tag}")
        if "data-release-repo" in a:
            repo = a["data-release-repo"]
            tag_name = a.get("data-release-version", "")
            if repo in self.releases or repo not in PUBLIC_REPOS or not re.fullmatch(r"v?\d+(?:\.\d+){1,3}", tag_name):
                self.errors.append(f"Unexpected release reference: {repo}")
            self.releases[repo] = tag_name

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"Unmatched closing tag: {tag}")
        else:
            self.stack.pop()


def check_local():
    page = Page()
    page.feed((ROOT / "index.html").read_text(encoding="utf-8"))
    page.close()
    if page.stack:
        page.errors.append(f"Unclosed tags: {page.stack}")
    for link in page.links:
        if link.startswith("#"):
            if unquote(link[1:]) not in page.ids:
                page.errors.append(f"Missing anchor: {link}")
        elif link not in PUBLIC_LINKS:
            page.errors.append(f"Link not on public allowlist: {link}")
    missing = PUBLIC_LINKS.difference(page.links)
    if missing:
        page.errors.append(f"Missing public links: {sorted(missing)}")
    for asset in page.assets:
        path = (ROOT / asset).resolve()
        if not asset or not path.is_relative_to(ROOT) or not path.is_file():
            page.errors.append(f"Missing or nonlocal asset: {asset}")
    if set(page.releases) != PUBLIC_REPOS:
        page.errors.append("Unexpected release coverage")
    css = (ROOT / "styles.css").read_text(encoding="utf-8")
    stripped = re.sub(r"/\*.*?\*/|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", "", css, flags=re.S)
    balance = 0
    for ch in stripped:
        if ch == "{":
            balance += 1
        elif ch == "}":
            balance -= 1
            if balance < 0:
                break
    if balance != 0:
        page.errors.append("Unbalanced CSS block braces")
    try:
        sitemap = ET.parse(ROOT / "sitemap.xml")
        if sitemap.findtext(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc") != SITE:
            page.errors.append("Unexpected sitemap URL")
    except (OSError, ET.ParseError) as exc:
        page.errors.append(f"Invalid sitemap: {exc}")
    if f"Sitemap: {SITE}sitemap.xml" not in (ROOT / "robots.txt").read_text(encoding="utf-8"):
        page.errors.append("Missing sitemap reference in robots.txt")
    if page.errors:
        for error in page.errors:
            print("ERROR:", error)
        return None
    print(f"PASS: {len(page.ids)} IDs, {len(page.links)} navigation links, "
          f"{len(page.assets)} local asset references, CSS block and sitemap checks.")
    return page


class PublicRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != "https" or target.hostname not in ALLOWED_HOSTS or target.username or target.password or target.port not in (None, 443):
            raise URLError("Redirect outside public allowlist")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = build_opener(PublicRedirects())


def fetch(url, as_json=False):
    request = Request(url, headers={
        "User-Agent": "Chrisrous-portfolio-check/1.0",
        "Accept": "application/vnd.github+json" if as_json else "*/*",
    })
    with OPENER.open(request, timeout=8) as response:
        if as_json:
            return json.loads(response.read(262144))
        return response.status


def check_remote(page):
    failures = 0
    for url in sorted(PUBLIC_LINKS | {SITE}):
        try:
            print(f"HTTP {fetch(url)} {url}")
        except HTTPError as exc:
            if exc.code in (404, 410):
                failures += 1
                print(f"ERROR: HTTP {exc.code} {url}")
            else:
                print(f"WARNING: HTTP {exc.code}; availability inconclusive: {url}")
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            print(f"WARNING: availability inconclusive: {url} ({type(exc).__name__})")
    for repo in sorted(PUBLIC_REPOS):
        try:
            release = fetch(f"https://api.github.com/repos/{repo}/releases/latest", as_json=True)
            tag = release.get("tag_name")
            if release.get("draft") or release.get("prerelease") or not isinstance(tag, str) or not re.fullmatch(r"v?\d+(?:\.\d+){1,3}", tag):
                raise ValueError("Unexpected release format")
            print(f"{repo}: latest public stable release {tag}")
            if tag != page.releases[repo]:
                print(f"WARNING: displayed snapshot {page.releases[repo]} differs; review before updating.")
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, AttributeError) as exc:
            print(f"WARNING: release check inconclusive: {repo} ({type(exc).__name__})")
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remote", action="store_true", help="Check public links and latest stable GitHub releases")
    args = parser.parse_args()
    page = check_local()
    if page is None:
        return 1
    return int(bool(check_remote(page))) if args.remote else 0


if __name__ == "__main__":
    sys.exit(main())
