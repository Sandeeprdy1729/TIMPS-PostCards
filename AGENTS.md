# TIMPS PostCards — Agent Notes

## Newsletter / Publishing

- **Subscribe flow:** `index.html` subscribe form redirects to Substack: `https://sandeepthummala.substack.com/subscribe` (email prefilled via query param). Config: `window.SUBSTACK_PUBLICATION_URL` (default in `vercel-build.sh` / `config.example.js`).
- **Substack publishing is manual (official path).** Substack has no official public write API for posts; do not rely on unofficial session-cookie automation for CI unless explicitly requested and risk-accepted.
- **Prepare articles for Substack copy/paste:** run `python3 scripts/prepare_for_substack.py --all` (or pass specific `articles/article-*.html` files). Output goes to `substack-ready/` (gitignored) with one clean HTML file per article and `substack-ready/index.html`. Each file has absolute URLs, site endcard/nav removed, and is ready to copy into the Substack editor.
- **Beehiiv scripts present (legacy/optional):** `scripts/publish_to_beehiiv.py` and `.github/workflows/publish-beehiiv.yml` were wired earlier; they require `BEEHIVE_ID` and `BEEHIIV_API_KEY`. Only use if the project switches back to Beehiiv API publishing.

## Deep Dives

- Deep dives live in `articles/article-<slug>.html`; hub is `articles.html`; homepage shows only the most recent deep dive card.
- After publishing a deep dive, regenerate prepared Substack files when needed: `python3 scripts/prepare_for_substack.py --all`.
- Follow `.opencode/skills/deep-dive-article/SKILL.md` for the full deep-dive creation pipeline.
