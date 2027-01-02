#!/usr/bin/env python3
"""Generate a daily TIMPS PostCards issue (AI / science / technology edition).

Fetches strictly AI, frontier-tech and science news from Techmeme, Google News
RSS, Hacker News Algolia, and Indian tech/science feeds (The Hindu, Mint, NDTV,
India Today, Business Standard via Google News). Dedupes against
NEWS-COVERAGE.md, builds a daily issue HTML in the exact TIMPS PostCards
format, downloads a real lead image, and wires index/archive/articles pages.

Designed to run in GitHub Actions (daily cron) or locally.
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import email.utils
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DAILY = ROOT / "daily"
THUMBS = ROOT / "assets" / "thumbs"
MAPPING = THUMBS / "_mapping.txt"
COVERAGE = ROOT / "NEWS-COVERAGE.md"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"

GOOGLE_NEWS_QUERIES = [
    "artificial intelligence OR AI models when:1d",
    "OpenAI OR Anthropic OR DeepMind OR Claude OR GPT when:1d",
    "AI chips OR Nvidia OR GPUs OR data centers when:1d",
    "AI safety OR AI regulation OR AI policy when:1d",
    "AI research OR machine learning breakthrough when:1d",
    "cybersecurity OR AI breach OR zero-day when:1d",
    "robotics OR quantum computing OR autonomous when:1d",
    "AI startup funding OR AI infrastructure when:1d",
    "site:thehindu.com AI OR technology OR science when:1d",
    "site:livemint.com AI OR technology when:1d",
    "site:business-standard.com AI OR technology when:1d",
    "site:ndtv.com AI OR technology when:1d",
    "site:indiatoday.in AI OR technology OR science when:1d",
]

TOPIC_ICONS = {
    "security": "hack", "breach": "hack", "vulnerability": "hack", "malware": "hack",
    "hack": "hack", "ransom": "hack", "zero-day": "hack", "phish": "hack",
    "chip": "chip", "gpu": "chip", "nvidia": "chip", "semiconductor": "chip",
    "datacenter": "chip", "data center": "chip",
    "law": "safety", "regulation": "safety", "policy": "safety", "ban": "safety",
    "safety": "safety", "copyright": "safety", "lawsuit": "safety", "antitrust": "safety",
    "open source": "oss", "open-source": "oss", "model release": "oss",
    "funding": "biz", "raises": "biz", "acquires": "biz", "ipo": "biz", "valuation": "biz",
    "startup": "biz", "revenue": "biz",
    "research": "research", "paper": "research", "study": "research",
}
DEFAULT_ICON = "signal"


def fetch(url: str, timeout: int = 45, binary: bool = False) -> bytes | str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    return data if binary else data.decode("utf-8", "ignore")


def clean(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()


OUTLET_NAMES = (
    r"The Times of India|Times of India|Yahoo News(?: Canada)?|The Hindu|Mint|Livemint|"
    r"Business Standard|NDTV|India Today|TechGig|Inc42|Forbes|Bloomberg|Reuters|"
    r"AFP|AP|CNBC|TechCrunch|The Verge|Wired|Financial Times|The Guardian|"
    r"Tom's Hardware|Ars Technica|WSJ|Wall Street Journal|Artificial Analysis|"
    r"The Next Web|TNW|STAT|Science|Nature|MIT Technology Review|The Information|"
    r"The Morning|Techmeme|Hacker News|GeekWire|International Business Times(?: Australia)?|"
    r"BW Disrupt|The Hans India|Claude Support|Vietnam\.vn|New York Post"
)


def outlet_pattern(names: str) -> re.Pattern:
    return re.compile(
        r"\s*(?:\(\s*(?:[A-Za-z .'/&-]{1,45}/)?(?:" + names + r")\s*\)"
        r"|[-–|—]\s*(?:[A-Za-z .'/&-]{1,45}/)?(?:" + names + r"))\s*$",
        re.I,
    )


OUTLET_TAIL = outlet_pattern(OUTLET_NAMES)
OUTLET_SUFFIX_RE = outlet_pattern(OUTLET_NAMES)
BARE_OUTLET_RE = re.compile(r"\s+(?:" + OUTLET_NAMES + r")\s*$", re.I)
OUTLET_MENTION_RE = re.compile(r"\b(?:" + OUTLET_NAMES + r"|FT)\b", re.I)
BYLINE_PREFIX_RE = re.compile(
    r"^(?:[A-Z][A-Z0-9 .'-]{1,25}/:\s*|"
    r"(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}\s*/\s*)?[A-Z][A-Za-z .'/-]{1,45}\s*:\s*)"
)
BOILERPLATE_RE = re.compile(
    r"(?i)\b(subscribe|sign up|newsletter|cookie|privacy policy|terms of use|"
    r"advertisement|sponsored|share this|follow us|read more|continue reading|"
    r"all rights reserved|get the latest|download the app|enable javascript|"
    r"skip to content|sign in|log in|comment now|post a comment|"
    r"photo credit|subscription benefits|unlock these|this is a techmeme archive page|"
    r"comprehensive, up-to-date news coverage|aggregated from sources all over the world|"
    r"latest news from|view the full context on techmeme)\b"
)
ROUNDUP_RE = re.compile(
    r"(?i)\b(a look at|roundup|round-up|laws taking effect|state tech laws|"
    r"what to watch|best .* of|top \d+|things to know)\b"
)
PROPER_PHRASE_RE = re.compile(r"\b(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b")
TECHMEME_OUTBOUND_RE = re.compile(r'<A\s+CLASS="ourh"\s+HREF="(https?://[^"]+)"', re.I)

PUBLISHER_NAMES = {
    "thehindu.com": "The Hindu", "livemint.com": "Mint", "theguardian.com": "The Guardian",
    "theverge.com": "The Verge", "techcrunch.com": "TechCrunch", "reuters.com": "Reuters",
    "bloomberg.com": "Bloomberg", "ft.com": "Financial Times", "wired.com": "Wired",
    "arstechnica.com": "Ars Technica", "cnbc.com": "CNBC", "nytimes.com": "The New York Times",
    "indiatoday.in": "India Today", "ndtv.com": "NDTV", "business-standard.com": "Business Standard",
    "geekwire.com": "GeekWire", "thenextweb.com": "The Next Web", "statnews.com": "STAT",
    "nature.com": "Nature", "science.org": "Science", "technologyreview.com": "MIT Technology Review",
    "theinformation.com": "The Information", "forbes.com": "Forbes", "apnews.com": "AP",
    "claude.com": "Anthropic Support",
}


def publisher_from_url(url: str) -> str:
    try:
        host = urllib.parse.urlparse(url).netloc.lower().replace("www.", "")
    except Exception:
        return ""
    for domain, name in PUBLISHER_NAMES.items():
        if host == domain or host.endswith("." + domain):
            return name
    return ""


def clean_title(raw: str) -> str:
    t = clean(raw or "")
    t = re.sub(r"\s*\|\s*Explained\s*$", "", t, flags=re.I)
    t = OUTLET_TAIL.sub("", t)
    t = OUTLET_SUFFIX_RE.sub("", t)
    t = re.sub(r"\s+[-|]\s+(?:[A-Z][A-Za-z0-9.&'-]*\s*){1,4}(?:\.(?:com|in|vn|org|net|io|ai))?$", "", t) if len(t) > 70 else t
    t = re.sub(r"\s*\([^)]*/[^)]*$", "", t)
    t = re.sub(r"\s*\([^)]*$", "", t)
    return t.strip(" -–|()")


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:72].rstrip("-") or "story"


def parse_rss(xml_text: str, source: str) -> list[dict]:
    items = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items
    for item in root.findall(".//item"):
        title = clean_title(item.findtext("title") or "")
        link = (item.findtext("link") or "").strip()
        desc = clean(item.findtext("description") or item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or "")
        pub = item.findtext("pubDate") or ""
        if not title or not link:
            continue
        items.append({"title": title, "link": link, "summary": desc[:500], "source": source, "published": pub})
    return items


def fetch_google_news() -> tuple[list[dict], list[dict]]:
    out = []
    health = []
    for q in GOOGLE_NEWS_QUERIES:
        url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(q) + "&hl=en-IN&gl=IN&ceid=IN:en"
        try:
            items = parse_rss(fetch(url), "Google News")
            out.extend(items)
            health.append({"source": "Google News", "query": q, "url": url, "ok": True, "count": len(items), "status": "ok" if items else "empty"})
        except Exception as e:
            print(f"[warn] google news {q}: {e}")
            health.append({"source": "Google News", "query": q, "url": url, "ok": False, "count": 0, "status": "error", "error": str(e)[:200]})
    return out, health


def fetch_techmeme() -> tuple[list[dict], list[dict]]:
    health = []
    for url in ["https://www.techmeme.com/feed.xml", "https://www.techmeme.com/river"]:
        try:
            items = parse_rss(fetch(url), "Techmeme")
            health.append({"source": "Techmeme", "url": url, "ok": True, "count": len(items), "status": "ok" if items else "empty"})
            if items:
                return items, health
        except Exception as e:
            print(f"[warn] techmeme {url}: {e}")
            health.append({"source": "Techmeme", "url": url, "ok": False, "count": 0, "status": "error", "error": str(e)[:200]})
    return [], health


def fetch_hn() -> tuple[list[dict], list[dict]]:
    out = []
    health = []
    for tag in ("front_page",):
        url = f"https://hn.algolia.com/api/v1/search?tags={tag}&hitsPerPage=20"
        try:
            data = json.loads(fetch(url))
            count = 0
            for hit in data.get("hits", []):
                title = clean_title(hit.get("title") or "")
                link = (hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}").strip()
                if not title:
                    continue
                points = hit.get("points") or 0
                out.append({
                    "title": title,
                    "link": link,
                    "summary": f"Hacker News front page signal ({points} points, {hit.get('num_comments') or 0} comments).",
                    "source": "Hacker News",
                    "published": hit.get("created_at") or "",
                    "score": points,
                })
                count += 1
            health.append({"source": "Hacker News", "url": url, "ok": True, "count": count, "status": "ok" if count else "empty"})
        except Exception as e:
            print(f"[warn] hn: {e}")
            health.append({"source": "Hacker News", "url": url, "ok": False, "count": 0, "status": "error", "error": str(e)[:200]})
    return out, health


def normalize_title(t: str) -> str:
    t = t.lower()
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = re.sub(r"\b(the|a|an|and|or|to|of|in|for|on|with|as|at|by|from|is|are|says|say|new|how|why)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def title_sim(a: str, b: str) -> float:
    sa, sb = set(normalize_title(a).split()), set(normalize_title(b).split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / max(1, len(sa | sb))


ENTITIES_STOP = {"the", "of", "for", "and", "in", "on", "to", "a", "an", "by", "with", "at", "from"}
NAMED_STOP = {
    "ai", "us", "eu", "uk", "un", "the", "new", "top", "ceo", "and", "of", "for", "in", "on",
    "to", "a", "an", "government", "report", "reports", "says", "say", "law", "laws", "tech",
    "data", "model", "models", "chip", "chips", "space", "cyber", "security", "startups",
}


def salient_entities(title: str) -> set[str]:
    """Multiword proper nouns that pin a story to a specific place, body or event."""
    out = set()
    for m in PROPER_PHRASE_RE.finditer(title or ""):
        words = [w for w in m.group(0).split() if w.lower() not in ENTITIES_STOP]
        if len(words) >= 2:
            out.add(" ".join(words).lower())
    return out


def named_tokens(title: str) -> set[str]:
    return {
        w.lower().strip(".,'’\"()")
        for w in (title or "").split()
        if w[:1].isupper() and len(w) > 2 and w.lower().strip(".,'’\"()") not in NAMED_STOP
    }


def same_event(a: str, b: str) -> bool:
    """Catch roundups and alternate takes on a story already selected."""
    shared_multi = salient_entities(a) & salient_entities(b)
    shared_names = named_tokens(a) & named_tokens(b)
    nums = {n for n in re.findall(r"\b\d[\d,.]*\b", a or "") if len(n) >= 4} & {
        n for n in re.findall(r"\b\d[\d,.]*\b", b or "") if len(n) >= 4
    }
    if bool(ROUNDUP_RE.search(a) or ROUNDUP_RE.search(b)) and (shared_multi or shared_names or nums):
        return True
    if shared_multi or len(shared_names) >= 2:
        return True
    if (shared_names or nums) and title_sim(a, b) >= 0.11:
        return True
    return False


def load_coverage_text() -> str:
    return COVERAGE.read_text(encoding="utf-8", errors="ignore").lower() if COVERAGE.exists() else ""


COVERAGE_TITLE_RE = re.compile(r"^- \*\*\[[^\]]+\]\*\* (.+)$", re.M)
COVERAGE_SIGNAL_RE = re.compile(r"^  - (.+)$", re.M)


def coverage_phrases(coverage: str) -> list[set[str]]:
    out = []
    for m in COVERAGE_TITLE_RE.finditer(coverage):
        out.append(set(normalize_title(m.group(1)).split()))
    for m in COVERAGE_SIGNAL_RE.finditer(coverage):
        s = set(normalize_title(m.group(1)).split())
        if len(s) >= 4:
            out.append(s)
    return out


def covered_by_coverage(title: str, phrases: list[set[str]]) -> bool:
    tok = set(normalize_title(title).split())
    if len(tok) < 3:
        return False
    for old in phrases:
        if len(old & tok) / max(1, len(old | tok)) >= 0.45:
            return True
    return False


# Strict editorial gate: every published story must be AI, frontier technology,
# or science. No politics, local news, markets, entertainment or consumer fluff.
CORE_AI_KEYWORDS = {
    "ai", "a.i.", "artificial intelligence", "agi", "generative ai", "genai", "llm",
    "large language model", "language model", "gpt", "chatgpt", "claude", "gemini",
    "openai", "anthropic", "deepmind", "deepseek", "meta ai", "grok", "mistral",
    "llama", "copilot", "model", "models", "foundation model", "neural", "transformer",
    "machine learning", "deep learning", "inference", "training", "reasoning",
    "agent", "agents", "ai agent", "alignment", "prompt", "benchmark",
    "nvidia", "gpu", "gpus", "tpu", "chip", "chips", "semiconductor", "blackwell",
    "data center", "datacenter", "data centre", "compute", "supercomputer",
    "quantum", "qubit", "robotics", "robot", "humanoid", "autonomous", "self-driving",
    "biotech", "gene editing", "crispr", "fusion", "space", "isro", "nasa", "spacex",
    "satellite", "telescope", "physics", "materials science", "battery", "semiconductors",
}
SUPPORTING_TECH_KEYWORDS = {
    "cybersecurity", "cyberattack", "hack", "hacking", "breach", "zero-day", "malware",
    "ransomware", "phishing", "vulnerability", "exploit", "encryption", "cryptography",
    "openssl", "cert-in", "cisa", "nsa", "security flaw", "patch",
    "software", "developer", "coding", "code", "open source", "open-source", "github",
    "linux", "api", "cloud", "aws", "azure", "browser", "operating system", "android",
    "ios", "javascript", "python", "programming", "compiler", "database", "protocol",
    "startup", "funding", "raises", "valuation", "ipo", "acquires", "acquisition",
    "privacy", "surveillance", "data protection", "dpdp", "gdpr", "antitrust",
    "ai law", "ai regulation", "ai safety", "ai policy", "ai act", "export controls",
    "research", "paper", "study", "scientists", "researchers", "lab", "arxiv",
    "internet", "broadband", "6g", "5g", "wifi", "chipmaking", "foundry", "tsmc",
}
HARD_EXCLUDE = {
    "box office", "cricket", "football", "election", "minister", "temple", "wedding",
    "weather", "rain", "festival", "condolence", "tribute", "movie", "film", "actor",
    "actress", "serial", "song", "best stock", "target price", "stock to buy", "horoscope",
    "rings in", "new year", "politics", "assembly", "protest", "arrest", "murder",
    "sexual", "abuse", "rape", "murdered", "celebrity", "cricket match", "ipl",
    "train", "railways", "metro", "road", "highway", "airport", "tourism", "hotel",
    "share price", "sensex", "nifty", "gold price", "petrol", "diesel", "auction",
    "prank", "custody", "detained", "sweet shop", "food safety", "poses as", "posed as",
    "fake identity", "cheated", "scam", "fraud case", "cop", "police",
    "exam questions", "tgt-pgt", "protests in", "aspirant", "viral for",
}


def compile_patterns(terms: set[str]) -> list[re.Pattern]:
    return [re.compile(r"\b" + re.escape(k) + r"\b" if " " not in k and len(k) <= 5
                       else (r"\b" if " " not in k else "") + re.escape(k), re.I)
            for k in terms]


CORE_PATTERNS = compile_patterns(CORE_AI_KEYWORDS)
SUPPORT_PATTERNS = compile_patterns(SUPPORTING_TECH_KEYWORDS)
EXCLUDE_PATTERNS = compile_patterns(HARD_EXCLUDE)


def relevance(title: str) -> float:
    if any(p.search(title) for p in EXCLUDE_PATTERNS):
        return -10.0
    core = sum(1 for p in CORE_PATTERNS if p.search(title))
    supp = sum(1 for p in SUPPORT_PATTERNS if p.search(title))
    if core == 0 and supp < 2:
        return -5.0
    return min(4.0, core * 1.2 + supp * 0.35)


def cluster_and_rank(items: list[dict], phrases: list[set[str]]) -> list[dict]:
    # dedupe by normalized title similarity
    clusters: list[dict] = []
    for it in items:
        it["n"] = normalize_title(it["title"])
        if not it["n"]:
            continue
        if relevance(it["title"]) <= 0:
            continue
        if covered_by_coverage(it["title"], phrases):
            continue
        found = None
        for c in clusters:
            if title_sim(it["title"], c["title"]) >= 0.58 or same_event(it["title"], c["title"]):
                found = c
                break
        if found:
            found["dupes"] += 1
            found["sources"].add(it.get("source", ""))
            found.setdefault("all_summaries", [found.get("summary", "")]).append(it.get("summary", ""))
            # prefer a specific story title over a generic roundup, plus richer copy
            it_roundup = bool(ROUNDUP_RE.search(it["title"]))
            c_roundup = bool(ROUNDUP_RE.search(found["title"]))
            if c_roundup and not it_roundup:
                found["title"] = it["title"]
                found["link"] = it["link"]
            if len(it.get("summary", "")) > len(found.get("summary", "")) and not it_roundup:
                found["summary"] = it["summary"]
            if "news.google.com" in found.get("link", "") and "news.google.com" not in it.get("link", ""):
                found["link"] = it["link"]
        else:
            clusters.append({**it, "dupes": 1, "sources": {it.get("source", "")},
                             "all_summaries": [it.get("summary", "")]})
    def score(c: dict) -> float:
        s = relevance(c["title"]) * 1.5
        srcs = c.get("sources", set())
        s += 2.0 * len(srcs)
        s += 0.3 * c.get("dupes", 1)
        s += min(2.0, len(c.get("summary", "")) / 250)
        s += min(2.0, (c.get("score", 0) or 0) / 200)
        # prefer primary tech/AI sources and real article links over google redirects
        if srcs & {"Techmeme", "Hacker News", "The Hindu", "Mint"}:
            s += 1.0
        if "news.google.com" in c.get("link", ""):
            s -= 3.0
        # freshness hint
        pub = c.get("published", "")
        try:
            if pub:
                d = email.utils.parsedate_to_datetime(pub)
                age_h = max(0.0, (dt.datetime.now(dt.timezone.utc) - d.astimezone(dt.timezone.utc)).total_seconds() / 3600)
                if age_h < 36:
                    s += 1.0
        except Exception:
            pass
        return s
    clusters.sort(key=score, reverse=True)
    return clusters


TOPIC_BUCKETS = {
    "frontier_models": ("grok", "claude", "gpt", "gemini", "llm", "model", "openai", "anthropic", "deepseek", "deepmind", "mistral", "llama", "agent", "benchmark", "reasoning"),
    "chips_compute": ("chip", "gpu", "tpu", "nvidia", "semiconductor", "data center", "datacenter", "data centre", "compute", "supercomputer", "tsmc", "foundry"),
    "ai_policy_safety": ("ai law", "ai regulation", "ai safety", "ai policy", "ai act", "alignment", "export control", "ban", "compliance", "dpdp", "gdpr", "court", "government", "mandate"),
    "cyber_privacy": ("hack", "breach", "cyber", "vulnerability", "malware", "phish", "ransom", "cert-in", "exploit", "zero-day", "encryption", "cryptography", "privacy", "surveillance"),
    "science_research": ("research", "paper", "study", "scientist", "arxiv", "physics", "biology", "biotech", "crispr", "gene", "fusion", "isro", "nasa", "spacex", "satellite", "telescope", "battery", "materials"),
    "robotics_quantum": ("robot", "robotics", "humanoid", "quantum", "qubit", "autonomous", "self-driving", "drone"),
    "ai_business": ("funding", "raises", "valuation", "ipo", "acqui", "revenue", "startup", "investment", "partnership", "deal"),
    "developer_infra": ("open source", "open-source", "github", "linux", "api", "cloud", "aws", "azure", "developer", "coding", "compiler", "database", "browser", "software"),
}


def topic_bucket(title: str) -> str:
    t = " " + title.lower() + " "
    for bucket, kws in TOPIC_BUCKETS.items():
        if any(k in t for k in kws):
            return bucket
    return "other"


def select_diverse(pool: list[dict], n: int, already: list[dict] | None = None, threshold: float = 0.25) -> list[dict]:
    """Spread cards across distinct topics and avoid near-duplicate takes on one event."""
    chosen: list[dict] = []
    baseline = list(already or [])
    # Pass 1: distinct topic bucket + lexical dissimilarity
    seen_topics = {topic_bucket(x["title"]) for x in baseline}
    for c in pool:
        b = topic_bucket(c["title"])
        if b in seen_topics or b == "other" or "news.google.com" in c.get("link", ""):
            continue
        if any(title_sim(c["title"], x["title"]) >= threshold or same_event(c["title"], x["title"])
               for x in chosen + baseline):
            continue
        chosen.append(c)
        seen_topics.add(b)
        if len(chosen) == n:
            return chosen
    # Pass 2: relax topic constraint, keep lexical dissimilarity
    for c in pool:
        if c in chosen or "news.google.com" in c.get("link", ""):
            continue
        if any(title_sim(c["title"], x["title"]) >= threshold or same_event(c["title"], x["title"])
               for x in chosen + baseline):
            continue
        chosen.append(c)
        if len(chosen) == n:
            return chosen
    # Pass 3: fill to n from ranked pool
    for c in pool:
        if c not in chosen:
            chosen.append(c)
            if len(chosen) == n:
                break
    return chosen


def pick_icon(text: str) -> str:
    t = text.lower()
    for k, v in TOPIC_ICONS.items():
        if k in t:
            return v
    return DEFAULT_ICON


def detect_date() -> dt.date:
    # allow override for local testing
    env = os.environ.get("ISSUE_DATE")
    if env:
        return dt.date.fromisoformat(env)
    return dt.datetime.now(dt.timezone.utc).date()


def next_issue_number(date: dt.date) -> int:
    """Reuse the issue number if this date was already generated (idempotent reruns)."""
    if MAPPING.exists():
        for line in MAPPING.read_text().splitlines():
            parts = line.split("\t")
            if parts and parts[0] == date.isoformat() and len(parts) > 1 and parts[1].isdigit():
                return int(parts[1])
    nums = []
    for p in DAILY.glob("timps-postcards-*.html"):
        m = re.search(r"Issue\s+(\d+)", p.read_text(encoding="utf-8", errors="ignore"))
        if m:
            nums.append(int(m.group(1)))
    if MAPPING.exists():
        for line in MAPPING.read_text().splitlines():
            parts = line.split("\t")
            if len(parts) > 1 and parts[1].isdigit():
                nums.append(int(parts[1]))
    return (max(nums) + 1) if nums else 1


def latest_issue_file() -> Path | None:
    files = sorted(DAILY.glob("timps-postcards-*.html"))
    return files[-1] if files else None


def extract_meta(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    m_title = re.search(r"<title>(.*?) — Issue (\d+)</title>", raw, re.S)
    # cover headline
    m_h1 = re.search(r'class="[^"]*card-headline[^"]*"[^>]*>(.*?)</', raw, re.S)
    m_deck = re.search(r'class="[^"]*card-deck[^"]*"[^>]*>(.*?)</div>', raw, re.S)
    date_m = re.search(r"timps-postcards-(\d{4}-\d{2}-\d{2})\.html", path.name)
    return {
        "file": path.name,
        "issue": int(m_title.group(2)) if m_title else 0,
        "title": clean(m_title.group(1)) if m_title else (clean(m_h1.group(1)) if m_h1 else path.stem),
        "headline": clean(m_h1.group(1)) if m_h1 else "",
        "deck": clean(m_deck.group(1)) if m_deck else "",
        "date": date_m.group(1) if date_m else "",
    }


def format_date_human(d: dt.date) -> str:
    return d.strftime("%b %d, %Y").replace(" 0", " ")


def format_date_long(d: dt.date) -> str:
    return d.strftime("%B %d, %Y").replace(" 0", " ")


CARD_CLASSES = ["card-sky", "card-cream", "card-lavender", "card-sky", "card-cream"]


def clean_summary(raw: str) -> str:
    """Strip RSS boilerplate, trailing outlet tags and 'read more' noise."""
    s = clean(raw or "")
    s = BYLINE_PREFIX_RE.sub("", s)
    s = OUTLET_TAIL.sub("", s)
    s = OUTLET_SUFFIX_RE.sub("", s)
    s = re.sub(r"(?i)\s*(?:read more|continue reading|full story|click here|article)\s*$", "", s)
    s = re.sub(r"(?i)\s+[-|–]\s+[A-Za-z0-9 .&']{2,45}$", "", s)
    s = re.sub(r"(?i)^getty images\s*", "", s)
    s = BARE_OUTLET_RE.sub("", s)
    return s.strip(" -–|—:()")


_PAGE_CACHE: dict[str, str] = {}
_RESOLVED_CACHE: dict[str, str] = {}

META_DESCRIPTION_PATTERNS = [
    r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:description["\']',
    r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']description["\']',
    r'<meta[^>]+name=["\']twitter:description["\'][^>]+content=["\']([^"\']+)["\']',
]


def fetch_page_cached(url: str, timeout: int = 20) -> str | None:
    if not url:
        return None
    if url in _PAGE_CACHE:
        return _PAGE_CACHE[url]
    try:
        raw = fetch(url, timeout=timeout)
    except Exception as e:
        print(f"[warn] article {url}: {e}")
        _PAGE_CACHE[url] = ""
        return None
    _PAGE_CACHE[url] = raw
    return raw


def extract_article_copy(url: str) -> dict:
    """Pull meta description and opening article paragraphs for a real 4-5 line brief."""
    raw = fetch_page_cached(url, timeout=15)
    if not raw:
        return {"meta": "", "paragraphs": [], "publisher_url": ""}
    publisher_url = ""
    if "techmeme.com" in url:
        # Scope to the specific item on the Techmeme archive page, not its lead story.
        frag = re.search(r"#a?(\d{6}p\d+)", url)
        scope = raw
        if frag:
            pos = raw.find(f'ID="{frag.group(1)}"')
            if pos >= 0:
                scope = raw[pos:pos + 6000]
        m = TECHMEME_OUTBOUND_RE.search(scope)
        if m:
            publisher_url = html.unescape(m.group(1))
            pub_raw = fetch_page_cached(publisher_url, timeout=15)
            if not pub_raw:
                return {"meta": "", "paragraphs": [], "publisher_url": publisher_url}
            raw = pub_raw
    meta = ""
    for pat in META_DESCRIPTION_PATTERNS:
        m = re.search(pat, raw, re.I)
        if m:
            candidate = clean(m.group(1))
            if len(candidate) > 40 and not re.search(r"(?i)view the full context on techmeme", candidate):
                meta = candidate
                break
    body = re.search(r"<article\b[^>]*>(.*?)</article>", raw, re.S | re.I)
    scope = body.group(1) if body else raw
    scope = re.sub(r"(?is)<(script|style|nav|footer|aside|form|header)\b[^>]*>.*?</\1>", " ", scope)
    paragraphs = []
    for m in re.finditer(r"<p\b[^>]*>(.*?)</p>", scope, re.S | re.I):
        text = clean(m.group(1))
        if 70 <= len(text) <= 1200 and not BOILERPLATE_RE.search(text):
            paragraphs.append(text)
        if len(paragraphs) >= 6:
            break
    return {"meta": meta, "paragraphs": paragraphs, "publisher_url": publisher_url}


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"(?<=[.!?])\s+(?=[A-Z\"“])", "\n", text)
    return [s.strip() for s in text.split("\n") if len(s.strip()) >= 30]


def is_headline_echo(text: str, title: str) -> bool:
    a, b = normalize_title(text), normalize_title(title)
    if not a or not b:
        return False
    if b and (b in a or (len(a) > 30 and a in b)):
        return True
    return title_sim(text, title) >= 0.5


def build_rich_description(story: dict, target: int = 420, minimum: int = 330) -> str:
    """Assemble a clear 4-5 line description from real article copy, never a headline echo."""
    title = story["title"]
    art = story.get("article") or {}
    pools = []
    if art.get("meta"):
        pools.append(clean_summary(art["meta"]))
    pools.extend(clean_summary(p) for p in art.get("paragraphs", []))
    pools.extend(clean_summary(s) for s in story.get("all_summaries", []))
    pools.append(clean_summary(story.get("summary", "")))

    sentences: list[str] = []
    seen: set[str] = set()
    for pool in pools:
        for sent in split_sentences(pool):
            if (BOILERPLATE_RE.search(sent) or is_headline_echo(sent, title)
                    or len(sent) > 380 or len(OUTLET_MENTION_RE.findall(sent)) >= 2):
                continue
            key = normalize_title(sent)[:120]
            if key in seen:
                continue
            seen.add(key)
            sentences.append(sent)

    out: list[str] = []
    total = 0
    for sent in sentences:
        if total >= minimum and len(out) >= 2:
            break
        if out and total + len(sent) > target + 90:
            continue
        out.append(sent)
        total += len(sent) + 1
        if total >= target:
            break
    desc = " ".join(out).strip()

    if len(desc) < minimum:
        # Fallback: cleaned feed text with any exact headline prefix removed.
        feed = clean_summary(story.get("summary", ""))
        if feed.lower().startswith(title.lower()[:50]):
            feed = feed[len(title):].strip(" -–—:|")
        if len(feed) >= 60 and not is_headline_echo(feed, title) and feed not in desc:
            desc = (desc + " " + feed).strip()
    return desc or "See the linked report for full details."


def build_story_copy(story: dict) -> tuple[str, str]:
    """Return (deck, 4-5 line body description) from real publisher copy."""
    title = story["title"]
    art = story.get("article") or {}
    pools = []
    if art.get("meta"):
        pools.append(clean_summary(art["meta"]))
    pools.extend(clean_summary(p) for p in art.get("paragraphs", []))
    pools.extend(clean_summary(s) for s in story.get("all_summaries", []))
    pools.append(clean_summary(story.get("summary", "")))

    sentences: list[str] = []
    for pool in pools:
        for sent in split_sentences(pool):
            if (BOILERPLATE_RE.search(sent) or is_headline_echo(sent, title)
                    or len(sent) > 380 or len(OUTLET_MENTION_RE.findall(sent)) >= 2):
                continue
            if any(title_sim(sent, prev) >= 0.55 for prev in sentences):
                continue
            sentences.append(sent)

    body: list[str] = []
    total = 0
    for sent in sentences:
        if total >= 330 and len(body) >= 2:
            break
        if body and total + len(sent) > 510:
            continue
        body.append(sent)
        total += len(sent) + 1
    desc = " ".join(body).strip()

    # Deck is a distinct one-sentence angle, never an echo of the headline.
    deck = ""
    deck_pools = ([clean_summary(art["meta"])] if art.get("meta") else []) + [
        clean_summary(s) for s in story.get("all_summaries", [])
    ]
    first_sent = split_sentences(desc)[0] if split_sentences(desc) else desc[:220]
    for pool in deck_pools:
        for sent in split_sentences(pool):
            if 45 <= len(sent) <= 230 and not BOILERPLATE_RE.search(sent) and not is_headline_echo(sent, title):
                if title_sim(sent, first_sent) >= 0.55:
                    continue
                deck = sent
                break
        if deck:
            break
    if not deck and desc:
        first = split_sentences(desc)
        deck = first[0] if first else desc[:220]
    if len(deck) > 230:
        deck = deck[:227].rsplit(" ", 1)[0] + "..."
    return deck, (desc or "See the linked report for full details.")


def enrich_stories(stories: list[dict], limit: int = 24) -> None:
    """Fetch publisher copy concurrently so every card has a real 4-5 line brief."""
    def one(c: dict) -> None:
        try:
            url = resolve_real_url(c.get("link", ""))
            c["resolved_link"] = url
            if "news.google.com" in url:
                # Google News article pages are JS shells; never use their boilerplate as copy.
                summ = clean_summary(c.get("summary", ""))
                c["article"] = {"meta": "", "paragraphs": [], "publisher_url": ""}
                c["deck"], c["description"] = summ, summ
                return
            c["article"] = extract_article_copy(url)
            pub = (publisher_from_url(c["article"].get("publisher_url") or "") or
                   publisher_from_url(url))
            if pub:
                c["primary_source"] = pub
            elif c.get("primary_source") == "Google News" and len(c.get("sources") or []) > 1:
                others = sorted(set(c["sources"]) - {"Google News"})
                if others:
                    c["primary_source"] = others[0]
            c["deck"], c["description"] = build_story_copy(c)
        except Exception as e:
            print(f"[warn] enrich {c['title'][:60]}: {e}")
            c["deck"], c["description"] = clean_summary(c.get("summary", "")), clean_summary(c.get("summary", ""))

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(one, stories[:limit]))


def short_label(title: str, maxlen: int = 26) -> str:
    words = title.split()
    out = ""
    for w in words:
        if len(out) + len(w) + 1 > maxlen:
            break
        out = (out + " " + w).strip()
    return out or title[:maxlen]


def build_story_card(idx: int, story: dict) -> str:
    """Match the exact structure of daily/timps-postcards-YYYY-MM-DD.html."""
    n = idx + 1
    source = html.escape(story.get("primary_source") or next(iter(story.get("sources") or ["Web"])))
    title = html.escape(story["title"])
    desc = html.escape(story.get("description") or clean_summary(story.get("summary") or ""))
    card_deck = html.escape(story.get("deck") or desc[:230])
    link = html.escape(story.get("resolved_link") or story.get("link") or "#")
    tag = html.escape(pick_icon(story["title"]).upper())
    return f"""  <div id="s{n}" class="story-card {CARD_CLASSES[idx % len(CARD_CLASSES)]} section-anchor">
    <div class="page-chip">{n:02d} &middot; {tag}</div>
    <div class="card-routine">{source}</div>
    <h2 class="card-headline {'lg' if idx == 0 else ''}">{title}</h2>
    <div class="card-deck">{card_deck}</div>
    <div class="card-body clearfix">
      <p>{desc}</p>
    </div>
    <a class="source-link" href="{link}" target="_blank">Full story &middot; {source}</a>

  </div>
