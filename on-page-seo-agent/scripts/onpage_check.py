#!/usr/bin/env python3
"""
On-Page SEO Checker - scores one page against a target keyword.

Standard library only (Python 3.9+). No API keys needed.

Usage:
    python onpage_check.py https://example.com/blog/post --keyword "best running shoes"
    python onpage_check.py page.html --keyword "seo audit" --secondary "technical seo,site audit"
    python onpage_check.py https://example.com/post -k "keyword" --json result.json

Scores (out of 100): title, meta description, URL slug, H1, keyword in intro,
headings, content length, keyword usage/density, secondary keywords, images + alt,
internal links, external links, canonical, schema, Open Graph, readability.
"""

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from html.parser import HTMLParser

USER_AGENT = "Mozilla/5.0 (compatible; Rahul09-OnPageSEO/1.0; +https://rahul09.com)"


class Page(HTMLParser):
    BLOCK = {"p", "li", "td", "th", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "div", "section", "article"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.meta = {}
        self.canonical = None
        self.headings = []        # (level, text)
        self._hstack = None
        self.links = []           # (href, text, rel)
        self._a = None
        self.images = []          # (src, alt)
        self.jsonld = []
        self._jsonld_buf = None
        self.body_text = []
        self._skip = 0
        self._in_title = False
        self._in_body = False
        self._main_depth = 0
        self.main_text = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            k = (a.get("name") or a.get("property") or "").lower()
            if k:
                self.meta[k] = a.get("content", "")
        elif tag == "link" and "canonical" in a.get("rel", "").lower():
            self.canonical = a.get("href")
        elif tag == "body":
            self._in_body = True
        elif tag in ("article", "main"):
            self._main_depth += 1
        elif re.fullmatch(r"h[1-6]", tag):
            self._hstack = [int(tag[1]), ""]
        elif tag == "a":
            self._a = [a.get("href", ""), "", a.get("rel", "").lower()]
        elif tag == "img":
            self.images.append((a.get("src") or a.get("data-src", ""), a.get("alt") if "alt" in a else None))
        elif tag == "script":
            self._skip += 1
            if "ld+json" in a.get("type", "").lower():
                self._jsonld_buf = ""
        elif tag in ("style", "noscript", "svg"):
            self._skip += 1
        elif tag in ("nav", "header", "footer", "aside", "form"):
            self._skip += 0  # keep counting text, but we track main separately
        if tag in self.BLOCK:
            self.body_text.append("\n")
            if self._main_depth:
                self.main_text.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif re.fullmatch(r"h[1-6]", tag) and self._hstack:
            self.headings.append((self._hstack[0], " ".join(self._hstack[1].split())))
            self._hstack = None
        elif tag == "a" and self._a:
            self.links.append((self._a[0], " ".join(self._a[1].split()), self._a[2]))
            self._a = None
        elif tag in ("article", "main") and self._main_depth:
            self._main_depth -= 1
        elif tag == "script":
            if self._jsonld_buf is not None:
                self.jsonld.append(self._jsonld_buf)
                self._jsonld_buf = None
            self._skip = max(0, self._skip - 1)
        elif tag in ("style", "noscript", "svg"):
            self._skip = max(0, self._skip - 1)

    def handle_data(self, data):
        if self._jsonld_buf is not None:
            self._jsonld_buf += data
            return
        if self._in_title:
            self.title += data
        if self._skip:
            return
        if self._hstack:
            self._hstack[1] += data
        if self._a:
            self._a[1] += data
        if self._in_body or not self.title:
            self.body_text.append(data)
        if self._main_depth:
            self.main_text.append(data)


def load(source):
    if os.path.exists(source):
        with open(source, encoding="utf-8", errors="replace") as f:
            return f.read(), "https://example.com/" + os.path.basename(source)
    url = source if "://" in source else "https://" + source
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=25) as r:
        raw = r.read(5_000_000)
        m = re.search(r"charset=([\w-]+)", r.headers.get("content-type", ""), re.I)
        return raw.decode(m.group(1) if m else "utf-8", errors="replace"), r.geturl()


def words(text):
    return re.findall(r"[\w'-]+", text.lower())


def contains(text, kw):
    """Keyword match: exact phrase, or all keyword words present (close variant)."""
    t = " ".join(words(text))
    k = " ".join(words(kw))
    if not k:
        return False
    if re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", t):
        return True
    return False


