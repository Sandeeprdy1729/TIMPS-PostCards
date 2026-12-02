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


def render_ready_page(page_path: Path, article: dict, site_url: str, out_dir: Path) -> str:
    """Reuse the real article page so the preview matches the site exactly."""
    content = read_text(page_path)
    title = html.escape(article["title"])
    content = re.sub(
        r"<title>.*?</title>",
        f"<title>{title} — Substack Ready</title>",
        content,
        count=1,
        flags=re.DOTALL,
    )
    content = absolutize_urls(content, page_path, site_url)
    content = add_local_image_fallbacks(content, site_url, out_dir)

    banner = (
        '<div class="ready-banner">'
        "<b>Substack-ready copy</b>"
        "Preview uses the site's fonts and colours. Select from the headline down, copy, "
        "and paste into Substack. Images use absolute URLs with a local fallback."
        f'<span class="sep">·</span><a href="{html.escape(article["canonical"])}">Canonical source</a>'
        "</div>"
    )
    content = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + "\n" + banner, content, count=1)

    extra_css = """<style>
  .ready-banner {
    background: var(--forest);
    color: var(--cream);
    font-family: var(--news);
    font-size: 14px;
    line-height: 1.65;
    padding: 14px 24px;
    text-align: center;
    border-bottom: 3px solid var(--lime);
    position: relative;
    z-index: 200;
  }
  .ready-banner b {
    font-family: var(--mono);
    font-size: 11px;
    letter-spacing: 2px;
    text-transform: uppercase;
    color: var(--lime);
    margin-right: 10px;
  }
  .ready-banner a { color: var(--lime); text-decoration: underline; }
  .ready-banner .sep { opacity: .35; margin: 0 10px; }
  .ready-banner a:hover { opacity: 1; }
  @media (max-width: 700px) {
    .ready-banner { font-size: 13px; padding: 12px 16px; }
  }
</style>
"""
    content = content.replace("</head>", extra_css + "</head>", 1)
    content = content.replace(
        '<article class="article-body"', '<article class="article-body" id="copy-area"', 1
    )
    return content


def add_local_image_fallbacks(content_html: str, site_url: str, out_dir: Path) -> str:
    """Point broken live-site images at the local repo copy when previewing."""
    base = site_url.rstrip("/") + "/"

    def repl_img(m: re.Match) -> str:
        tag = m.group(0)
        if "onerror=" in tag:
            return tag
        src_m = re.search(r'src=(["\'])([^"\']+)\1', tag)
        if not src_m:
            return tag
        src = src_m.group(2)
        if not src.startswith(base):
            return tag
        rel_asset = src[len(base):]
        local = os.path.relpath(ROOT / rel_asset, out_dir).replace(os.sep, "/")
        onerror = f'onerror="this.onerror=null;this.src=\'{local}\'"'
        return tag[:-1].rstrip() + " " + onerror + ">"

    return re.sub(r"<img\b[^>]*>", repl_img, content_html)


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
        out_file.write_text(
            render_ready_page(page_path, article, args.site_url, out_dir), encoding="utf-8"
        )
        prepared.append(article)
        print(f"[OK] {rel} -> {out_file.relative_to(ROOT)}")

    index_items = "\n".join(
        f'<li><a href="{html.escape(a["slug"] + ".html")}">{html.escape(a["title"])}</a><br><small>{html.escape(a["meta"])}</small></li>'
        for a in prepared
    )
    index_html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Substack Ready Articles</title>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:ital,opsz,wght@0,6..72,300..800;1,6..72,300..800&display=swap" rel="stylesheet">
<style>
  :root {{ --cream:#EDE8DA; --forest:#1C2E22; --lime:#DCF07A; --card:#F5F1E6; }}
  * {{ box-sizing:border-box; }}
  body {{ font-family:'Newsreader',Georgia,serif; margin:0; padding:56px 20px; background-color:var(--cream);
         background-image:linear-gradient(rgba(28,46,34,.07) 1px, transparent 1px),linear-gradient(90deg, rgba(28,46,34,.07) 1px, transparent 1px);
         background-size:38px 38px; color:var(--forest); line-height:1.6; }}
  main {{ max-width:860px; margin:0 auto; background:var(--card); border:2.5px solid var(--forest); border-radius:12px; padding:36px 40px; box-shadow:6px 6px 0 rgba(28,46,34,.14); }}
  h1 {{ font-size:40px; line-height:1.1; margin:0 0 12px; letter-spacing:-.5px; }}
  p.lede {{ font-size:18px; margin:0 0 28px; }}
  ol {{ padding-left:22px; }}
  li {{ margin:0 0 18px; font-size:17px; }}
  li a {{ color:var(--forest); font-weight:600; text-decoration:underline; text-underline-offset:2px; }}
  small {{ color:rgba(28,46,34,.65); font-size:13px; }}
  .badge {{ display:inline-block; background:var(--lime); border:2px solid var(--forest); border-radius:100px; padding:5px 12px; font-size:11px; font-weight:700; letter-spacing:2px; text-transform:uppercase; margin-bottom:18px; }}
</style>
</head><body><main>
<span class="badge">Substack-ready</span>
<h1>Substack-ready articles</h1>
<p class="lede">Generated from <code>articles/article-*.html</code>. Each file is a full site-styled preview. Open one, copy from the headline down, and paste into Substack.</p>
<ol>{index_items}</ol>
</main></body></html>
"""
    (out_dir / "index.html").write_text(index_html, encoding="utf-8")
    print(f"\nPrepared {len(prepared)} article(s) in {out_dir.relative_to(ROOT)}")
    print(f"Index: {(out_dir / 'index.html').relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
