# KhabarKaro — Master Handoff (updated 17 Dec 2026)

> Is file ko har update ke baad update karna hai. Copies: Google Drive "My Drive/02_Ecommerce_and_Blogs/KhabarKaro Blogs", Claude Project folder `khabarkaro/`, repo root `HANDOFF.md`.

## Basics
- Live: https://khabarkaro.superdealsind.com (GitHub Pages, custom subdomain on Hostinger domain superdealsind.com)
- Repo: github.com/jadavjay18/khabarkaro (branch main)
- Telegram: @Khabar_Karo (own bot, auto-share of new posts)
- Contact: support@superdealsind.com
- Owner: Jay (Super Deals India). Language: Hinglish. Fully automatic publishing.
- GA4: G-4MVPNS6DB2 (account a416708365, property p567468847). Search Console: URL-prefix property https://khabarkaro.superdealsind.com/

## Jay's rules (must follow)
- Amazon product cards: NO prices.
- Super Deals India promos use original SDI logo/theme.
- World section must not be dominated by death/war news; tragedy posts max 1/day, need 5+ sources, headline card only (no photo).
- Keep Amazon Associates statement on product posts + Disclaimer page (footer disclosure removed on Jay's request).
- Never paste tokens in chat; Jay adds secrets himself. Account creation / accepting terms = Jay.
- Celebrity/politician photos: only legal sources (Wikimedia Commons CC/PD, PIB/govt press, official press kits, embedded Instagram/X posts). No screenshots from Instagram / random internet images (DMCA, Google, Associates risk).
- Replies to Jay: short, Hinglish, low credit usage.

## Folder map (repo)
- `automation/run.py` — main flow: due-check, collect, cluster, dedupe, write (Gemini), products, images, backfills, Telegram notify state
- `automation/collect.py` — RSS fetch + clustering; `automation/feeds.json` — feed list
- `automation/images.py` — person: Commons -> Openverse; topic: Unsplash -> Pexels -> Openverse (no category fallback for news; only how-to guides use 'online shopping' fallback); strict match; never reuses a photo already on the site; RATE_LIMITED flag
- `automation/products.py` — Amazon cards (clean_title, no price); `writer.py` Gemini; `safety.py`
- `site_builder/build.py` — static build, sitemap, news-sitemap, JSON-LD, pagination; `cards.py` headline cards + brand PNGs
- `site_builder/templates/` — base, index, post, category, search, page, _macros
- `assets/` — style.css, logo.svg (light), logo-dark.svg, favicon.svg (bubble icon), logo.png 600x60, og-default.png, apple-touch-icon.png (designed from Jay's logo, 18 Dec)
- `content/posts/*.json` — posts; `content/pages/` — about, contact, disclaimer, privacy-policy
- `config.json` — site config, 9 categories (india, world, tech, business, sports, entertainment, auto, viral, guides), posting_hours_ist [7, 23]
- `.github/workflows/publish.yml` — cron 41 * * * *, workflow_dispatch (force), push; jobs build -> deploy -> notify; cache for .card-cache/.font-cache; checkout@v5, setup-python@v6, upload-pages-artifact@v4

## How it runs
- cron-job.org job 8959570 every 30 min (force=false) + GitHub cron hourly. PAT "khabarkaro-timer" EXPIRES 26 Nov 2027 — renew.
- Post due only IST 7–23, min 2h gap. Not-due runs exit before backfills.
- Push runs: only build+deploy (no automation, no photo backfill). Backfills need a due timed run or manual "Run workflow" (force checked).
- Secrets: GEMINI_API_KEY, UNSPLASH_ACCESS_KEY, PEXELS_API_KEY (not set yet), AMAZON_CLIENT_ID/SECRET, Telegram bot token/chat.
- Unsplash free = 50 req/hour; on limit, run stops image work and retries next run (partial photos saved).

## Post types
- news / explainer / guide ("Best X in India", 5 products) — Gemini, has `generated_by`
- evergreen — hand-written Hinglish Q&A guides (category guides): sections with image_query, key_points, faq, why_it_matters, optional product_keywords. 11 live:
  fake discount, online shopping savings, original product on Amazon, Amazon Associates, deal channels (9 Dec);
  No Cost EMI, bank offer vs cashback, return/refund, online fraud, price history, earbuds tips (12 Dec)

## Done (timeline)
- Step 1 technical SEO: robots, sitemap.xml (lastmod), news-sitemap (excl. evergreen), Article/NewsArticle @graph + FAQPage + BreadcrumbList, dateModified
- Step 2 long-form formats (explainer, guide, evergreen)
- Step 3 trust: About (editorial policy, AI disclosure, corrections, affiliate disclosure), Disclaimer, Privacy, Contact
- Images: Commons + Unsplash + category fallback; tragedy = card only
- 12 Dec: GA4 click tracking (amazon_click, sdi_join[whatsapp/telegram/website], article_share[whatsapp/copy_link]) with post_slug/category/placement; homepage shows all categories (Guides first); Popular Guides sidebar box; WebSite+Organization schema, publisher.logo; logo.svg/favicon.svg + logo.png/og-default.png/apple-touch-icon.png; default og:image; copy-link button; fetchpriority on lead image; search page thumbs+summary; mobile header fix; Amazon title clean cut; stricter photo match (description first, 2-word match); RSS fixes (CarToq, Gaadiwaadi, The Better India in; HT Auto, News18 Auto, India Today Viral, Good News Network out); workflow cache + action updates
- 12 Dec (2): 6 evergreen guides; TOC "Is article mein" (3+ sections); category pagination 24/page (/page/N/, canonical, sitemap); follow-up dedupe (48h, 3+ shared words, 45% overlap); posting till 11 PM; evergreen hero photo backfill; partial-photo save on rate limit
- Search Console: sitemap resubmitted; 5 guides Request-Indexed (9–10 Dec); Breadcrumbs 4 valid/0 invalid
- 13 Dec: master handoff in 3 places (Drive, Project, repo)
- 17 Dec: GA4 `sdi_join` marked as key event (amazon_click not seen yet); images: no repeats (used-photo check), lighter images (Unsplash 960px auto WebP, 480px thumbs, card thumbs WebP, width/height + lazy/async), Openverse added as free CC source (people + topics); auction news: auction/nilami/IPL-auction stories go first after breaking news (collect.is_auction); Google News RSS NOT used (its terms: personal non-commercial only); 2 auction guides (bank e-auction property, IPL auction basics); first auction news post (Siddharth Joon, LSG ₹19.75 cr); Instagram/X embeds: posts embedded in source news articles (usually official team/player posts) are shown as official embeds ("Social media par" section), not for sensitive/tragedy posts; privacy page mentions Instagram/X cookies

## Status (latest check 17 Dec, GA4 last 7 days)
- 12 active users (+300%), 218 views (+199%), 462 events; sessions: 19 direct, 14 organic; Guides category page 38 views, fake-discount guide 14 views
- New users: India 7, France 2, Poland 2; key events 0 so far (sdi_join now a key event)
- Search Console (11–12 Dec): 49 indexed / 8 "Crawled – currently not indexed"

## Pending tasks
Images:
- DONE 17 Dec: faster loading, no repeats, Openverse source
- DONE 17 Dec: Openverse API app registered (email jadavjay321@gmail.com, verified); secrets OPENVERSE_CLIENT_ID/OPENVERSE_CLIENT_SECRET added; workflow env updated
- Pexels not active (skip for now)
- 17 Dec night: Request Indexing done for 6 guides (No Cost EMI, bank offer, fraud, price history, bank e-auction, IPL auction); return/refund + earbuds already indexed. Search Console: 113 indexed / 27 not indexed
- 30 Dec (33): Instagram @khabarkaronews converted to Business (News & media website), linked to FB Page KhabarKaro News. FB Page: bio, website, email khabarkaro.news@gmail.com (Jay wants this mail on socials, not support@), IG+YouTube links. Pending: IG website link + contact email (mobile app only, Jay), FB cover photo, auto-posting (Meta Graph + YouTube API tokens).
- 30 Dec (32): Socials live — Instagram @khabarkaronews, Facebook Page facebook.com/KhabarkaroNews, YouTube @KhabarKaroNews. Added to config.social (footer links + Organization sameAs). superdealsind.com footer already links to KhabarKaro (followable). Next: auto-posting to these (needs Meta/YouTube API tokens added by Jay as secrets).
- 28 Dec (31): BIG BUG — Wikimedia now serves only standard thumb widths (250/330/500/960/1280/1920); our 480px card thumbs and 800px section photos were BROKEN ('?' icon) for every Commons thumb photo. sized() now snaps to the next allowed width. Yung DSA: no free photo of him exists -> Bigg Boss host Salman Khan (press meet, CC BY 3.0) instead of the trophy photo with other contestants (misleading).
- 28 Dec (30): Jay found 4 bad photos: broken Bigg Boss image (404 file), wrong IFFI-directors photo on Nana Patekar/Eetha post, no photo on Ajith Kumar and Beirut airport protest. Fixed by hand from Commons (Salman with Bigg Boss winners, Nana Patekar IFFI 2017, Ajith Kumar CC0, Beirut airport). System: tragedy check now title+summary only (Beirut post was blocked by 'air strikes' in a key point); new check_broken_images() each run (HEAD 40 newest photos, 404/410 -> removed and re-searched).
- 28 Dec (29): Amazon product cards: photo and product name are now links too (same affiliate URL, rel sponsored), not only the button.
- 28 Dec (28): Portrait photos (e.g. actor Imran Khan 330x470) were zoom-cropped in the 16:9 hero (only forehead visible). focal.py now stores width/height ratio (#ratio in cache); ratio <1.2 -> post-img 'tall' class: whole photo shown (object-fit contain) on dark background. Actor Imran Khan photo set by hand on both Adhure Hum Adhure Tum posts (Commons CC BY 3.0, Bollywood Hungama).
- 28 Dec (27): New 'Best X' buying guides were landing in Viral (topic list category). Now every guide/evergreen post is forced to category guides (_record + publish_guide); old ones moved (URLs same).
- 28 Dec (26): WRONG PERSON PHOTO — Adhure Hum Adhure Tum (actor Imran Khan) posts showed Pakistan politician Imran Khan. Fix: AI photo check now gets photo_context() = title + category + summary and is told to reject namesakes from another field; Gemini subject prompts ask for disambiguated Wikipedia titles ('Imran Khan (actor)'). Both posts' photos removed and re-queued with subject 'Imran Khan (actor)'.
- 28 Dec (25): TYPO in headline ('roone' instead of 'rokne', AI chip war post) — fixed. New proofread(): one cheap Gemini spell-check of title/summary/key points/headings on every new post; backfill_proofread() checks 12 older posts per run once (flag proofread). Slugs/URLs never change. Writer rule G2: spelling care.
- 27 Dec (24): KhabarKaro Gmail IDs created by Jay — khabarkaro.news@gmail.com (main: use for all social accounts: Instagram, Facebook Page, X, Pinterest, YouTube) and khabarkarodesk@gmail.com (backup / recovery email). Social handles to aim for: @khabarkaro (fallback @khabarkaro.in / @khabarkarohq). Once created, add links to config.social so they go into Organization sameAs.
- 26 Dec (23): SEO — (a) internal links: every post gets a 'Ye bhi padhein' box with 1-2 related posts inside the body after section 2, and the 'Aur Padho' widget now ranks by shared title words + category (build.py); (b) unique meta description per category (CAT_DESC in build.py); (c) post meta descriptions cut to ≤155 chars (meta_desc). Stats 26 Dec: GSC 28d 25 clicks / 142 impressions / avg pos 11.5, 53 pages with impressions (was 38); indexed 172 (was 113 on 14 Dec), crawled-not-indexed 25, discovered 10, noindex 2 (redirect stubs, expected); GA4 19-26 Dec 33 sessions, 28 organic (85%).
- 26 Dec (22): Tried respectful photos on sad stories, then REVERTED the same day — Jay: real death/tragedy posts SHOULD skip the photo (headline card); what matters is that only REAL tragedies are detected (core_text fix below stays).
- 26 Dec (21): TRAGEDY CHECK was reading the WHOLE post, so a passing 'war'/'blast'/'death' in any paragraph made normal news headline-card-only (petrol price cut, Jake Paul fight, AI chip war, Kunal Kamra 'victim card', Finland missile). Now core_text() = title + summary + key points only (run.py, 4 places); 'war' ignores chip war / war of words / war drama/film/movie / format war; 'victim card' ignored. 36 posts re-queued for photos. Status 23-26 Dec: 191 runs ok, 1 failed (git rebase clash after a Gemini timeout, next run fine); ~7 posts/day; photos 168/218.
- 22 Dec (20): EVERY POST GETS A PHOTO (except tragedy) — like news sites: writer returns photo_subjects (2-3 exact Wikipedia titles, specific -> broad; LAST = place/institution where it happened). find_photo walks them (Wikipedia lead -> Commons -> Openverse), then people in headline, then stock (NASA/Unsplash/Pexels/Pixabay/Openverse/Commons), then LAST RESORT the broad place/institution photo. Vision now accepts company/app/organisation logo, office or product when the story is about it, and city/country/institution as last resort. Older no-photo posts: backfill asks Gemini once for photo_subjects (max 15/run). Vision budget 90/run, 8 per photo. 26 no-photo posts re-queued.
- 22 Dec (19): BUG — a vision check that FAILED to run (timeout/download error) counted as a pass; 'Liberty Bell and Meta-Document' Flickr photo got on the Meta-summons post. Now a failed check = reject. One-word subjects ('Meta') no longer go to Openverse; writer asks for exact Wikipedia title ('Meta Platforms'). Meta post photo removed and re-queued.
- 22 Dec (18): WRITING STYLE (Jay rated writing; rating 6/10 — too formal/templated) — writer.py now has a 'LIKHNE KA ANDAAZ' block in news/explainer RULES, GUIDE_SYSTEM and HOWTO_SYSTEM: hook in first 1-2 lines, bol-chaal Hinglish (no sarkari words list), 1-3 sentence paragraphs, numbers/examples, BULLET LISTS allowed (paragraph lines starting '- ' render as <ul class=blist> via para_html() in build.py), one-idea headlines, no filler, end on a takeaway. why_it_matters renders as 'Aap par kya asar?' box (bullets) on news; guides/how-tos get a 'verdict' (Seedha Faisla box) + an 'Aam galtiyan' bullet section.
- 22 Dec (17): MORE PHOTO SOURCES — (a) NASA Image Library (public domain, no key) for space/science queries (_nasa); (b) Pixabay (_pixabay; free commercial use, no attribution needed, but NO permanent hotlinking -> photo saved to content/posts/img/pixabay-<id>.jpg, served at /img/, build copies the folder). Pixabay LIVE 22 Dec: secret PIXABAY_API_KEY added by Jay, env line added in publish.yml (commit 7b7e04a). Gemini image models checked: 429 quota on free plan (needs billing) — AI illustration fallback NOT built.
- 22 Dec (16): PHOTOS — new source _wiki_lead(): main photo of the subject's English Wikipedia article, used only if the file is on Wikimedia Commons with a free licence (tested: Ishan Kishan CC BY, Sonia Gandhi GODL, Gadi Eisenkot CC BY, US Capitol CC BY-SA). Order: PIB -> Wikipedia lead -> Commons -> Openverse for photo_subject, then people named in the headline (now even when a subject is set; AI check guards the right person), then Unsplash/Pexels/Openverse/Commons topic. Writer: photo_subject = main named PERSON first. Vision prompt: event's institution/venue and players/stadium for sports are OK. All no-photo non-tragedy posts re-queued. Coverage before: world 6/24, entertainment 6/19, india 13/24.
- 20 Dec (15): ERROR FIXES — notify.py retries Telegram 4x (a 'connection reset' failed run 50622297358); writer: if all Gemini models 503/timeout, waits 45s and tries one more round; Devanagari drafts are auto-rewritten in Roman Hinglish (_fix_script) instead of rejected; safety 'war' no longer matches tug-of-war / star war / cold war / war room (gold-price explainer had lost its photo). Posts wrongly treated as tragedy get a photo retry.
- 19 Dec (14): AUDIT FIXES — (a) SAME-STORY CHECK: before writing, Gemini compares the story with our last 72h posts; if same event -> no new post, an 'Update' (Hinglish, only new facts) is appended to the old post (post['updates'], 'updated' date) — same_story_update() in run.py. (b) Merged duplicates via static redirect stubs (post field redirect_to; noindex + canonical + meta refresh; not in sitemap/feed/search): Sonia Gandhi 1840->1606 (with update), Mike Waltz 5 Dec->6 Dec, Azure outage 2201->0933 explainer, Ramayana Day-23 -> overseas-south-india (now Entertainment). (c) FIXED my bug: 'Best X' roundups showed the NEXT product's photo under each heading — now each product section shows its own product (_product_for_heading), intro section none. (d) All 'Best X' guides moved to category guides (URLs same). (e) Affiliate disclosure stays at the BOTTOM only (Jay's choice, 19 Dec — top line removed); rel=sponsored on Amazon photo captions. (f) Mobile: header no longer sticky below 960px. (g) Unsplash/Pexels hero photos 1200px (Discover); Commons still 960.
- 19 Dec (13): Semrush blockers fixed — <title> kept ≤60 chars (seo_title() in build.py: site name only if it fits, else cut at a word); About/Contact/Disclaimer/Privacy/Search now have unique meta descriptions; Amazon product images get width/height 500x500 (real ratio); dead Flickr photo (6970224347) removed from Google-search-sign-in post.
- 19 Dec (12): NEW Amazon tracking ID khabarkaro-21 (created in Associates Central via Jay's Chrome) — replaced jadavjay0f-21 in config.json and all post product links, so blog clicks/orders show separately in Associates reports.
- 19 Dec (11): SMART CROP — site_builder/focal.py finds faces with OpenCV YuNet (model site_builder/face_yunet.onnx) and sets CSS object-position so heads/subject stay in frame on cards, hero and section photos (photo itself unchanged; cache .card-cache/focal.json, 150 new photos/build). Amazon product photos: cards show the whole product on white (prod-thumb, object-fit contain) — Amazon images must not be altered, only resized. requirements: opencv-python-headless<5.
- 18 Dec (10b): NOTE: cron-job.org timer dispatches with force=false and its pending run CANCELS a pending forced run (concurrency) — if a forced run shows '!' after ~20s, trigger it again. Photo backfill: 60 AI checks/run, so missing photos fill gradually over the next runs (newest posts first).
- 18 Dec (10): PIB blocks GitHub servers (HTTP 403) — PIB source can't work from Actions; left in code (harmless). Vision prompt: named person OK with others in photo; Indian institutions by default (US Supreme Court photo on Indian SC story was wrong). backfill_images now does posts WITHOUT photo first (newest first) before re-auditing old ones.
- 18 Dec (9): WORLD section: 15 old posts had no photo (sensitive + no photo_subject) — subjects set by hand (Zelenskyy, Putin, Xi, Comey, Al Faisaliah Tower, Farakka Barrage, US Capitol...); tragedy posts still headline card. PIB feed is Hindi -> Gemini now picks the matching release (max 8 asks/run). Amazon guide photos confirmed live on 9 guides.
- 18 Dec (8): PRODUCT GUIDES now use real Amazon product photos (Creators API, hotlinked from Amazon, each photo links to its product with affiliate tag, shown whole on white) for hero + every section — amazon_guide_photos() in run.py, once per guide (flag amazon_photos). NEWS: new PIB source — matches the headline to today's PIB press release (RSS) and uses its official photo (credit 'PIB, Government of India'), AI-checked; tried before Commons/stock (pib_photo() in images.py)
- 18 Dec (7b): first AI-check run: 47 checks, works (Gemini vision); several old wrong photos replaced, prompt loosened slightly so related place/product/setting photos pass. Official govt photos come via Commons GODL-India (PMO, MEA, VP Secretariat); official X/Instagram posts via embeds
- 18 Dec (7): AI PHOTO CHECK — every candidate photo is shown to Gemini vision (config automation.vision_models) with the headline/section; only 'match' photos are used (max 5 candidates per photo, 60 checks per run). When the check is on, text matching is loosened to one key word (AI decides); if the check stops mid-way, loosely matched photos are rejected. Existing photos on news + guides (hero and sections) are re-checked once (vision_checked) and wrong ones replaced. Commons is also searched for object queries (e.g. 'mixer grinder')
- 18 Dec (6): REAL SUBJECT PHOTOS — Gemini now returns photo_subject (place/building/org/animal/public figure); find_photo tries Wikimedia Commons (25 results, licence metadata filter, CC/PD/GODL-India) then Openverse (blocks cartoons/caricatures/wallpaper sites) BEFORE stock photos; no guessing other names from title when subject set; sensitive (non-tragedy) stories get only named-subject photos. 29 of the 33 cleaned posts re-filled with real photos (Modi, Parliament, BSE, Supreme Court, Tirumala, cheetah, Prague...). Commons misses are logged ('no free Commons photo for ...')
- 18 Dec (5): IMAGE MISMATCH FIX — category fallback photo (e.g. 'india city street', 'business finance office') removed for news/explainer/product guides; if no matching photo, headline card stays. 33 old posts with clearly wrong photos cleaned (image_removed: mismatch). Rule: wrong photo is worse than no photo
- 18 Dec (4): favicon/app icons now made from Jay's own icon PNG (favicon.ico 16/32/48, icon-192/512, apple-touch, site.webmanifest); SVG favicon link removed so Google picks the PNG/ICO. Google results still showed old 'KK' icon and site name 'superdealsind.com' (cache) — homepage re-index requested
- 18 Dec (3): Semrush free SEO check = 26/100 (on-page 45%, technical 60%, off-page 0%, social 0%; performance 99, LCP 0.8s, INP 0.86s, mobile 1/3). Fixed: homepage H1 (sr-only), title 55 chars, meta description 118 chars, image alt texts, &#x27; entity cleanup in titles, footer social links from config.social (Instagram/Facebook/YouTube/X/LinkedIn URLs still empty — need Jay). Not changed: lang hi-Latn (valid; tool flags it), hreflang (not needed). Spam nofollow .xyz backlinks point to superdealsind.com (ignore)
- 18 Dec (2): daily auto how-to guide — automation/howto_topics.json (60 topics), 1 per 24h between 8-21 IST (config howto_every_hours), state/howto_done.json; type evergreen + generated_by; photos/cards via backfill. IndexNow: key in config indexnow_key, key file at site root, notify.py pings api.indexnow.org with new post URLs after deploy. Bing Webmaster: khabarkaro added (meta tag msvalidate.01 in base.html, verified), sitemap.xml submitted (Bing account login via Google superrdealsindia@gmail.com; superdealsind.com also there). Google Publisher Center: publication 'KhabarKaro' (India, Hindi) created under superrdealsindia@gmail.com — ownership check said failed even though GSC shows verified owner; retry 'Check verification' later. Note: since Mar 2025 Google News builds publication pages automatically
- 18 Dec: favicon.ico (16/32/48) at site root + icon-192/512 PNG (Google results icon, Safari tab); WebSite/Org alternateName "Khabar Karo"; homepage re-index requested. Search Console 3 months: 6 clicks, 51 impressions, avg pos 12.9, 33 pages with impressions
- 18 Dec: new brand logo (Jay's speech-bubble + newspaper design, orange #FD6A0C) — header/footer icon, favicon, share image, schema logo; SVGs in Drive folder
- 17 Dec: 8 more evergreen guides (coupon code, big sale checklist, smartwatch, power bank, exchange offer, UPI galtiyan, shopping membership, sarkari e-auction MSTC) — total 21 evergreen guides
- Later: AI-generated images for generic/guide topics; PIB/govt press photos
- Image rule: credit alone is not enough — only free licences (Commons/Openverse CC, Unsplash, Pexels, PIB) or official embeds; never news-site/BCCI/agency photos or Instagram screenshots
Other:
- GA4: star amazon_click as key event once it appears in Recent events
- Jay: create Pexels API key -> GitHub secret PEXELS_API_KEY
- Jay: link Search Console to GA4; add site + t.me/Khabar_Karo to Amazon Associates; separate Amazon tracking ID; promote @Khabar_Karo
- Request indexing for 6 new guides; re-check Pages report
- Post Quora/Pinterest answers (file: KhabarKaro_Quora_Pinterest_Answers.md) 1–2/day
- Weekly SEO/GA report (optional); watch first Commons person photo
- Skipped for now: Step 4 distribution via SDI channels; superdealsind.com -> KhabarKaro link

## Gotchas
- Gemini daily quota often exhausted; 503/timeouts -> runs 8–10 min.
- Claude sandbox can't open the live site (proxy 403) — use built-in browser.
- Claude can push code via git, but NOT .github/workflows (Jay edits those on GitHub).
- GitHub web editor: Backspace in leading spaces deletes 2 spaces (indent unit) — verify YAML before commit.