def partial(text, kw):
    tw = set(words(text))
    kw_words = [w for w in words(kw) if len(w) > 2]
    return bool(kw_words) and all(any(t.startswith(w[:max(4, len(w) - 2)]) for t in tw) for w in kw_words)


def count_phrase(text, kw):
    t = " ".join(words(text))
    k = " ".join(words(kw))
    return len(re.findall(r"(?<!\w)" + re.escape(k) + r"(?!\w)", t)) if k else 0


def sentences(text):
    return [s for s in re.split(r"[.!?\u0964]+\s", text) if len(words(s)) > 2]


def check(html, url, kw, secondary):
    p = Page()
    p.feed(html)
    host = urllib.parse.urlsplit(url).netloc.lower().removeprefix("www.")
    content = "".join(p.main_text) if len(words("".join(p.main_text))) > 150 else "".join(p.body_text)
    content = re.sub(r"[ \t]+", " ", content)
    wl = words(content)
    wc = len(wl)
    title = " ".join(p.title.split())
    desc = p.meta.get("description", "").strip()
    h1s = [t for lvl, t in p.headings if lvl == 1]
    h2h3 = [t for lvl, t in p.headings if lvl in (2, 3)]
    intro = " ".join(wl[:100])
    slug = urllib.parse.unquote(urllib.parse.urlsplit(url).path).lower().replace("-", " ").replace("_", " ").replace("/", " ")
    kw_count = count_phrase(content, kw)
    kw_len = max(1, len(words(kw)))
    density = kw_count * kw_len / max(1, wc) * 100

    internal, external, nofollow_ext = [], [], 0
    for href, text, rel in p.links:
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        absu = urllib.parse.urljoin(url, href)
        h = urllib.parse.urlsplit(absu).netloc.lower().removeprefix("www.")
        if h == host:
            internal.append((absu, text))
        else:
            external.append((absu, text))
            if "nofollow" in rel or "sponsored" in rel:
                nofollow_ext += 1
    generic_anchor = [t for _, t in internal if t.lower() in ("click here", "read more", "here", "more", "link")]
    imgs = p.images
    no_alt = [s for s, a in imgs if not a or not a.strip()]
    kw_alt = any(a and (contains(a, kw) or partial(a, kw)) for _, a in imgs)
    sents = sentences(content)
    avg_sent = sum(len(words(s)) for s in sents) / max(1, len(sents))
    long_sents = sum(1 for s in sents if len(words(s)) > 25)
    paragraphs = [x for x in content.split("\n") if len(words(x)) > 0]
    long_paras = sum(1 for x in paragraphs if len(words(x)) > 150)
    schema_types = re.findall(r'"@type"\s*:\s*"([^"]+)"', " ".join(p.jsonld))

    results = []  # (section, points, max, status, message)

    def add(section, pts, mx, ok, msg):
        results.append({"check": section, "points": pts, "max": mx,
                        "status": "PASS" if ok == "pass" else ("WARN" if ok == "warn" else "FAIL"), "detail": msg})

    # Title (12)
    if not title:
        add("Title tag", 0, 12, "fail", "Missing <title>")
    else:
        pts, notes = 0, []
        if contains(title, kw):
            pts += 6
            if contains(" ".join(words(title)[:max(6, kw_len + 3)]), kw):
                pts += 2
            else:
                notes.append("move keyword closer to the start")
        elif partial(title, kw):
            pts += 3; notes.append("only a partial keyword match")
        else:
            notes.append("keyword missing")
        if 30 <= len(title) <= 60:
            pts += 4
        else:
            notes.append(f"{len(title)} chars (aim 30-60)")
        add("Title tag", pts, 12, "pass" if pts >= 10 else "warn" if pts >= 5 else "fail",
            f'"{title}"' + (f" - {'; '.join(notes)}" if notes else ""))

    # Meta description (8)
    if not desc:
        add("Meta description", 0, 8, "fail", "Missing - Google will pick random text")
    else:
        pts, notes = 0, []
        if contains(desc, kw) or partial(desc, kw):
            pts += 4
        else:
            notes.append("keyword missing")
        if 120 <= len(desc) <= 160:
            pts += 4
        else:
            pts += 2; notes.append(f"{len(desc)} chars (aim 120-160)")
        add("Meta description", pts, 8, "pass" if pts >= 7 else "warn", "; ".join(notes) or "Good length with keyword")

    # URL (6)
    pts, notes = 0, []
    if contains(slug, kw) or partial(slug, kw):
        pts += 4
    else:
        notes.append("keyword not in URL slug")
    path = urllib.parse.urlsplit(url).path
    if len(path) <= 75 and path == path.lower() and "_" not in path:
        pts += 2
    else:
        notes.append("keep slugs short, lowercase, hyphen-separated")
    add("URL slug", pts, 6, "pass" if pts == 6 else "warn" if pts else "fail", "; ".join(notes) or path)

    # H1 (10)
    if not h1s:
        add("H1 heading", 0, 10, "fail", "No H1")
    else:
        pts, notes = 0, []
        if len(h1s) == 1:
            pts += 3
        else:
            notes.append(f"{len(h1s)} H1s (use one)")
        if any(contains(h, kw) for h in h1s):
            pts += 7
        elif any(partial(h, kw) for h in h1s):
            pts += 4; notes.append("partial keyword in H1")
        else:
            notes.append("keyword missing from H1")
        add("H1 heading", pts, 10, "pass" if pts >= 9 else "warn" if pts >= 4 else "fail",
            f'"{h1s[0]}"' + (f" - {'; '.join(notes)}" if notes else ""))

    # Intro (8)
    if contains(intro, kw):
        add("Keyword in first 100 words", 8, 8, "pass", "Found in the introduction")
    elif partial(intro, kw):
        add("Keyword in first 100 words", 4, 8, "warn", "Only a partial match in the introduction")
    else:
        add("Keyword in first 100 words", 0, 8, "fail", "Add the exact keyword in the first paragraph")

    # Subheadings (8)
    pts, notes = 0, []
    if len(h2h3) >= 3:
        pts += 4
    else:
        notes.append(f"only {len(h2h3)} H2/H3 subheadings (aim 3+ for scannability)")
    kw_heads = sum(1 for h in h2h3 if contains(h, kw) or partial(h, kw))
    if kw_heads:
        pts += 4
    else:
        notes.append("use the keyword or a variant in at least one H2")
    add("Subheadings (H2/H3)", pts, 8, "pass" if pts == 8 else "warn" if pts else "fail",
        "; ".join(notes) or f"{len(h2h3)} subheadings, {kw_heads} with keyword")

    # Length (10)
    if wc >= 1200:
        add("Content length", 10, 10, "pass", f"{wc} words")
    elif wc >= 700:
        add("Content length", 7, 10, "warn", f"{wc} words - check top-ranking pages' length")
    elif wc >= 300:
        add("Content length", 4, 10, "warn", f"{wc} words - likely too thin for a competitive keyword")
    else:
        add("Content length", 0, 10, "fail", f"{wc} words - thin content")

    # Keyword usage (8)
    if kw_count == 0:
        add("Keyword usage", 0, 8, "fail", "Exact keyword never appears in the body")
    elif density > 5:
        add("Keyword usage", 0, 8, "fail", f"{kw_count} uses, {density:.1f}% density - keyword stuffing, aim 0.5-2%")
    elif density > 3:
        add("Keyword usage", 3, 8, "warn", f"{kw_count} uses, {density:.1f}% density - risk of stuffing, aim 0.5-2%")
    elif density < 0.3 and wc > 600:
        add("Keyword usage", 5, 8, "warn", f"{kw_count} uses, {density:.2f}% density - a bit low")
    else:
        add("Keyword usage", 8, 8, "pass", f"{kw_count} uses, {density:.2f}% density")

    # Secondary keywords (6)
    if secondary:
        found = [s for s in secondary if contains(content, s) or partial(content, s)]
        missing = [s for s in secondary if s not in found]
        pts = round(6 * len(found) / len(secondary))
        add("Secondary keywords", pts, 6, "pass" if not missing else "warn",
            f"{len(found)}/{len(secondary)} present" + (f"; missing: {', '.join(missing)}" if missing else ""))

    # Images (6)
    if not imgs:
        add("Images", 2, 6, "warn", "No images - add at least one relevant image with alt text")
    else:
        pts = 3 if not no_alt else 1
        pts += 3 if kw_alt else 0
        add("Images", pts, 6, "pass" if pts == 6 else "warn",
            f"{len(imgs)} images, {len(no_alt)} without alt" + ("" if kw_alt else "; no alt text uses the keyword"))

    # Internal links (8)
    n = len(internal)
    pts = 8 if n >= 3 else 5 if n >= 1 else 0
    msg = f"{n} internal links"
    if generic_anchor:
        pts = max(0, pts - 2); msg += f"; {len(generic_anchor)} use generic anchors like 'click here'"
    add("Internal links", pts, 8, "pass" if pts >= 7 else "warn" if pts else "fail", msg)

    # External links (4)
    m = len(external)
    add("External links", 4 if m >= 1 else 1, 4, "pass" if m else "warn",
        f"{m} outbound links ({nofollow_ext} nofollow/sponsored)" if m else "No outbound links to authoritative sources")

    # Canonical (2)
    add("Canonical", 2 if p.canonical else 0, 2, "pass" if p.canonical else "fail", p.canonical or "Missing rel=canonical")

    # Schema (4)
    if schema_types:
        add("Structured data", 4, 4, "pass", "Types: " + ", ".join(sorted(set(schema_types))))
    else:
        add("Structured data", 0, 4, "fail", "No JSON-LD (add Article/BlogPosting + BreadcrumbList)")

    # OG (2)
    og = all(k in p.meta for k in ("og:title", "og:description", "og:image"))
    add("Open Graph", 2 if og else 0, 2, "pass" if og else "warn", "Complete" if og else "Add og:title, og:description, og:image")

    # Readability (4)
    pts, notes = 4, []
    if avg_sent > 22:
        pts -= 2; notes.append(f"average sentence {avg_sent:.0f} words (aim < 20)")
    if long_paras:
        pts -= 2; notes.append(f"{long_paras} paragraphs over 150 words")
    add("Readability", max(0, pts), 4, "pass" if pts == 4 else "warn",
        "; ".join(notes) or f"Average sentence {avg_sent:.0f} words, {long_sents} long sentences")

    total = sum(r["points"] for r in results)
    mx = sum(r["max"] for r in results)
    score = round(total / mx * 100)
    return {
        "url": url, "keyword": kw, "score": score, "word_count": wc, "keyword_count": kw_count,
        "density_pct": round(density, 2), "title": title, "meta_description": desc,
        "h1": h1s, "subheadings": h2h3[:30], "internal_links": len(internal),
        "external_links": len(external), "checks": results,
    }


