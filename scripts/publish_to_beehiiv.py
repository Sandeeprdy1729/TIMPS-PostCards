#!/usr/bin/env python3
"""
Publish TIMPS PostCards deep-dive articles to Beehiiv.

Supports:
  - Single article:  python scripts/publish_to_beehiiv.py articles/article-foo.html --publish
  - All articles:    python scripts/publish_to_beehiiv.py --all --publish
  - Dry run:         python scripts/publish_to_beehiiv.py --all --dry-run

Requires env vars (or .env):
  BEEHIVE_ID          Beehiiv publication ID (with or without pub_ prefix)
  BEEHIIV_API_KEY     Beehiiv API key

Optional:
  SITE_URL            Base site URL for absolute links/images
                      (default: https://sandeeprdy1729.github.io/TIMPS-PostCards)

Idempotency:
  A mapping file (data/beehiiv-posts.json) records source file -> Beehiiv post ID.
  If a post ID exists, the script updates that post instead of creating a duplicate.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SITE_URL = "https://sandeeprdy1729.github.io/TIMPS-PostCards"
MAPPING_PATH = ROOT / "data" / "beehiiv-posts.json"


def load_env(path: Path = ROOT / ".env") -> dict:
    env = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            env[k.strip()] = v.strip().strip("\"'")
    return env


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def load_mapping() -> dict:
    if MAPPING_PATH.exists():
        try:
            return json.loads(read_text(MAPPING_PATH))
        except Exception:
            return {"posts": {}}
    return {"posts": {}}


def save_mapping(mapping: dict) -> None:
    write_text(MAPPING_PATH, json.dumps(mapping, indent=2, ensure_ascii=False) + "\n")


def strip_tags(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    text = html_unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def html_unescape(s: str) -> str:
    import html

    return html.unescape(s)


def absolutize_urls(html: str, page_path: Path, site_url: str) -> str:
    base = site_url.rstrip("/") + "/" + page_path.relative_to(ROOT).as_posix()
    page_dir = base.rsplit("/", 1)[0] + "/"

    def repl_attr(m: re.Match) -> str:
        attr = m.group(1)
        quote = m.group(2)
        url = m.group(3)
        if url.startswith(("http://", "https://", "mailto:", "tel:", "#", "data:", "javascript:")):
            return m.group(0)
        if url.startswith("/"):
            abs_url = site_url.rstrip("/") + url
        else:
            abs_url = urllib.request.urljoin(page_dir, url)
        return f"{attr}={quote}{abs_url}{quote}"

    return re.sub(r"\b(src|href)=(['\"])([^'\"]+)\2", repl_attr, html)


def extract_article(page_path: Path, site_url: str) -> dict:
    content = read_text(page_path)

    title_m = re.search(r'<h1[^>]*class="[^"]*\bmasthead-h\b[^"]*"[^>]*>(.*?)</h1>', content, re.DOTALL)
    dek_m = re.search(r'<p[^>]*class="[^"]*\bmasthead-dek\b[^"]*"[^>]*>(.*?)</p>', content, re.DOTALL)
    meta_m = re.search(r'<div[^>]*class="[^"]*\bmasthead-meta\b[^"]*"[^>]*>(.*?)</div>', content, re.DOTALL)
    body_m = re.search(r'<article[^>]*class="[^"]*\barticle-body\b[^"]*"[^>]*>(.*?)</article>', content, re.DOTALL)

    if not title_m or not body_m:
        raise ValueError(f"Could not extract article structure from {page_path}")

    title = strip_tags(title_m.group(1))
    subtitle = strip_tags(dek_m.group(1)) if dek_m else ""
    meta_text = strip_tags(meta_m.group(1)) if meta_m else ""

    # Attempt to parse date from meta "Author · Date · X min read"
    date = ""
    read_time = ""
    for part in [p.strip() for p in meta_text.split("·")]:
        if re.search(r"\b\d{4}\b", part) and re.search(r"[A-Za-z]", part):
            date = part
        if "min read" in part.lower():
            read_time = part

    body_html = body_m.group(1).strip()

    # Remove site-specific endcard and keep sources/content.
    body_html = re.sub(r'<div[^>]*class="[^"]*\bendcard\b[^"]*"[^>]*>.*?</div>\s*', "", body_html, flags=re.DOTALL)
    # Remove inline scripts if any.
    body_html = re.sub(r"<script\b.*?</script>", "", body_html, flags=re.DOTALL | re.IGNORECASE)

    body_html = absolutize_urls(body_html, page_path, site_url)

    hero_m = re.search(r'<img[^>]+src=(["\'])([^"\']+)\1', body_m.group(1))
    thumbnail_url = ""
    if hero_m:
        src = hero_m.group(2)
        thumbnail_url = absolutize_urls(f'<img src="{src}">', page_path, site_url)
        thumb_m = re.search(r'src="([^"]+)"', thumbnail_url)
        thumbnail_url = thumb_m.group(1) if thumb_m else ""

    canonical = site_url.rstrip("/") + "/" + page_path.relative_to(ROOT).as_posix()

    return {
        "title": title,
        "subtitle": subtitle,
        "meta": meta_text,
        "date": date,
        "read_time": read_time,
        "body_html": body_html,
        "thumbnail_url": thumbnail_url,
        "canonical": canonical,
        "source_path": page_path.relative_to(ROOT).as_posix(),
    }


def build_beehiiv_body(article: dict) -> str:
    subtitle_html = ""
    if article["subtitle"]:
        subtitle_html = f'<p style="font-size:18px;line-height:1.6;color:#555;margin:0 0 24px;">{escape_html(article["subtitle"])}</p>'

    meta_html = ""
    if article["meta"]:
        meta_html = f'<p style="font-size:12px;letter-spacing:0.5px;color:#777;margin:0 0 24px;">{escape_html(article["meta"])}</p>'

    return f"""