"""


def build_signal(story: dict, i: int) -> str:
    source = html.escape(story.get("primary_source") or next(iter(story.get("sources") or ["Web"])))
    title = html.escape(story["title"])
    desc = story.get("description") or clean_summary(story.get("summary") or "")
    if len(desc) > 285:
        desc = desc[:285].rsplit(" ", 1)[0] + "..."
    if not desc:
        desc = "See source for details."
    link = html.escape(story.get("resolved_link") or story.get("link") or "#")
    return f"""      <div class="signal-row">
        <div class="signal-num n{i+1}">{i+1}</div>
        <div>
          <div class="signal-title">{title}</div>
          <div class="signal-desc">{html.escape(desc)}</div>
          <a class="signal-link" href="{link}" target="_blank">{source} &#8597;</a>
        </div>
      </div>"""


def resolve_real_url(url: str) -> str:
    # Google News RSS links redirect; try to resolve to publisher URL.
    if "news.google.com" not in url:
        return url
    if url in _RESOLVED_CACHE:
        return _RESOLVED_CACHE[url]
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            out = r.geturl()
    except Exception:
        out = url
    _RESOLVED_CACHE[url] = out
    return out


def extract_og_image(page_url: str) -> str | None:
    try:
        raw = fetch(page_url, timeout=30)
    except Exception:
        return None
    for pat in [
        r'property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
        r'name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'"image"\s*:\s*"(https?://[^"]+)"',
    ]:
        m = re.search(pat, raw, re.I)
        if m:
            img = html.unescape(m.group(1))
            if img.startswith("//"):
                img = "https:" + img
            if img.startswith("http"):
                return img
    return None


def download_lead_image(stories: list[dict], dest: Path) -> bool:
    for s in stories[:6]:
        url = s.get("link", "")
        real = resolve_real_url(url)
        s["resolved_link"] = real
        img = extract_og_image(real)
        if not img:
            continue
        try:
            data = fetch(img, timeout=30, binary=True)
            if not isinstance(data, (bytes, bytearray)) or len(data) < 5000:
                continue
            tmp = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "timps-lead-image"
            tmp.write_bytes(data)
            # use existing prep_img.py for consistent 1600x900 jpg
            prep = ROOT / "assets" / "thumbs" / "prep_img.py"
            r = subprocess.run([sys.executable, str(prep), str(tmp), str(dest)], capture_output=True, text=True)
            if r.returncode == 0 and dest.exists() and dest.stat().st_size > 5000:
                print(f"[thumb] {dest.name} from {real}")
                print(r.stdout.strip())
                return True
            # fallback: save raw bytes as jpg if already jpeg-ish
            if data[:3] == b"\xff\xd8\xff":
                dest.write_bytes(data)
                print(f"[thumb] saved raw jpeg for {real}")
                return True
        except Exception as e:
            print(f"[warn] image from {url}: {e}")
    return False


INDIAN_FEEDS = [
    ("The Hindu", "https://www.thehindu.com/sci-tech/technology/feeder/default.rss"),
    ("The Hindu", "https://www.thehindu.com/sci-tech/science/feeder/default.rss"),
    ("Mint", "https://www.livemint.com/rss/technology"),
    ("NDTV", "https://feeds.feedburner.com/NDTV-LatestNews"),
    ("India Today", "https://www.indiatoday.in/rss/home"),
    # Business Standard direct RSS returns 403; covered via site-targeted Google News query.
]


def fetch_indian_press() -> tuple[list[dict], list[dict]]:
    out = []
    health = []
    for source, url in INDIAN_FEEDS:
        try:
            items = parse_rss(fetch(url, timeout=25), source)
            out.extend(items)
            health.append({"source": source, "url": url, "ok": True, "count": len(items), "status": "ok" if items else "empty"})
        except Exception as e:
            print(f"[warn] {source} {url}: {e}")
            health.append({"source": source, "url": url, "ok": False, "count": 0, "status": "error", "error": str(e)[:200]})
    return out, health


def template_style(latest: Path | None) -> str:
    if latest and latest.exists():
        raw = latest.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"<style>.*?</style>", raw, re.S)
        if m:
            return m.group(0)
    return "<style></style>"


def build_issue_html(date: dt.date, issue: int, publication_no: int, stories: list[dict],
                     signals: list[dict], latest: Path | None) -> str:
    d_long = format_date_long(date)
    d_short = format_date_human(date)
    headline = html.escape(stories[0]["title"])
    lead_deck = stories[0].get("description") or clean_summary(stories[0]["summary"])
    deck = html.escape(lead_deck[:300].rsplit(" ", 1)[0] + ("..." if len(lead_deck) > 300 else ""))
    style = template_style(latest)
    toc = "\n".join(
        f'      <a href="#s{i+1}" class="toc-link">{html.escape(short_label(s["title"]))}</a>'
        for i, s in enumerate(stories[:5])
    )
    cards = "\n".join(build_story_card(i, s) for i, s in enumerate(stories[:5]))
    sig_rows = "\n".join(build_signal(s, i) for i, s in enumerate(signals[:5]))
    pills = "\n".join(f'      <span class="pill light">{html.escape(short_label(s["title"], 24))}</span>' for s in stories[:5])
    themes = "\n".join(
        f'      <div class="theme-item">{html.escape(short_label(s["title"], 80))}</div>'
        for s in stories[:5]
    )
    sources_rows = []
    for s in stories[:5] + signals[:5]:
        src = html.escape(s.get("primary_source") or next(iter(s.get("sources") or ["Web"])))
        link = html.escape(s.get("resolved_link") or s.get("link") or "#")
        sources_rows.append(f'        <a href="{link}" target="_blank">{src} &mdash; {html.escape(short_label(s["title"], 90))}</a>')
    sources_html = "\n".join(sources_rows)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="TIMPS">
<link rel="manifest" href="../manifest.json">
<link rel="icon" type="image/png" sizes="16x16" href="../assets/icon-16.png">
<link rel="icon" type="image/png" sizes="32x32" href="../assets/icon-32.png">
<link rel="icon" type="image/png" sizes="48x48" href="../assets/icon-48.png">
<link rel="icon" href="../favicon.ico" sizes="any">
<link rel="apple-touch-icon" href="../assets/icon-180.png">
<title>TIMPS PostCards — Issue {issue}</title>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:ital,opsz,wght@0,6..72,300..800;1,6..72,300..800&family=Special+Elite&display=swap" rel="stylesheet">
{style}
</head>
<body>
<nav class="nav">
  <a href="../index.html" class="nav-logo">
    <span class="nav-logo-mark"><img src="../assets/timps-postcards.png" alt="TIMPS"></span>
    <span>TIMPS PostCards</span>
  </a>
  <div class="nav-links">
    <a href="../articles.html" class="nav-link">Articles</a>
    <a href="../archive.html" class="nav-link">Archive</a>
    <a href="timps-postcards-{date.isoformat()}.html" class="nav-link">Latest Issue</a>
    <a href="../index.html#subscribe" class="nav-link">Subscribe</a>
  </div>
  <a href="../index.html#subscribe" class="nav-cta">Subscribe</a>
</nav>

<div class="page-layout">
  <aside class="toc-sidebar">
    <nav class="toc-nav">
{toc}
      <a href="#signals" class="toc-link">Signals</a>
      <a href="#themes" class="toc-link">Themes</a>
      <a href="#tool" class="toc-link">Watch</a>
      <a href="#sources" class="toc-link">Sources</a>
    </nav>
  </aside>

  <div class="wrapper">

  <div id="intro" class="cover-card section-anchor">
    <div class="cover-eyebrow">Est. 2026 &middot; Hyderabad</div>
    <div class="cover-title">TIMPS<br>PostCards</div>
    <div class="cover-sub">AI Intelligence Digest &middot; Your Daily Signal from the Machine Frontier</div>
    <div class="cover-divider"></div>
    <div class="cover-meta">
      <span>Issue {issue}</span>
      <span>{d_long}</span>
      <span>No. {publication_no}</span>
    </div>
    <div class="cover-badge">&#11041; {publication_no} Issues &mdash; Built with the TIMPS Ecosystem</div>
    <div class="top5-pill">
      <span class="pill">5 Top Signals</span>
{pills}
    </div>
  </div>

{cards}

  <div id="signals" class="story-card card-cream section-anchor">
    <div class="page-chip">06 &middot; SIGNALS</div>
    <div class="card-routine">Quick Hits</div>
    <h2 class="card-headline sm">Five More Signals</h2>
    <div class="signals-grid" style="margin-top:16px;">
{sig_rows}
    </div>
  </div>

  <div id="themes" class="story-card card-lavender section-anchor">
    <div class="page-chip">07 &middot; CLOSER</div>
    <div class="card-routine">Top Themes</div>
    <h2 class="card-headline sm">Five Patterns to Watch</h2>
    <div class="themes-grid" style="margin-top:16px;">
{themes}
    </div>
    <div id="tool" class="tool-week section-anchor">
      <div class="tool-week-eyebrow">Watch of the Day</div>
      <div class="tool-week-name">{html.escape(short_label(stories[0]["title"], 60))}</div>
      <div class="tool-week-desc">{deck}</div>
    </div>
    <div id="sources" class="output-card section-anchor">
      <div class="output-title">Sources Cited</div>
      <div class="sources-grid">
{sources_html}
      </div>
    </div>
  </div>

<footer class="footer">
    <div class="footer-logo">
      <div class="footer-mark"><img src="../assets/timps-postcards.png" alt="TIMPS"></div>
      <span class="footer-brand">TIMPS PostCards</span>
    </div>
    <div class="footer-center">Issue {issue} &middot; {d_long}<br>Hyderabad, India</div>
    <div class="footer-right">
      <a href="../index.html">Home</a><br>
      <a href="../archive.html">Archive</a><br>
      &copy; 2026 TIMPS
    </div>
  </footer>

</div>
</div>
</div>
</body>
</html>
"""


