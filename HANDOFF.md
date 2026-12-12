# KhabarKaro — Complete Handoff (as of 12 Dec 2026)

Live: https://khabarkaro.superdealsind.com  |  Repo: jadavjay18/khabarkaro (GitHub Pages)  |  Telegram: @Khabar_Karo
Owner: Jay (Super Deals India). Language: Hinglish. Amazon cards: NO prices.

## What it is
Fully automated Hinglish trending-news blog. Gemini writes posts; Amazon product cards; Unsplash/Pexels/Wikimedia Commons photos; auto-share to Telegram.

## Folder map
- `automation/` — run.py (main flow, backfills, due-check), images.py (Unsplash/Pexels/Commons/category fallback), other helpers
- `site_builder/` — build.py (static site, sitemap, news-sitemap, JSON-LD), templates/
- `content/posts/*.json` — all posts (news/explainer/guide + hand-written "evergreen" guides)
- `content/pages/` — about, contact, disclaimer, privacy-policy
- `config.json` — site settings, 9 categories (incl. Guides)
- `.github/workflows/publish.yml` — cron + manual + push; jobs build -> deploy -> notify
- `assets/`, `requirements.txt`

## How it runs
- cron-job.org job 8959570 triggers workflow every 30 min (force=false). Its GitHub PAT "khabarkaro-timer" EXPIRES 26 Nov 2027 — renew.
- Post is due only in IST 7-22 with min 2h gap (posts with `generated_by`).
- Push-triggered runs only rebuild/deploy; they do NOT run automation/commit. Backfills (photos, cards) need a manual run: Actions > Run workflow > force checked.
- Secrets needed in repo: Gemini key, Telegram bot token/chat, Amazon tag, Unsplash/Pexels keys (set by Jay in GitHub secrets; none included here).

## Features done
1. Technical SEO: robots meta, sitemap.xml (lastmod), news-sitemap (excl. evergreen), NewsArticle/Article JSON-LD @graph with FAQPage + BreadcrumbList, GA4 G-4MVPNS6DB2.
2. Long-form formats: explainer, guide ("Best X in India"), evergreen Q&A guides (5 live) with per-section photos, FAQ, why-it-matters.
3. Trust: About page (editorial policy, AI disclosure, corrections, affiliate disclosure), Disclaimer, Privacy, Contact.
4. Images: 3 layers — person photos from Wikimedia Commons (CC BY/CC BY-SA/CC0/PD, with credit) -> Unsplash/Pexels relatable photo -> category fallback photo. Tragedy/sensitive posts: headline card only.
5. Search Console: sitemap submitted; 5 guide URLs Request-Indexed. GA4 live.

## Status (11-12 Dec 2026)
Search Console: 49 indexed / 8 "Crawled - not indexed". 7 days: 4 clicks, 13 impressions, avg pos 9.6. GA4: ~3 users/7d, 9 organic sessions, 0 key events.

## Pending / ideas
- GA4 click tracking for Amazon links + WhatsApp/Telegram buttons (not built yet)
- Link Search Console to GA4; add site + t.me/Khabar_Karo to Amazon Associates; separate Amazon tracking ID
- Re-check Pages report 24-48h after indexing requests
- Retry sections that missed photos (Unsplash 50/hr rate limit; posts marked image_checked/fallback_checked)
- More evergreen guides; Quora/Pinterest answers; backlinks (own profiles, Medium/LinkedIn, directories, guest posts)
- Skipped by Jay for now: Step 4 distribution via SDI channels; superdealsind.com -> KhabarKaro link
- Update Node 20 GitHub actions; optional posting window to 11 PM; KhabarKaro logo as editable SVG

## Notes / gotchas
- Gemini daily quota often exhausted; 503/timeouts make runs 8-10 min.
- Direct git push was blocked in the Claude sandbox; pushes were done via GitHub MCP push_files (can't edit .github/workflows that way).
- Never paste tokens in chat; add them as GitHub secrets yourself.
