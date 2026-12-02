# TIMPS PostCards — Agent Notes

## Newsletter / Publishing

- **Subscribe flow:** `index.html` subscribe form redirects to Substack: `https://sandeepthummala.substack.com/subscribe` (email prefilled via query param). Config: `window.SUBSTACK_PUBLICATION_URL` (default in `vercel-build.sh` / `config.example.js`).
- **Substack publishing is manual (official path).** Substack has no official public write API for posts; do not rely on unofficial session-cookie automation for CI unless explicitly requested and risk-accepted.
- **Prepare articles for Substack copy/paste:** run `python3 scripts/prepare_for_substack.py --all` (or pass specific `articles/article-*.html` files). Output goes to `substack-ready/` (gitignored) with one file per article plus `substack-ready/index.html`. Each file reuses the full article page so it matches the site exactly (fonts, colours, nav, masthead, figures, cards), adds a "Substack-ready copy" banner, and makes image/URL paths absolute with a local fallback. See `SUBSTACK-THEME.md` for the matching Substack theme settings (Substack cannot accept the custom TIMPS font or custom CSS).
- **Beehiiv scripts present (legacy/optional):** `scripts/publish_to_beehiiv.py` and `.github/workflows/publish-beehiiv.yml` were wired earlier; they require `BEEHIVE_ID` and `BEEHIIV_API_KEY`. Only use if the project switches back to Beehiiv API publishing.

## Deep Dives

- Deep dives live in `articles/article-<slug>.html`; hub is `articles.html`; homepage shows only the most recent deep dive card.
- Default structure from Dec 2026: 3–5 plain-language sections, no required TIMPS verdict, no What/When/Why summary box, plus 1–3 supporting figures beyond the hero. Reference: `articles/article-cellgemma.html`.
- After publishing a deep dive, regenerate prepared Substack files when needed: `python3 scripts/prepare_for_substack.py --all`.
- Follow `.opencode/skills/deep-dive-article/SKILL.md` for the full deep-dive creation pipeline.