def update_mapping(date: dt.date, issue: int, thumb_name: str, headline: str) -> None:
    icon = pick_icon(headline)
    line = f"{date.isoformat()}\t{issue}\t{thumb_name}\t{headline}\ticon"
    existing = MAPPING.read_text(encoding="utf-8") if MAPPING.exists() else ""
    if date.isoformat() in existing:
        return
    with MAPPING.open("a", encoding="utf-8") as f:
        f.write((("" if existing.endswith("\n") or not existing else "\n") + line + "\n"))
    print(f"[mapping] {line}")


def pub_row(date: dt.date, publication_no: int, headline: str, thumb_name: str, href_prefix: str = "daily/") -> str:
    thumb = f"{href_prefix}assets/thumbs/{thumb_name}" if href_prefix == "../" else f"assets/thumbs/{thumb_name}"
    return f"""    <a href="daily/timps-postcards-{date.isoformat()}.html" class="pub-row">
      <div class="pub-thumb"><img src="{thumb}" alt=""></div>
      <span class="pub-date">{format_date_human(date)}</span>
      <div class="pub-title-row">
        <span class="pub-badge outline">No. {publication_no}</span>
        <span class="pub-title">{html.escape(headline)}</span>
      </div>
      <div class="pub-preview"><img src="{thumb}" alt=""></div>
    </a>
"""