def markdown(r):
    grade = "A" if r["score"] >= 85 else "B" if r["score"] >= 70 else "C" if r["score"] >= 50 else "D"
    out = [f"# On-Page SEO Report", "", f"**URL:** {r['url']}  ", f"**Focus keyword:** {r['keyword']}  ",
           f"**Score:** {r['score']}/100 (grade {grade})  ",
           f"**Words:** {r['word_count']} · **Keyword uses:** {r['keyword_count']} ({r['density_pct']}%)", "",
           "| Check | Score | Status | Detail |", "|---|---|---|---|"]
    for c in r["checks"]:
        out.append(f"| {c['check']} | {c['points']}/{c['max']} | {c['status']} | {c['detail'].replace('|', '/')} |")
    fixes = sorted([c for c in r["checks"] if c["status"] != "PASS"], key=lambda c: c["points"] - c["max"])
    if fixes:
        out += ["", "## Fix first (biggest point gains)"]
        for c in fixes[:6]:
            out.append(f"- **{c['check']}** (+{c['max'] - c['points']} pts): {c['detail']}")
    if r["subheadings"]:
        out += ["", "## Current outline"] + [f"- {h}" for h in r["subheadings"][:20]]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="On-page SEO checker")
    ap.add_argument("source", help="Page URL or a local .html file")
    ap.add_argument("-k", "--keyword", required=True, help="Focus keyword")
    ap.add_argument("-s", "--secondary", default="", help="Comma-separated secondary keywords")
    ap.add_argument("--json", help="Write the result as JSON")
    ap.add_argument("--out", help="Write the Markdown report to a file")
    a = ap.parse_args()
    html, url = load(a.source)
    sec = [s.strip() for s in a.secondary.split(",") if s.strip()]
    res = check(html, url, a.keyword, sec)
    rep = markdown(res)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(rep)
        print(f"Report written to {a.out}")
    else:
        print(rep)
    if a.json:
        json.dump(res, open(a.json, "w", encoding="utf-8"), indent=2, ensure_ascii=False)


if __name__ == "__main__":
    sys.exit(main())
