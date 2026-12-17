#!/usr/bin/env python3
"""
Technical SEO Audit - crawls a website and reports technical SEO issues.

Standard library only (Python 3.8+). No API keys needed.

Usage:
    python tech_audit.py https://example.com
    python tech_audit.py https://example.com --max-pages 100 --out report.md --json issues.json

Checks:
    robots.txt, XML sitemap, HTTPS + redirects, status codes (4xx/5xx), redirect chains,
    response time, page size, <title>, meta description, canonical, meta robots/noindex,
    H1, lang, viewport, image alt text, mixed content, structured data (JSON-LD),
    Open Graph, duplicate titles/descriptions, thin pages, broken internal links,
    sitemap URLs not reached by internal links (possible orphans), deep pages (click depth > 3).
"""

import argparse
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from collections import defaultdict, deque
from html.parser import HTMLParser

USER_AGENT = "Mozilla/5.0 (compatible; Rahul09-TechSEO-Audit/1.0; +https://rahul09.com)"
TIMEOUT = 20
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


# --------------------------------------------------------------------------- fetching
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_ctx = ssl.create_default_context()
_opener_noredir = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=_ctx))


def fetch(url, max_redirects=10):
    """Fetch a URL following redirects manually so the chain is recorded."""
    chain = []
    current = url
    start = time.time()
    for _ in range(max_redirects + 1):
        req = urllib.request.Request(current, headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"})
        try:
            resp = _opener_noredir.open(req, timeout=TIMEOUT)
            body = resp.read(5_000_000)
            return {
                "url": url, "final_url": current, "status": resp.status, "chain": chain,
                "headers": {k.lower(): v for k, v in resp.headers.items()},
                "body": body, "elapsed": time.time() - start, "error": None,
            }
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                nxt = urllib.parse.urljoin(current, e.headers["Location"])
                chain.append((current, e.code))
                current = nxt
                continue
            return {"url": url, "final_url": current, "status": e.code, "chain": chain,
                    "headers": {k.lower(): v for k, v in (e.headers or {}).items()},
                    "body": b"", "elapsed": time.time() - start, "error": None}
        except Exception as e:  # DNS, timeout, TLS ...
            return {"url": url, "final_url": current, "status": 0, "chain": chain, "headers": {},
                    "body": b"", "elapsed": time.time() - start, "error": str(e)}
    return {"url": url, "final_url": current, "status": 0, "chain": chain, "headers": {},
            "body": b"", "elapsed": time.time() - start, "error": "too many redirects"}


def decode(body, headers):
    ctype = headers.get("content-type", "")
    m = re.search(r"charset=([\w-]+)", ctype, re.I)
    enc = m.group(1) if m else "utf-8"
    try:
        return body.decode(enc, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def norm(url):
    """Normalise a URL for de-duplication (drop fragment, default ports)."""
    p = urllib.parse.urlsplit(url)
    netloc = p.netloc.lower()
    if (p.scheme == "http" and netloc.endswith(":80")) or (p.scheme == "https" and netloc.endswith(":443")):
        netloc = netloc.rsplit(":", 1)[0]
    path = p.path or "/"
    return urllib.parse.urlunsplit((p.scheme.lower(), netloc, path, p.query, ""))


# --------------------------------------------------------------------------- parsing
class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = None
        self._in_title = False
        self.meta = {}
        self.links = []          # (href, rel)
        self.canonical = None
        self.h1 = []
        self._in_h1 = False
        self._h1_buf = ""
        self.lang = None
        self.images = []          # (src, alt or None)
        self.resources = []       # src/href of scripts, css, img, iframes
        self.jsonld = 0
        self._in_jsonld = False
        self.hreflang = []
        self.text_parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "title":
            self._in_title = True
            self.title = self.title or ""
        elif tag == "meta":
            key = (a.get("name") or a.get("property") or a.get("http-equiv") or "").lower()
            if key:
                self.meta[key] = a.get("content", "")
        elif tag == "link":
            rel = a.get("rel", "").lower()
            if "canonical" in rel:
                self.canonical = a.get("href")
            if "alternate" in rel and a.get("hreflang"):
                self.hreflang.append((a.get("hreflang"), a.get("href")))
            if a.get("href") and "stylesheet" in rel:
                self.resources.append(a["href"])
        elif tag == "a" and a.get("href"):
            self.links.append((a["href"], a.get("rel", "").lower()))
        elif tag == "h1":
            self._in_h1 = True
            self._h1_buf = ""
        elif tag == "img":
            self.images.append((a.get("src") or a.get("data-src", ""), a.get("alt") if "alt" in a else None))
            if a.get("src"):
                self.resources.append(a["src"])
        elif tag in ("script", "iframe"):
            if a.get("src"):
                self.resources.append(a["src"])
            if tag == "script" and "ld+json" in a.get("type", "").lower():
                self.jsonld += 1
            if tag == "script":
                self._skip += 1
        elif tag in ("style", "noscript"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "h1" and self._in_h1:
            self._in_h1 = False
            self.h1.append(self._h1_buf.strip())
        elif tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_h1:
            self._h1_buf += data
        if not self._skip:
            self.text_parts.append(data)

    @property
    def word_count(self):
        return len(re.findall(r"\w+", " ".join(self.text_parts)))


# --------------------------------------------------------------------------- audit
class Audit:
    def __init__(self, start_url, max_pages):
        self.start = norm(start_url if "://" in start_url else "https://" + start_url)
        self.host = urllib.parse.urlsplit(self.start).netloc
        self.max_pages = max_pages
        self.issues = []        # dicts: severity, check, url, detail
        self.pages = {}         # url -> data
        self.link_status = {}   # url -> status (for internal links)
        self.inlinks = defaultdict(set)
        self.depth = {}
        self.sitemap_urls = set()
        self.robots = None

    def add(self, severity, check, url, detail):
        self.issues.append({"severity": severity, "check": check, "url": url, "detail": detail})

    def same_site(self, url):
        h = urllib.parse.urlsplit(url).netloc.lower()
        return h == self.host or h == "www." + self.host or "www." + h == self.host

    # ---- site-level checks
    def check_https_and_host(self):
        p = urllib.parse.urlsplit(self.start)
        if p.scheme == "https":
            http_url = urllib.parse.urlunsplit(("http", p.netloc, p.path, "", ""))
            r = fetch(http_url)
            if r["error"] is None and r["status"] and not r["final_url"].startswith("https://"):
                self.add("high", "HTTPS", http_url, "HTTP version does not redirect to HTTPS")
        else:
            self.add("critical", "HTTPS", self.start, "Site is served over HTTP, not HTTPS")
        alt = ("www." + self.host) if not self.host.startswith("www.") else self.host[4:]
        alt_url = urllib.parse.urlunsplit((p.scheme, alt, "/", "", ""))
        r = fetch(alt_url)
        if r["error"] is None and r["status"] == 200 and urllib.parse.urlsplit(r["final_url"]).netloc != self.host:
            pass  # redirects to another host variant; fine
        elif r["error"] is None and r["status"] == 200 and not r["chain"]:
            self.add("medium", "Host duplication", alt_url,
                     f"Both {self.host} and {alt} return 200 without redirect (duplicate site versions)")

    def check_robots(self):
        p = urllib.parse.urlsplit(self.start)
        robots_url = f"{p.scheme}://{p.netloc}/robots.txt"
        r = fetch(robots_url)
        rp = urllib.robotparser.RobotFileParser()
        if r["status"] == 200:
            text = decode(r["body"], r["headers"])
            rp.parse(text.splitlines())
            self.robots = rp
            for line in text.splitlines():
                if line.lower().startswith("sitemap:"):
                    self.load_sitemap(line.split(":", 1)[1].strip())
            if re.search(r"^\s*disallow:\s*/\s*$", text, re.I | re.M):
                self.add("critical", "robots.txt", robots_url, "Contains 'Disallow: /' - may block the whole site")
            if not re.search(r"^\s*sitemap:", text, re.I | re.M):
                self.add("low", "robots.txt", robots_url, "No Sitemap: line in robots.txt")
        else:
            self.add("medium", "robots.txt", robots_url, f"robots.txt not found (status {r['status'] or r['error']})")
        if not self.sitemap_urls:
            self.load_sitemap(f"{p.scheme}://{p.netloc}/sitemap.xml", report_missing=True)

    def load_sitemap(self, url, report_missing=False, _depth=0):
        if _depth > 2:
            return
        r = fetch(url)
        if r["status"] != 200:
            if report_missing:
                self.add("high", "XML sitemap", url, "No XML sitemap found at /sitemap.xml or in robots.txt")
            return
        xml = decode(r["body"], r["headers"])
        locs = re.findall(r"<loc>\s*(.*?)\s*</loc>", xml, re.I | re.S)
        if "<sitemapindex" in xml.lower():
            for loc in locs[:50]:
                self.load_sitemap(loc, _depth=_depth + 1)
        else:
            for loc in locs:
                self.sitemap_urls.add(norm(loc.replace("&amp;", "&")))

    # ---- crawl
    def crawl(self):
        queue = deque([(self.start, 0)])
        self.depth[self.start] = 0
        seen = {self.start}
        while queue and len(self.pages) < self.max_pages:
            url, d = queue.popleft()
            if self.robots and not self.robots.can_fetch(USER_AGENT, url):
                self.add("medium", "Blocked by robots.txt", url, "Internal URL is disallowed in robots.txt")
                continue
            r = fetch(url)
            self.link_status[url] = r["status"]
            ctype = r["headers"].get("content-type", "")
            data = {"status": r["status"], "final": r["final_url"], "chain": r["chain"],
                    "time": r["elapsed"], "size": len(r["body"]), "error": r["error"]}
            self.pages[url] = data
            if r["error"]:
                self.add("critical", "Unreachable", url, r["error"])
                continue
            if r["status"] >= 400:
                continue
            if "html" not in ctype:
                continue
            final = norm(r["final_url"])
            if final != url and self.same_site(final):
                if final in seen:
                    continue
                seen.add(final)
            html = decode(r["body"], r["headers"])
            pp = PageParser()
            try:
                pp.feed(html)
            except Exception:
                pass
            data["parser"] = pp
            data["xrobots"] = r["headers"].get("x-robots-tag", "")
            for href, rel in pp.links:
                if href.startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
                    continue
                absu = norm(urllib.parse.urljoin(r["final_url"], href))
                if not absu.startswith("http") or not self.same_site(absu):
                    continue
                self.inlinks[absu].add(url)
                if absu not in seen:
                    seen.add(absu)
                    self.depth[absu] = d + 1
                    queue.append((absu, d + 1))
        # status of discovered-but-not-crawled internal links (cap to keep it fast)
        unchecked = [u for u in self.inlinks if u not in self.link_status][:150]
        for u in unchecked:
            self.link_status[u] = fetch(u)["status"]

    # ---- page-level checks
    def check_pages(self):
        titles, descs = defaultdict(list), defaultdict(list)
        for url, d in self.pages.items():
            if d.get("error"):
                continue
            st = d["status"]
            if st >= 500:
                self.add("critical", "5xx server error", url, f"Status {st}")
            elif st >= 400:
                self.add("high", "4xx error page", url, f"Status {st}")
            if len(d["chain"]) > 1:
                hops = " -> ".join(f"{u} ({c})" for u, c in d["chain"])
                self.add("medium", "Redirect chain", url, f"{len(d['chain'])} hops: {hops}")
            if any(c in (302, 307) for _, c in d["chain"]):
                self.add("low", "Temporary redirect", url, "Uses 302/307; use 301 for permanent moves")
            if d["time"] > 3:
                self.add("medium", "Slow response", url, f"Server took {d['time']:.1f}s (aim < 1s TTFB)")
            if d["size"] > 2_000_000:
                self.add("medium", "Large HTML", url, f"HTML is {d['size']/1e6:.1f} MB")
            pp = d.get("parser")
            if not pp:
                continue
            robots_meta = (pp.meta.get("robots", "") + " " + d.get("xrobots", "")).lower()
            noindex = "noindex" in robots_meta
            if noindex:
                self.add("high", "Noindex", url, "Page is set to noindex (check it is intentional)")
                if url in self.sitemap_urls:
                    self.add("high", "Noindex in sitemap", url, "Noindex page is listed in the XML sitemap")
            t = (pp.title or "").strip()
            if not t:
                self.add("high", "Missing title", url, "No <title> tag")
            else:
                if len(t) > 60:
                    self.add("low", "Long title", url, f"{len(t)} chars (aim 30-60): {t[:80]}")
                elif len(t) < 30:
                    self.add("low", "Short title", url, f"{len(t)} chars (aim 30-60): {t}")
                if not noindex:
                    titles[t.lower()].append(url)
            desc = pp.meta.get("description", "").strip()
            if not desc:
                self.add("medium", "Missing meta description", url, "No meta description")
            else:
                if len(desc) > 160:
                    self.add("low", "Long meta description", url, f"{len(desc)} chars (aim 120-160)")
                elif len(desc) < 70:
                    self.add("low", "Short meta description", url, f"{len(desc)} chars (aim 120-160)")
                if not noindex:
                    descs[desc.lower()].append(url)
            if not pp.canonical:
                self.add("medium", "Missing canonical", url, "No rel=canonical tag")
            else:
                can = norm(urllib.parse.urljoin(d["final"], pp.canonical))
                if can != norm(d["final"]):
                    self.add("low", "Canonical points elsewhere", url, f"Canonical -> {can}")
                    cs = self.link_status.get(can)
                    if cs is None:
                        cs = fetch(can)["status"]
                    if cs and cs != 200:
                        self.add("high", "Broken canonical", url, f"Canonical {can} returns {cs}")
            if len(pp.h1) == 0:
                self.add("medium", "Missing H1", url, "No <h1> on the page")
            elif len(pp.h1) > 1:
                self.add("low", "Multiple H1", url, f"{len(pp.h1)} H1 tags")
            if not pp.lang:
                self.add("low", "Missing lang", url, "<html> has no lang attribute")
            if "viewport" not in pp.meta:
                self.add("high", "Not mobile-friendly", url, "No meta viewport tag")
            no_alt = [s for s, alt in pp.images if alt is None or not alt.strip()]
            if no_alt:
                self.add("low", "Images missing alt", url, f"{len(no_alt)} of {len(pp.images)} images have empty/missing alt")
            if d["final"].startswith("https://"):
                mixed = [r for r in pp.resources if r.startswith("http://")]
                if mixed:
                    self.add("high", "Mixed content", url, f"{len(mixed)} HTTP resources on HTTPS page, e.g. {mixed[0]}")
            if pp.jsonld == 0:
                self.add("low", "No structured data", url, "No JSON-LD schema found")
            if "og:title" not in pp.meta:
                self.add("low", "Missing Open Graph", url, "No og:title (affects social sharing)")
            if not noindex and pp.word_count < 300:
                self.add("medium", "Thin content", url, f"Only {pp.word_count} words")
            if self.depth.get(url, 0) > 3:
                self.add("low", "Deep page", url, f"Click depth {self.depth[url]} from home (aim <= 3)")
        for t, urls in titles.items():
            if len(urls) > 1:
                self.add("medium", "Duplicate title", urls[0], f"Same title on {len(urls)} pages: {', '.join(urls[:5])}")
        for t, urls in descs.items():
            if len(urls) > 1:
                self.add("low", "Duplicate meta description", urls[0], f"Same description on {len(urls)} pages")

    def check_links(self):
        for target, sources in self.inlinks.items():
            st = self.link_status.get(target)
            if st and st >= 400:
                self.add("high", "Broken internal link", target,
                         f"Returns {st}; linked from {len(sources)} page(s), e.g. {sorted(sources)[0]}")
        for u in sorted(self.sitemap_urls)[:100]:
            if u not in self.link_status:
                self.link_status[u] = fetch(u)["status"]
        for u in sorted(self.sitemap_urls):
            st = self.link_status.get(u)
            if st and st != 200:
                self.add("high", "Bad URL in sitemap", u, f"Sitemap URL returns {st} (list only 200, indexable URLs)")
        if self.sitemap_urls and len(self.pages) < self.max_pages:
            orphans = [u for u in sorted(self.sitemap_urls)
                       if u not in self.inlinks and u != self.start and self.link_status.get(u) == 200]
            for u in orphans[:50]:
                self.add("medium", "Possible orphan page", u, "In sitemap but no internal link found during crawl")

    def run(self):
        self.check_https_and_host()
        self.check_robots()
        self.crawl()
        self.check_pages()
        self.check_links()
        self.issues.sort(key=lambda i: (SEVERITY_ORDER[i["severity"]], i["check"], i["url"]))
        return self

    # ---- report
    def score(self):
        weights = {"critical": 15, "high": 6, "medium": 2, "low": 0.5}
        per_page = max(1, len(self.pages))
        penalty = sum(weights[i["severity"]] for i in self.issues) / per_page * 4
        return max(0, round(100 - penalty))

    def markdown(self):
        counts = defaultdict(int)
        by_check = defaultdict(list)
        for i in self.issues:
            counts[i["severity"]] += 1
            by_check[(i["severity"], i["check"])].append(i)
        ok = sum(1 for d in self.pages.values() if d["status"] == 200)
        avg_t = sum(d["time"] for d in self.pages.values()) / max(1, len(self.pages))
        lines = [
            f"# Technical SEO Audit: {self.host}",
            "",
            f"**Health score:** {self.score()}/100  ",
            f"**Pages crawled:** {len(self.pages)} (200 OK: {ok})  ",
            f"**Sitemap URLs:** {len(self.sitemap_urls)}  ",
            f"**Average response time:** {avg_t:.2f}s",
            "",
            "| Severity | Issues |", "|---|---|",
        ]
        for s in ("critical", "high", "medium", "low"):
            lines.append(f"| {s.title()} | {counts[s]} |")
        lines += ["", "## Issues by type", ""]
        for (sev, check), items in sorted(by_check.items(), key=lambda kv: (SEVERITY_ORDER[kv[0][0]], -len(kv[1]))):
            lines.append(f"### [{sev.upper()}] {check} ({len(items)})")
            for i in items[:15]:
                lines.append(f"- `{i['url']}` - {i['detail']}")
            if len(items) > 15:
                lines.append(f"- ...and {len(items) - 15} more")
            lines.append("")
        return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Technical SEO audit crawler")
    ap.add_argument("url", help="Start URL, e.g. https://example.com")
    ap.add_argument("--max-pages", type=int, default=50, help="Max HTML pages to crawl (default 50)")
    ap.add_argument("--out", help="Write the Markdown report to this file")
    ap.add_argument("--json", help="Write all issues as JSON to this file")
    args = ap.parse_args()

    audit = Audit(args.url, args.max_pages).run()
    report = audit.markdown()
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"Report written to {args.out}")
    else:
        print(report)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"host": audit.host, "score": audit.score(), "pages": len(audit.pages),
                       "issues": audit.issues}, f, indent=2)
        print(f"Issues written to {args.json}")


if __name__ == "__main__":
    sys.exit(main())