def wire_hubs(date: dt.date, issue: int, publication_no: int, headline: str, deck: str, thumb_name: str) -> None:
    new_file = f"daily/timps-postcards-{date.isoformat()}.html"
    d_long = format_date_long(date)
    d_short = format_date_human(date)

    # index.html
    p = ROOT / "index.html"
    s = p.read_text(encoding="utf-8")
    s = re.sub(r'href="daily/timps-postcards-\d{4}-\d{2}-\d{2}\.html" class="nav-link">Latest Issue',
               f'href="{new_file}" class="nav-link">Latest Issue', s, count=1)
    s = re.sub(r'(<img class="hero-bg" src=")[^"]+(" alt="TIMPS Hero">)',
               rf'\1assets/thumbs/{thumb_name}\2', s, count=1)
    s = re.sub(r'(<div class="today-issue-thumb">\s*<img src=")[^"]+(" alt="">)',
               rf'\1assets/thumbs/{thumb_name}\2', s, count=1)
    s = re.sub(r'<span class="today-issue-kicker">.*?</span>',
               f'<span class="today-issue-kicker">Today\'s Issue &middot; &#8471; {publication_no} &middot; {d_short}</span>',
               s, count=1, flags=re.S)
    s = re.sub(r'<h1 class="today-issue-title">.*?</h1>',
               f'<h1 class="today-issue-title">{html.escape(headline)}</h1>', s, count=1, flags=re.S)
    s = re.sub(r'<p class="today-issue-deck">.*?</p>',
               f'<p class="today-issue-deck">{html.escape(deck)}</p>', s, count=1, flags=re.S)
    s = re.sub(r'(<a href=")[^"]+(" class="btn-chunky filled">Read full issue)',
               rf'\1{new_file}\2', s, count=1)
    # recent issues list: trim to 9 and prepend new row
    m = re.search(r'(<div class="pub-list" id="postList">\n)(.*?)(\n  </div>)', s, re.S)
    if m:
        rows = [r for r in re.split(r"\n(?=    <a href=\"daily/timps-postcards-)", m.group(2).strip()) if r.strip()]
        new_row = pub_row(date, publication_no, headline, thumb_name).strip()
        s = s[:m.start(2)] + "\n" + new_row + "\n\n" + "\n".join(rows[:9]) + "\n" + s[m.end(2):]
    s = re.sub(r'Last 10 of \d+ publications', f'Last 10 of {publication_no} publications', s, count=1)
    p.write_text(s, encoding="utf-8")
    print("[wire] index.html")

    # archive.html
    p = ROOT / "archive.html"
    s = p.read_text(encoding="utf-8")
    s = re.sub(r'href="daily/timps-postcards-\d{4}-\d{2}-\d{2}\.html" class="nav-link">Latest Issue',
               f'href="{new_file}" class="nav-link">Latest Issue', s, count=1)
    s = re.sub(r'<span class="archive-count">\d+ publications</span>',
               f'<span class="archive-count">{publication_no} publications</span>', s, count=1)
    m = re.search(r'(<div class="pub-list" id="postList">\n)(.*?)(\n  </div>)', s, re.S)
    if m:
        new_row = pub_row(date, publication_no, headline, thumb_name).strip()
        s = s[:m.start(2)] + "\n" + new_row + "\n\n" + m.group(2).lstrip("\n") + s[m.end(2):]
    p.write_text(s, encoding="utf-8")
    print("[wire] archive.html")

    # articles.html and every article page
    p = ROOT / "articles.html"
    s = p.read_text(encoding="utf-8")
    s = re.sub(r'href="daily/timps-postcards-\d{4}-\d{2}-\d{2}\.html" class="nav-link">Latest Issue',
               f'href="{new_file}" class="nav-link">Latest Issue', s, count=1)
    p.write_text(s, encoding="utf-8")
    print("[wire] articles.html")

    for ap in (ROOT / "articles").glob("article-*.html"):
        s = ap.read_text(encoding="utf-8")
        new = re.sub(r'href="\.\./daily/timps-postcards-\d{4}-\d{2}-\d{2}\.html" class="nav-link">Latest Issue',
                     f'href="../{new_file}" class="nav-link">Latest Issue', s, count=1)
        if new != s:
            ap.write_text(new, encoding="utf-8")

    # coverage log
    subprocess.run([sys.executable, str(ROOT / "update_coverage_log.py")], check=True)


