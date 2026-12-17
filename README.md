# 🔍 SEO AI Agents

### Three AI SEO specialists for blogs and websites: Technical, On-Page and Off-Page

Built by **[Rahul Singh Rajput](https://github.com/Rahul09com)** · [Rahul09.com](https://rahul09.com)

![Agents](https://img.shields.io/badge/AI_Agents-3-6C2BD9?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.9+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![No API keys](https://img.shields.io/badge/API_keys-not_needed-2EA44F?style=for-the-badge)
![Claude Skill](https://img.shields.io/badge/Claude-Skills-D97757?style=for-the-badge&logo=anthropic&logoColor=white)

---

## 📌 What's inside

Each agent is a **Claude skill** (`SKILL.md`) with a complete workflow, plus a **working Python script** that runs on its own with the standard library only: no installs, no API keys.

| Agent | Command | What it does | Script |
|---|---|---|---|
| 🛠️ [Technical SEO Agent](technical-seo-agent/) | `TECH SEO START` | Crawls the site and finds everything that blocks crawling, indexing and ranking | `tech_audit.py` |
| 📝 [On-Page SEO Agent](on-page-seo-agent/) | `ON-PAGE START` | Scores a page for its keyword, finds SERP gaps and writes ready-to-paste fixes | `onpage_check.py` |
| 🔗 [Off-Page SEO Agent](off-page-seo-agent/) | `OFF-PAGE START` | Audits backlinks, finds competitor link gaps and plans white-hat outreach | `backlink_analyzer.py` |

```mermaid
flowchart LR
    U([👤 Site owner]) --> T[🛠️ Technical SEO<br/>crawl · index · speed · schema]
    U --> O[📝 On-Page SEO<br/>keyword · content · meta · links]
    U --> F[🔗 Off-Page SEO<br/>backlinks · outreach · citations]
    T -- thin / duplicate pages --> O
    O -- linkable assets --> F
    F -- broken target pages --> T
    T & O & F --> R[📊 Prioritised fix plan<br/>+ next 3 actions]
```

The three agents hand work to each other: content problems found in the technical crawl go to On-Page, link-worthy content ideas go to Off-Page, and broken pages that receive links go back to Technical.

---

## 🛠️ Technical SEO Agent

**Checks:** robots.txt · XML sitemap · HTTPS and www redirects · 4xx / 5xx · redirect chains · temporary redirects · response time · page size · title and meta description · canonicals (missing, pointing elsewhere, broken) · noindex and X-Robots-Tag · noindex pages in the sitemap · H1 · lang · viewport · image alt · mixed content · JSON-LD · Open Graph · duplicate titles · thin pages · broken internal links · bad sitemap URLs · orphan pages · click depth

```bash
python technical-seo-agent/scripts/tech_audit.py https://example.com --max-pages 50 --out tech-audit.md --json issues.json
```

<details>
<summary>Sample output</summary>

```text
# Technical SEO Audit: example.com
Health score: 51/100 · Pages crawled: 5 · Sitemap URLs: 4

[HIGH]   Bad URL in sitemap     /gone.html - Sitemap URL returns 404
[HIGH]   Broken internal link   /missing-page - Returns 404; linked from 1 page
[HIGH]   Noindex in sitemap     /blog/thin.html
[MEDIUM] Redirect chain         /blog/old.html - 2 hops (301 -> 302)
[MEDIUM] Possible orphan page   /blog/orphan.html
[LOW]    Temporary redirect     /blog/old.html - use 301 for permanent moves
```
</details>

The skill adds Search Console indexing data, PageSpeed / Core Web Vitals, rendering checks, site architecture, schema drafts and a **P0-P3 prioritised 30-day fix plan**.

---

## 📝 On-Page SEO Agent

**Scores 16 checks out of 100:** title · meta description · URL slug · H1 · keyword in the first 100 words · H2/H3 · content length · keyword density (flags stuffing) · secondary keywords · images and alt · internal links (flags "click here" anchors) · external links · canonical · structured data · Open Graph · readability

```bash
python on-page-seo-agent/scripts/onpage_check.py https://example.com/blog/post --keyword "seo audit" --secondary "technical seo,core web vitals"
```

<details>
<summary>Sample output</summary>

```text
# On-Page SEO Report
Focus keyword: seo audit · Score: 83/100 (grade B)

| Title tag              | 12/12 | PASS |
| Keyword usage          |  0/8  | FAIL | 15.4% density - keyword stuffing, aim 0.5-2% |
| Secondary keywords     |  2/6  | WARN | missing: core web vitals, crawl budget |
| Internal links         |  6/8  | WARN | 1 uses a generic anchor like 'click here' |

Fix first (biggest point gains)
- Keyword usage (+8 pts) ...
```
</details>

The skill adds keyword research and search intent, SERP gap analysis of the top 5 results, ready-to-paste titles, meta descriptions, outlines, FAQ and JSON-LD, an internal-link plan and a cannibalisation check.

---

## 🔗 Off-Page SEO Agent

**Analyses any backlink CSV** from Ahrefs, Semrush, Moz, Majestic or Google Search Console (columns are detected automatically): referring domains · dofollow share · anchor-text mix (branded / exact / partial / naked URL / generic) · authority buckets · most-linked pages · TLD spread · risk signals (spammy TLDs, spam words, sitewide links, over-optimised anchors)

```bash
python off-page-seo-agent/scripts/backlink_analyzer.py backlinks.csv --domain example.com --brand "Example" --keywords "money keyword"
```

<details>
<summary>Sample output</summary>

```text
# Backlink Profile: example.com
Backlinks analysed: 7 · Referring domains: 6 · Dofollow: 86%

| exact match | 3 | 43% |
| branded     | 1 | 14% |

Risk signals
- [HIGH]   Exact-match anchors are 43% of links (keep under ~5-10%)
- [HIGH]   1 domain with spam/gambling/adult words in the name
- [MEDIUM] 1 referring domain on a low-trust TLD
```
</details>

The skill adds a competitor link gap, prospect lists for guest posts, broken links, resource pages, unlinked mentions and digital PR, personalised [outreach templates](off-page-seo-agent/references/outreach-templates.md), local citations and Google Business Profile, linkable-asset ideas and a 90-day plan. **White-hat only**: every outreach email is approved by the owner before it is sent.

---

## 🚀 How to use

**As Claude skills**
1. Download a folder (for example `technical-seo-agent/`) with its `SKILL.md` and `scripts/`.
2. Add it as a skill in Claude.
3. Type the command (`TECH SEO START`, `ON-PAGE START` or `OFF-PAGE START`) and give your website URL.

**As standalone scripts**
```bash
git clone https://github.com/Rahul09com/seo-ai-agents.git
cd seo-ai-agents
python technical-seo-agent/scripts/tech_audit.py https://yourblog.com
```

Works best with these optional connections in Claude: Semrush, Google Search Console (via Windsor.ai), Firecrawl and Google Sheets / Docs.

---

## ✅ Principles

- **Real data only:** every number comes from the crawler, Search Console, PageSpeed or a connected tool, with its source named.
- **Owner approves changes:** robots.txt, noindex, disavow and outreach emails are never applied or sent without a yes.
- **White-hat:** no paid links, PBNs, spam or fake reviews.
- **Polite crawling:** 50 pages by default, public pages only.

---

## 📬 Contact

[![Website](https://img.shields.io/badge/Website-rahul09.com-6C2BD9?style=for-the-badge&logo=googlechrome&logoColor=white)](https://rahul09.com)
[![LinkedIn](https://img.shields.io/badge/LinkedIn-rahulsingh--digital-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/rahulsingh-digital)
[![Email](https://img.shields.io/badge/Email-techsamad1032@gmail.com-D14836?style=for-the-badge&logo=gmail&logoColor=white)](mailto:techsamad1032@gmail.com)
