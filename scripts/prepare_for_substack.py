#!/usr/bin/env python3
"""
Prepare TIMPS PostCards deep-dive articles for manual Substack publishing.

Outputs clean, copy-paste-ready HTML files to substack-ready/.

Usage:
  python3 scripts/prepare_for_substack.py --all
  python3 scripts/prepare_for_substack.py articles/article-foo.html
  python3 scripts/prepare_for_substack.py --all --out substack-ready
"""

from __future__ import annotations

import argparse
import html
import os
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SITE_URL = "https://sandeeprdy1729.github.io/TIMPS-PostCards"
DEFAULT_OUT = ROOT / "substack-ready"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def strip_tags(s: str) -> str:
    text = re.sub(r"<[^>]+>", " ", s)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def absolutize_urls(content_html: str, page_path: Path, site_url: str) -> str:
    page_dir = site_url.rstrip("/") + "/" + page_path.relative_to(ROOT).parent.as_posix() + "/"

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

    return re.sub(r"\b(src|href)=(['\"])([^'\"]+)\2", repl_attr, content_html)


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
    meta = strip_tags(meta_m.group(1)) if meta_m else ""
    body_html = body_m.group(1).strip()

    # Remove site-specific navigation/endcard blocks; keep sources and article content.
    body_html = re.sub(r'<div[^>]*class="[^"]*\bendcard\b[^"]*"[^>]*>.*?</div>\s*', "", body_html, flags=re.DOTALL)
    body_html = re.sub(r"<script\b.*?</script>", "", body_html, flags=re.DOTALL | re.IGNORECASE)
    body_html = absolutize_urls(body_html, page_path, site_url)

    canonical = site_url.rstrip("/") + "/" + page_path.relative_to(ROOT).as_posix()
    slug = page_path.stem
    return {
        "slug": slug,
        "title": title,
        "subtitle": subtitle,
        "meta": meta,
        "body_html": body_html,
        "canonical": canonical,
        "source_path": page_path.relative_to(ROOT).as_posix(),
    }


def render_ready_html(article: dict) -> str:
    subtitle_block = (
        f'<p class="subtitle">{html.escape(article["subtitle"])}</p>' if article["subtitle"] else ""
    )
    meta_block = f'<p class="meta">{html.escape(article["meta"])}</p>' if article["meta"] else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(article["title"])} — Substack Ready</title>
  <style>
    body {{ font-family: Georgia, 'Times New Roman', serif; margin: 0; background: #f6f6f2; color: #1c2e22; }}
    .wrap {{ max-width: 860px; margin: 32px auto; background: #fff; padding: 32px; border: 1px solid #ddd; border-radius: 8px; }}
    .kicker {{ font-size: 12px; letter-spacing: 2px; text-transform: uppercase; color: #666; margin: 0 0 12px; }}
    h1 {{ font-size: 42px; line-height: 1.15; margin: 0 0 16px; }}
    .subtitle {{ font-size: 20px; line-height: 1.6; color: #444; margin: 0 0 12px; }}
    .meta {{ font-size: 13px; color: #666; margin: 0 0 24px; }}
    .instructions {{ background: #f0ece0; border: 1px solid #ddd; padding: 14px 16px; border-radius: 6px; font-size: 14px; line-height: 1.6; margin: 0 0 24px; }}
    .copy-area {{ border-top: 1px solid #ddd; padding-top: 24px; }}
    .copy-area img {{ max-width: 100%; height: auto; }}
    .copy-area figure {{ margin: 24px 0; }}
    .copy-area figcaption {{ font-size: 13px; color: #666; line-height: 1.5; margin-top: 8px; }}
    .copy-area p, .copy-area li {{ font-size: 18px; line-height: 1.8; }}
    .copy-area h2, .copy-area h3 {{ line-height: 1.3; margin-top: 1.6em; }}
    .copy-area a {{ color: #1c2e22; }}
    .source-note {{ margin-top: 32px; font-size: 13px; color: #666; border-top: 1px solid #ddd; padding-top: 16px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <p class="kicker">Substack-ready copy</p>
    <h1>{html.escape(article["title"])}</h1>
    {subtitle_block}
    {meta_block}
    <div class="instructions">
      <strong>How to use:</strong> Open this file in a browser, select the content below the line (from the article body down), copy, and paste into Substack's post editor. Images use absolute URLs from the TIMPS site. Review formatting/image captions after paste.
      <br><br><strong>Canonical source:</strong> <a href="{html.escape(article["canonical"])}">{html.escape(article["canonical"])}</a>
    </div>
    <div class="copy-area" id="copy-area">
      {article["body_html"]}
      <p class="source-note">Originally published on <a href="{html.escape(article["canonical"])}">TIMPS PostCards</a>.</p>
    </div>
  </div>
</body>
</html>
"""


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
    parser = argparse.ArgumentParser(description="Prepare TIMPS articles for manual Substack publishing")
    parser.add_argument("files", nargs="*", help="Article HTML files")
    parser.add_argument("--all", action="store_true", help="Prepare all articles/article-*.html")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output directory")
    parser.add_argument("--site-url", default=os.environ.get("SITE_URL", DEFAULT_SITE_URL), help="Base site URL")
    args = parser.parse_args()

    if not args.all and not args.files:
        parser.error("Provide article files or --all")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        article_paths = discover_articles(args.all, args.files)
    except FileNotFoundError as e:
        print(f"Error: file not found: {e}")
        return 1

    prepared = []
    for page_path in article_paths:
        rel = page_path.relative_to(ROOT).as_posix()
        try:
            article = extract_article(page_path, args.site_url)
        except Exception as e:
            print(f"[FAIL] {rel}: {e}")
            continue
        out_file = out_dir / f"{article['slug']}.html"
        out_file.write_text(render_ready_html(article), encoding="utf-8")
        prepared.append(article)
        print(f"[OK] {rel} -> {out_file.relative_to(ROOT)}")

    index_items = "\n".join(
        f'<li><a href="{html.escape(a["slug"] + ".html")}">{html.escape(a["title"])}</a><br><small>{html.escape(a["meta"])}</small></li>'
        for a in prepared
    )
    index_html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Substack Ready Articles</title>
<style>body{{font-family:Georgia,serif;max-width:900px;margin:32px auto;padding:0 16px;line-height:1.6}} li{{margin:0 0 16px}}</style>
</head><body>
<h1>Substack-ready articles</h1>
<p>Generated from <code>articles/article-*.html</code>. Open any file, copy the article content, and paste into Substack.</p>
<ol>{index_items}</ol>
</body></html>
"""
    (out_dir / "index.html").write_text(index_html, encoding="utf-8")
    print(f"\nPrepared {len(prepared)} article(s) in {out_dir.relative_to(ROOT)}")
    print(f"Index: {(out_dir / 'index.html').relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