def validate_issue_artifacts(issue_path: Path, thumb_path: Path) -> None:
    raw = issue_path.read_text(encoding="utf-8", errors="ignore")
    # Basic structure guards so we never publish a broken shell.
    for marker in ("<title>", "class=\"card-headline", "Sources Cited", "class=\"footer"):
        if marker not in raw:
            raise SystemExit(f"[error] Generated issue missing marker: {marker}")
    if not thumb_path.exists() or thumb_path.stat().st_size < 5000:
        raise SystemExit(f"[error] Missing/invalid lead thumbnail: {thumb_path}")


def validate_site_outputs(min_stories: int) -> None:
    # latest.json must parse cleanly (if present/expected by the site ecosystem).
    latest = ROOT / "latest.json"
    if latest.exists():
        try:
            json.loads(latest.read_text(encoding="utf-8"))
        except Exception as e:
            raise SystemExit(f"[error] latest.json is not valid JSON: {e}")
    # rss.xml must be valid XML (if present).
    rss = ROOT / "rss.xml"
    if rss.exists():
        try:
            ET.fromstring(rss.read_text(encoding="utf-8", errors="ignore"))
        except Exception as e:
            raise SystemExit(f"[error] rss.xml is not valid XML: {e}")
    # Guard: never allow a thin/empty generation to be considered healthy.
    if min_stories < 10:
        raise SystemExit(f"[error] Refusing to publish: only {min_stories} stories selected")


