# Making Substack look like the TIMPS site

Two different things, and only one of them can be an exact copy:

1. **The preview files in `substack-ready/`** reuse the real article page, so they
   match the site exactly — fonts, colours, nav, masthead, figures, tables, cards.
2. **The published Substack post** cannot match exactly. Substack sanitises pasted
   HTML, ignores custom CSS, and does not let you upload font files. The closest you
   can get is the theme settings below.

## Site values (source of truth)

| Role | Value |
|---|---|
| Page background | `#EDE8DA` (cream) |
| Primary text / headings | `#1C2E22` (forest) |
| Card background | `#F5F1E6` |
| Accent highlight | `#DCF07A` (lime) |
| Secondary accent | `#E8B4E8` (pink) |
| Logo / kicker | `Special Elite` (typewriter) |
| Headlines / section titles | `TIMPS` custom woff2, weight 900, tight tracking |
| Body, captions, meta | `Newsreader` |

Fonts live in `TIMPS-Family-v2/`. Newsreader and Special Elite load from Google Fonts.

## Substack settings to apply

Open **Dashboard → Website editor → Home** at
`https://sandeepthummala.substack.com/`. Use the **Classic** theme.

**Colors tab**

| Substack field | Set to | Why |
|---|---|---|
| Background | `#EDE8DA` | cream page |
| Accent | `#1C2E22` | forest for links/buttons; lime is too light for text |
| Subscribe | `#DCF07A` | lime button, forest label |
| Header | `#EDE8DA` | keep the top bar cream |
| Footer | `#1C2E22` | forest footer, matches the site endcard |

**Fonts tab** (Classic gives Wordmark, Post titles, Body, Section titles)

| Substack field | Closest option | Site uses |
|---|---|---|
| Wordmark | `Courier Prime` | Special Elite (typewriter) |
| Post titles | `DM Serif Display` or `Instrument Serif` | TIMPS 900 |
| Body | `Spectral` or `Lora` | Newsreader |
| Section titles | same as Post titles | TIMPS 900 |

`Newsreader` and the TIMPS family are not in Substack's list, so those two rows are
the closest approximations, not exact matches.

**Post tab:** set Links to **Underlined** (matches the site's underlined body links)
and turn drop caps off.

## Images

The preview uses live GitHub Pages URLs with a local fallback so it renders before
deploy. Substack's servers cannot use the localhost fallback. Before publishing,
either deploy the images so the `https://sandeeprdy1729.github.io/...` URLs resolve,
or upload the hero and figures directly in the Substack editor:

- `assets/thumbs/article-cellgemma-hero.jpg`
- `assets/thumbs/article-cellgemma-fig5.png`
- `assets/thumbs/article-cellgemma-fig6.png`

## Regenerating previews

```sh
python3 scripts/prepare_for_substack.py --all
```

Each file is a full site-styled copy of `articles/article-*.html` plus a dark
"Substack-ready copy" banner. Open it, copy from the headline down, paste into
Substack, then fix images and captions by hand.