<div style="max-width:700px;margin:0 auto;font-family:Georgia,serif;color:#1C2E22;">
  <p style="font-size:11px;letter-spacing:3px;text-transform:uppercase;color:#777;margin:0 0 12px;">TIMPS Deep Dive</p>
  <h1 style="font-size:40px;line-height:1.15;margin:0 0 16px;color:#1C2E22;">{escape_html(article['title'])}</h1>
  {subtitle_html}
  {meta_html}
  <hr style="border:none;border-top:1px solid #ddd;margin:24px 0;">
  <div style="font-size:17px;line-height:1.8;">
    {article['body_html']}
  </div>
  <hr style="border:none;border-top:1px solid #ddd;margin:32px 0 16px;">
  <p style="font-size:13px;color:#777;margin:0;">Originally published on <a href="{escape_attr(article['canonical'])}" style="color:#1C2E22;">TIMPS PostCards</a>.</p>
</div>
""".strip()


def escape_html(s: str) -> str:
    import html

    return html.escape(s, quote=False)


def escape_attr(s: str) -> str:
    import html

    return html.escape(s, quote=True)


def api_request(method: str, url: str, api_key: str, payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(req) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        try:
            return e.code, json.loads(body) if body else {"error": str(e)}
        except Exception:
            return e.code, {"error": body or str(e)}


def create_post(pub_id: str, api_key: str, payload: dict) -> tuple[int, dict]:
    url = f"https://api.beehiiv.com/v2/publications/pub_{pub_id}/posts"
    return api_request("POST", url, api_key, payload)


def update_post(pub_id: str, api_key: str, post_id: str, payload: dict) -> tuple[int, dict]:
    url = f"https://api.beehiiv.com/v2/publications/pub_{pub_id}/posts/{post_id}"
    # Beehiiv v2 post updates use PATCH.
    status, result = api_request("PATCH", url, api_key, payload)
    if status == 404:
        return create_post(pub_id, api_key, payload)
    return status, result


def post_payload(article: dict, publish: bool) -> dict:
    payload = {
        "title": article["title"],
        "subtitle": article["subtitle"][:200] if article["subtitle"] else "",
        "body_content": build_beehiiv_body(article),
        "status": "confirmed" if publish else "draft",
        "audience": "all" if publish else "free",
    }
    if article.get("thumbnail_url"):
        payload["thumbnail_url"] = article["thumbnail_url"]
    return payload


def discover_articles(all_articles: bool, files: list[str]) -> list[Path]:
    if all_articles:
        return sorted((ROOT / "articles").glob("article-*.html"))
    paths = []
    for f in files:
        p = (ROOT / f).resolve() if not os.path.isabs(f) else Path(f)
        if not p.exists():
            raise FileNotFoundError(f)
        paths.append(p)
    return paths


def main() -> int:
    global MAPPING_PATH
    parser = argparse.ArgumentParser(description="Publish TIMPS articles to Beehiiv")
    parser.add_argument("files", nargs="*", help="Article HTML files (relative to repo root or absolute)")
    parser.add_argument("--all", action="store_true", help="Publish all articles/article-*.html")
    parser.add_argument("--publish", action="store_true", help="Send immediately to audience=all")
    parser.add_argument("--draft", action="store_true", help="Create/update as draft (audience=none)")
    parser.add_argument("--dry-run", action="store_true", help="Extract and show what would be sent; no API calls")
    parser.add_argument("--site-url", default=os.environ.get("SITE_URL", DEFAULT_SITE_URL), help="Base site URL")
    parser.add_argument("--mapping", default=str(MAPPING_PATH), help="Path to mapping JSON file")
    args = parser.parse_args()

    if not args.all and not args.files:
        parser.error("Provide article files or --all")
    if args.publish and args.draft:
        parser.error("Use only one of --publish or --draft")

    publish = bool(args.publish)
    env = load_env()
    pub_id = (os.environ.get("BEEHIVE_ID") or env.get("BEEHIVE_ID", "")).strip().removeprefix("pub_")
    api_key = (os.environ.get("BEEHIIV_API_KEY") or env.get("BEEHIIV_API_KEY", "")).strip()

    mapping_path = Path(args.mapping)
    MAPPING_PATH = mapping_path
    mapping = load_mapping()
    posts = mapping.setdefault("posts", {})

    try:
        article_paths = discover_articles(args.all, args.files)
    except FileNotFoundError as e:
        print(f"Error: file not found: {e}", file=sys.stderr)
        return 1

    if not article_paths:
        print("No articles found.")
        return 0

    if not args.dry_run:
        if not pub_id:
            print("Error: BEEHIVE_ID not found in env/.env", file=sys.stderr)
            return 1
        if not api_key:
            print("Error: BEEHIIV_API_KEY not found in env/.env", file=sys.stderr)
            return 1

    print(f"Found {len(article_paths)} article(s). publish={publish} dry_run={args.dry_run}")
    failures = 0
    changed = 0

    for page_path in article_paths:
        rel = page_path.relative_to(ROOT).as_posix()
        try:
            article = extract_article(page_path, args.site_url)
        except Exception as e:
            print(f"[FAIL] {rel}: extract error: {e}", file=sys.stderr)
            failures += 1
            continue

        payload = post_payload(article, publish=publish)
        existing = posts.get(rel, {})
        post_id = existing.get("post_id")

        print(f"\n--- {rel}")
        print(f"title:    {article['title']}")
        print(f"subtitle: {article['subtitle'][:120]}{'...' if len(article['subtitle']) > 120 else ''}")
        print(f"date:     {article['date']}")
        print(f"body:     {len(payload['body_content'])} chars")
        print(f"post_id:  {post_id or '(new)'}")
        print(f"canonical:{article['canonical']}")

        if args.dry_run:
            continue

        if post_id:
            status, result = update_post(pub_id, api_key, post_id, payload)
            action = "updated"
        else:
            status, result = create_post(pub_id, api_key, payload)
            action = "created"

        if status in (200, 201):
            data = result.get("data", {})
            new_post_id = data.get("id") or post_id
            posts[rel] = {
                "post_id": new_post_id,
                "title": article["title"],
                "canonical": article["canonical"],
                "status": "published" if publish else "draft",
                "last_action": action,
            }
            changed += 1
            print(f"[OK] {action} post_id={new_post_id}")
        else:
            failures += 1
            print(f"[FAIL] {action} failed status={status}: {json.dumps(result, ensure_ascii=False)[:500]}", file=sys.stderr)

    if not args.dry_run and changed:
        mapping["posts"] = posts
        save_mapping(mapping)
        print(f"\nUpdated mapping: {mapping_path}")

    print(f"\nDone. success={len(article_paths) - failures} failed={failures} changed={changed}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