def write_source_health(date: dt.date, feed_health: list[dict], selected_count: int, status: str) -> None:
    out = ROOT / "data" / "source-health.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "date": date.isoformat(),
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
        "status": status,
        "selected_story_count": selected_count,
        "feeds": feed_health,
        "summary": {
            "ok": sum(1 for f in feed_health if f.get("ok")),
            "failed": sum(1 for f in feed_health if not f.get("ok")),
            "empty": sum(1 for f in feed_health if f.get("ok") and (f.get("count") or 0) == 0),
            "total_items": sum(int(f.get("count") or 0) for f in feed_health),
        },
    }
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[health] wrote {out.relative_to(ROOT)} ({payload['summary']})")


def main() -> None:
    date = detect_date()
    min_stories = int(os.environ.get("MIN_STORIES", "10"))
    print(f"[daily] Generating issue for {date.isoformat()}")
    latest = latest_issue_file()
    issue = next_issue_number(date)
    # mapping issue number -> display No. offset (242 - 215 = 27 for current archive)
    # derive from the last archived issue before this date so reruns stay stable
    display_offset = 27
    if MAPPING.exists():
        lines = [l.split("\t") for l in MAPPING.read_text().splitlines() if "\t" in l and l.split("\t")[0] < date.isoformat()]
        if lines and lines[-1][1].isdigit():
            display_offset = 242 - int(lines[-1][1])
    publication_no = issue + display_offset

    coverage = coverage_phrases(load_coverage_text())
    raw_items = []
    feed_health: list[dict] = []
    for name, fn in [
        ("Techmeme", fetch_techmeme),
        ("Indian press", fetch_indian_press),
        ("Google News", fetch_google_news),
        ("Hacker News", fetch_hn),
    ]:
        got, health = fn()
        print(f"[fetch] {name}: {len(got)} items")
        raw_items.extend(got)
        feed_health.extend(health)

    # Aggregate feed health by source for the log (keep per-URL detail too).
    clusters = cluster_and_rank(raw_items, coverage)
    if len(clusters) < min_stories:
        write_source_health(date, feed_health, len(clusters), status="aborted_insufficient_stories")
        print(f"[error] Only {len(clusters)} unique stories after dedupe; aborting to avoid a thin issue.")
        sys.exit(1)
    for c in clusters[:24]:
        c["primary_source"] = sorted(c["sources"])[0]
    enrich_stories(clusters[:24], limit=24)
    # Only publish stories backed by real 4-5 line publisher prose.
    usable = [c for c in clusters[:24] if len(c.get("description") or "") >= 280]
    pool = usable if len(usable) >= 10 else clusters[:24]
    stories = select_diverse(pool, 5)
    signals = select_diverse([c for c in pool if c not in stories], 5, already=stories)
    thumb_name = f"thumb-{date.isoformat()}.jpg"
    dest = THUMBS / thumb_name
    has_thumb = download_lead_image(stories, dest)
    if not has_thumb:
        # never generate a placeholder graphic: reuse latest real photo, or fail
        if latest:
            prev_thumb = THUMBS / f"thumb-{latest.stem.split('-')[-1]}.jpg"
            if prev_thumb.exists():
                import shutil
                shutil.copyfile(prev_thumb, dest)
                print(f"[thumb] reused real photo from {prev_thumb.name}")
            else:
                print("[error] Could not fetch a real lead image; aborting.")
                sys.exit(1)
        else:
            print("[error] Could not fetch a real lead image; aborting.")
            sys.exit(1)

    for s in stories[:6]:
        if s.get("resolved_link"):
            s["link"] = s["resolved_link"]

    headline = stories[0]["title"]
    lead_deck = stories[0].get("description") or clean_summary(stories[0]["summary"])
    deck = lead_deck[:300].rsplit(" ", 1)[0] + ("..." if len(lead_deck) > 300 else "")
    issue_path = DAILY / f"timps-postcards-{date.isoformat()}.html"
    html_out = build_issue_html(date, issue, publication_no, stories, signals, latest)
    # Validate BEFORE mutating hub pages so an upstream/feed failure never overwrites index/archive.
    tmp_path = issue_path.with_suffix(".html.tmp")
    tmp_path.write_text(html_out, encoding="utf-8")
    validate_issue_artifacts(tmp_path, dest)
    validate_site_outputs(min_stories=len(stories) + len(signals))

    tmp_path.replace(issue_path)
    print(f"[issue] wrote {issue_path.relative_to(ROOT)} (Issue {issue}, No. {publication_no})")

    update_mapping(date, issue, thumb_name, headline)
    wire_hubs(date, issue, publication_no, headline, deck, thumb_name)
    write_source_health(date, feed_health, len(stories) + len(signals), status="ok")
    print("[done] Daily issue generated and wired.")


if __name__ == "__main__":
    main()
