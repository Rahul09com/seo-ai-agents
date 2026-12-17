#!/usr/bin/env python3
"""
Backlink Profile Analyzer - reads a backlink export (CSV) and reports profile health.

Standard library only (Python 3.8+). Works with exports from:
    Ahrefs (Backlinks), Semrush (Backlink Analytics > Backlinks), Moz Link Explorer,
    Google Search Console (Links > Top linking sites / External links), Majestic,
    or any CSV with a column holding the linking page URL.

Usage:
    python backlink_analyzer.py backlinks.csv --domain example.com --brand "Example,Example Co"
    python backlink_analyzer.py backlinks.csv -d example.com -b "Rahul09" --out offpage.md --json offpage.json

Reports: referring domains, top linking domains, dofollow/nofollow split, anchor-text
distribution (branded / exact / partial / naked URL / generic / other), most-linked pages,
TLD spread, authority distribution (if the export has DR / AS / DA), and risk signals
(spammy TLDs, sitewide links, over-optimised anchors, suspicious words).
"""

import argparse
import csv
import io
import json
import re
import sys
import urllib.parse
from collections import Counter, defaultdict

SOURCE_COLS = ["referring page url", "source url", "source_url", "url from", "referring page",
               "linking page", "source", "from url", "url", "linking site", "domain"]
TARGET_COLS = ["target url", "target_url", "url to", "target", "link url", "destination"]
ANCHOR_COLS = ["anchor", "anchor text", "anchor_text", "link anchor"]
NOFOLLOW_COLS = ["nofollow", "is nofollow", "link type", "type", "rel", "follow", "dofollow"]
COUNT_COLS = ["linking pages", "backlinks", "links", "external links", "number of links"]
AUTH_COLS = ["domain rating", "dr", "page ascore", "authority score", "ascore", "domain authority",
             "da", "trust flow", "tf", "url rating", "ur", "page authority"]
SPAM_TLDS = {"xyz", "top", "click", "loan", "work", "gq", "ml", "cf", "tk", "ga", "buzz", "rest", "icu",
             "monster", "cyou", "sbs", "cfd", "bond", "pw", "info"}
SPAM_WORDS = re.compile(r"casino|porn|xxx|viagra|cialis|replica|payday|essay|seo-?links|backlinks?-?(?:free|cheap)|"
                        r"bet(?:ting)?|loan|crypto-?pump|escort", re.I)
GENERIC = {"click here", "here", "read more", "website", "this site", "this website", "link", "more",
           "visit", "visit site", "learn more", "source", "this", "homepage", "home", "view", "check it out"}


def pick(cols, candidates):
    low = {c.lower().strip().strip('"\ufeff'): c for c in cols}
    for cand in candidates:
        if cand in low:
            return low[cand]
    for cand in candidates:
        for k, orig in low.items():
            if cand in k:
                return orig
    return None


def read_csv(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:5000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return list(csv.DictReader(io.StringIO(text), dialect=dialect))


def domain_of(url):
    if not url:
        return ""
    u = url.strip()
    if "://" not in u:
        u = "http://" + u
    h = urllib.parse.urlsplit(u).netloc.lower().split("@")[-1].split(":")[0]
    return h[4:] if h.startswith("www.") else h


def root_domain(host):
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net", "gov", "ac", "edu") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def to_bool_nofollow(val):
    v = str(val).strip().lower()
    if v in ("true", "1", "yes", "nofollow", "ugc", "sponsored"):
        return True
    if "nofollow" in v or "sponsored" in v or "ugc" in v:
        return True
    return False


def classify_anchor(anchor, domain, brands, keywords):
    a = " ".join(anchor.lower().split())
    if not a or a in ("[no anchor]", "(no anchor)", "-", "img", "[image]"):
        return "image/empty"
    bare = domain.split(".")[0]
    if domain in a.replace("www.", "") or a.startswith("http") or re.fullmatch(r"[\w.-]+\.[a-z]{2,}(/\S*)?", a):
        return "naked URL"
    if any(b and b in a for b in brands) or (bare and len(bare) > 3 and bare in a.replace(" ", "")):
        return "branded"
    if any(k == a for k in keywords):
        return "exact match"
    if any(k and all(w in a for w in k.split()) for k in keywords):
        return "partial match"
    if a in GENERIC:
        return "generic"
    return "other / topical"


def analyze(rows, domain, brands, keywords):
    cols = rows[0].keys() if rows else []
    c_src = pick(cols, SOURCE_COLS)
    c_tgt = pick(cols, TARGET_COLS)
    c_anc = pick(cols, ANCHOR_COLS)
    c_nf = pick(cols, NOFOLLOW_COLS)
    c_auth = pick(cols, AUTH_COLS)
    c_cnt = pick(cols, COUNT_COLS)
    if c_cnt in (c_src, c_tgt, c_anc):
        c_cnt = None
    if c_tgt and not any("/" in (r.get(c_tgt) or "") or "." in (r.get(c_tgt) or "") for r in rows[:50]):
        c_tgt = None  # column holds counts, not URLs (e.g. GSC "Target pages")
    if not c_src:
        raise SystemExit(f"Could not find a source/referring URL column. Columns: {list(cols)}")

    links = []
    for r in rows:
        src = (r.get(c_src) or "").strip()
        if not src:
            continue
        host = domain_of(src)
        if not host or (domain and root_domain(host) == root_domain(domain)):
            continue  # skip internal links
        nf = None
        if c_nf:
            val = r.get(c_nf, "")
            if c_nf.lower() in ("follow", "dofollow"):
                nf = not (str(val).strip().lower() in ("true", "1", "yes", "dofollow", "follow"))
            else:
                nf = to_bool_nofollow(val)
        auth = None
        if c_auth:
            m = re.search(r"[\d.]+", str(r.get(c_auth, "")))
            auth = float(m.group()) if m else None
        weight = 1
        if c_cnt:
            m = re.search(r"\d+", str(r.get(c_cnt, "")).replace(",", ""))
            weight = max(1, int(m.group())) if m else 1
        links.append({"src": src, "host": host, "root": root_domain(host), "weight": weight,
                      "target": (r.get(c_tgt) or "").strip() if c_tgt else "",
                      "anchor": (r.get(c_anc) or "").strip() if c_anc else "",
                      "nofollow": nf, "auth": auth})

    by_root = defaultdict(list)
    for l in links:
        by_root[l["root"]].append(l)
    n_links, n_domains = sum(l["weight"] for l in links), len(by_root)

    anchors = Counter()
    anchor_text = Counter()
    for l in links:
        if c_anc:
            anchors[classify_anchor(l["anchor"], domain, brands, keywords)] += 1
            anchor_text[l["anchor"].lower().strip() or "[empty]"] += 1

    nf_known = [l for l in links if l["nofollow"] is not None]
    dofollow = sum(1 for l in nf_known if not l["nofollow"])
    tlds = Counter(l["root"].rsplit(".", 1)[-1] for l in links)
    targets = Counter(l["target"] for l in links if l["target"])

    dom_auth = {}
    for root, ls in by_root.items():
        vals = [l["auth"] for l in ls if l["auth"] is not None]
        if vals:
            dom_auth[root] = max(vals)
    buckets = Counter()
    for v in dom_auth.values():
        buckets["0-10" if v < 10 else "10-29" if v < 30 else "30-49" if v < 50 else "50-69" if v < 70 else "70+"] += 1

    risks = []
    spam_tld = [d for d in by_root if d.rsplit(".", 1)[-1] in SPAM_TLDS]
    if spam_tld:
        risks.append(("medium", f"{len(spam_tld)} referring domains on low-trust TLDs", spam_tld[:10]))
    spam_word = [d for d in by_root if SPAM_WORDS.search(d)]
    if spam_word:
        risks.append(("high", f"{len(spam_word)} domains with spam/gambling/adult words in the name", spam_word[:10]))
    sitewide = [(d, sum(l["weight"] for l in ls)) for d, ls in by_root.items() if sum(l["weight"] for l in ls) >= 50]
    if sitewide:
        risks.append(("low", f"{len(sitewide)} domains link 50+ times (sitewide/footer links)",
                      [f"{d} ({n})" for d, n in sorted(sitewide, key=lambda x: -x[1])[:10]]))
    if c_anc and n_links:
        exact_share = anchors["exact match"] / n_links * 100
        money_share = (anchors["exact match"] + anchors["partial match"]) / n_links * 100
        if exact_share > 10:
            risks.append(("high", f"Exact-match anchors are {exact_share:.0f}% of links (keep under ~5-10%)", []))
        elif money_share > 30:
            risks.append(("medium", f"Keyword anchors are {money_share:.0f}% of links (natural profiles are mostly branded/URL)", []))
    if dom_auth:
        low = sum(1 for v in dom_auth.values() if v < 10)
        if low / len(dom_auth) > 0.6:
            risks.append(("medium", f"{low / len(dom_auth) * 100:.0f}% of rated domains have authority < 10", []))
    if nf_known and dofollow / len(nf_known) < 0.2:
        risks.append(("low", "Under 20% of links are dofollow - few links pass ranking value", []))

    top_domains = sorted(by_root.items(), key=lambda kv: (-(dom_auth.get(kv[0]) or 0), -sum(l["weight"] for l in kv[1])))[:20]
    return {
        "domain": domain, "links": n_links, "referring_domains": n_domains,
        "columns_used": {"source": c_src, "target": c_tgt, "anchor": c_anc, "nofollow": c_nf, "authority": c_auth, "count": c_cnt},
        "dofollow": dofollow if nf_known else None, "nofollow_known": len(nf_known),
        "anchor_types": dict(anchors.most_common()), "top_anchors": anchor_text.most_common(15),
        "top_domains": [{"domain": d, "links": sum(l["weight"] for l in ls), "authority": dom_auth.get(d)} for d, ls in top_domains],
        "top_targets": targets.most_common(10), "tlds": tlds.most_common(10),
        "authority_buckets": dict(buckets), "risks": risks,
    }


def markdown(r):
    L = [f"# Backlink Profile: {r['domain'] or 'site'}", "",
         f"**Backlinks analysed:** {r['links']}  ", f"**Referring domains:** {r['referring_domains']}  "]
    if r["dofollow"] is not None and r["nofollow_known"]:
        L.append(f"**Dofollow:** {r['dofollow']} ({r['dofollow'] / r['nofollow_known'] * 100:.0f}%)  ")
    L.append(f"_Columns used: {', '.join(f'{k}={v}' for k, v in r['columns_used'].items() if v)}_")
    if r["anchor_types"]:
        tot = sum(r["anchor_types"].values())
        L += ["", "## Anchor text distribution", "| Type | Links | Share |", "|---|---|---|"]
        for k, v in r["anchor_types"].items():
            L.append(f"| {k} | {v} | {v / tot * 100:.0f}% |")
        L += ["", "**Top anchors:** " + "; ".join(f"\"{a}\" ({n})" for a, n in r["top_anchors"][:10])]
    if r["authority_buckets"]:
        L += ["", "## Referring-domain authority", "| Authority | Domains |", "|---|---|"]
        for b in ("70+", "50-69", "30-49", "10-29", "0-10"):
            if b in r["authority_buckets"]:
                L.append(f"| {b} | {r['authority_buckets'][b]} |")
    L += ["", "## Top referring domains", "| Domain | Links | Authority |", "|---|---|---|"]
    for d in r["top_domains"]:
        L.append(f"| {d['domain']} | {d['links']} | {d['authority'] if d['authority'] is not None else '-'} |")
    if r["top_targets"]:
        L += ["", "## Most-linked pages"] + [f"- {t} ({n})" for t, n in r["top_targets"]]
    L += ["", "## TLD spread", ", ".join(f".{t} ({n})" for t, n in r["tlds"])]
    L += ["", "## Risk signals"]
    if not r["risks"]:
        L.append("- No major risk signals found.")
    for sev, msg, ex in r["risks"]:
        L.append(f"- **[{sev.upper()}]** {msg}" + (f": {', '.join(ex)}" if ex else ""))
    L += ["", "> Risk signals are prompts for manual review, not proof of a penalty. Disavow only clearly "
              "manipulative links you did not build naturally, and only after a manual check."]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Backlink profile analyzer (CSV export)")
    ap.add_argument("csv", help="Backlink export CSV (Ahrefs, Semrush, GSC, Moz, Majestic...)")
    ap.add_argument("-d", "--domain", default="", help="Your domain, e.g. example.com")
    ap.add_argument("-b", "--brand", default="", help="Comma-separated brand names")
    ap.add_argument("-k", "--keywords", default="", help="Comma-separated money keywords")
    ap.add_argument("--out", help="Write Markdown report to file")
    ap.add_argument("--json", help="Write JSON result to file")
    a = ap.parse_args()
    rows = read_csv(a.csv)
    if not rows:
        raise SystemExit("CSV has no rows")
    brands = [b.strip().lower() for b in a.brand.split(",") if b.strip()]
    kws = [k.strip().lower() for k in a.keywords.split(",") if k.strip()]
    res = analyze(rows, a.domain.lower().replace("www.", ""), brands, kws)
    rep = markdown(res)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(rep)
        print(f"Report written to {a.out}")
    else:
        print(rep)
    if a.json:
        json.dump(res, open(a.json, "w", encoding="utf-8"), indent=2)


if __name__ == "__main__":
    sys.exit(main())
