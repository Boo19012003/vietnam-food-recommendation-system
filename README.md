# FoodMatch 3.0 — consumer-facing food discovery

Single Vercel repository. Vanilla HTML/CSS/JS frontend, Node.js 22 serverless backend, BM25 + rule-based Vietnamese aspects. No database, API key, external npm dependency, Python, GPU, or model training.

## Deploy

1. Upload the contents of this folder to a GitHub repository.
2. Import it into Vercel. Root directory `./`, Framework Preset `Other`. Configuration in `vercel.json`: `npm run build`, output `dist`, Node.js 22 (package.json), `npm install --ignore-scripts`. API routes at root `api/` are deployed as Node.js functions alongside the static frontend. Collector maxDuration 60 seconds.
3. Deploy. No environment variable required for OpenStreetMap. Open the website. The app automatically restores an authorized saved session, uses a nonempty build snapshot, or collects real OSM locations in central TP.HCM. Select another area to load it; **Cập nhật khu vực** retries collection. The default build intentionally has an empty snapshot, so deployment does not depend on external data availability.
4. OPTIONAL: only after verifying rights to reuse and display the third-party historical customer reviews, set `DATA_REUSE_CONFIRMED=1` in Vercel Environment Variables and redeploy. This enables both historical review sources in the website. The flag is not a license or an API credential.
5. OPTIONAL: also set `BUILD_REVIEW_SNAPSHOT=1` to automatically download a historical snapshot during deployment. Both flags are required for this mode; it intentionally fails if no usable historical reviews are found. Runtime collection works without snapshot mode.

## Local development (Windows / WSL / Linux)

Node.js 22 required. From repository root:

```bash
npm install --ignore-scripts
npm test
npm run dev
```

Open http://localhost:8000. Local server routes `/api/collect` and `/api/health` to the same handlers used by Vercel. For authorized historical import in WSL/Linux: `DATA_REUSE_CONFIRMED=1 npm run dev`. For a build snapshot: `DATA_REUSE_CONFIRMED=1 BUILD_REVIEW_SNAPSHOT=1 npm run dev`. `npm run build:snapshot` is a shell convenience for Unix/WSL, not required on Vercel.

## Real data sources and limits

| Source | Method | What is available |
|---|---|---|
| OpenStreetMap | Overpass API, one fixed 3 km area per request | Names, coordinates, mapped category, optional address/opening hours/cuisine. No customer reviews. |
| ShopeeFood | Public historical repository `baothaihuynh/Crawl_Data_from_ShopeeFood` | Linked restaurant/review tables, subject to verified rights and source availability. Not a live ShopeeFood scrape. |
| Foody | Public historical repository `InventN/foody_API_data` | Nested review/metadata CSV or JSON, subject to verified rights and source availability. Not a live Foody scrape. |

- OSM attribution: © OpenStreetMap contributors, https://www.openstreetmap.org/copyright (ODbL). Export retains source URLs and attribution link. OSM map data is not a verification of operating status or rating.
- Historical dataset reuse is disabled by default. Public access does not establish permission. Never infer or generate customer reviews from OSM tags. No login bypass, private API or CAPTCHA circumvention.
- Runtime batches are limited to 400 venues, five excerpts per historical venue, up to four source files and 3 MiB JSON output. Large CSV downloads are sampled at complete row boundaries (up to 24 MiB Foody / 12 MiB ShopeeFood per file). The first records are not a statistically representative sample. Large JSON files may be rejected. Source layout, network availability and rates may cause import failure. Snapshot mode uses the original larger-data build path.
- OSM requests time out after 25s; historical requests share a 45s timeout. Successful API responses cache for 5 minutes in the browser / 1 hour on shared CDN; browser localStorage attempts to cache batches for one hour. **Lấy dữ liệu mới** bypasses the local cache, but upstream/CDN caching may still apply. On failure, the current data stays visible; if there is no active batch, a previously cached nonempty batch may be displayed with an explicit stale-data notice. Errors are not cached. Public endpoints are for low-volume demonstrations; at larger scale use an authorized provider and persistent rate limiting/cache. Do not repeatedly poll Overpass.
- Runtime collection replaces the active batch by default, not the deployed snapshot. For OSM, enable **Gộp thêm khu vực OSM** to combine successive areas, deduplicating stable OSM IDs (up to 1,200 venues; cross-object duplicates may remain). The newest metadata wins for the same OSM ID. Multi-area sessions have no implicit location anchor; choose a location to sort by distance. Use **Dữ liệu lúc build** to switch back, **Xuất JSON** to save a batch. **Mở phiên đã lưu** restores the last collected session on this browser, if localStorage has sufficient space and the source is enabled. No shared permanent storage or cross-device sync. Vercel functions cannot persistently rewrite deployed static files; this design avoids database setup.

## API

- `GET /api/health` — backend status and historical-source enablement.
- `GET /api/collect?source=osm&area=central` — collect current OSM venue metadata.
- `GET /api/collect?source=shopeefood&area=central` — authorized historical import (area ignored for reviews).
- `GET /api/collect?source=foody&area=central` — authorized historical import (area ignored for reviews).
- Allowed areas: central, binhthanh, bachkhoa, thuduc, govap, tanbinh, phunhuan, district7. Fixed upstream URLs, no user-defined URL fetch. HTTP 400 invalid inputs, 403 disabled source, 405 method, 502 upstream failure. No fake fallback.

## Recommendation

The browser worker constructs a BM25 index on a newly collected batch. It combines lexical match, signed aspect signals, log-scaled review support and optional Haversine proximity. OSM-only results have zero review support and no review evidence. The UI explicitly distinguishes these from customer review results. Query filters and favorites remain client-side. Extractive summarization selects original excerpts; it does not generate new statements. Ranking weights are heuristics, not probabilities or a trained model.

## Tests and limitations

`npm test` checks synthetic fixtures for CSV/JSON parsing, OSM mapping, historical join and nested comments, LFS fallback, ranking, input validation, caching and upstream failure. Default static build works without internet. External DNS in the development container is unavailable; live upstream downloads and deployment on a real Vercel project are not independently verified. No synthetic fixtures are deployed.


## New user features (2.1)

- Category filter (cafe/tea, meals/restaurants, fast food), plus sorting by relevance, distance, lowest known upper price or review count. Unknown distances and prices sort last. Categories use name/category/cuisine keywords, not verified business classifications.
- Review-only and strict positive-evidence filters. Strict mode checks every recognized aspect for more positive than negative evidence; unknown evidence is not counted as positive. It is not an open-now filter or rating prediction.
- Comparison includes distance and recorded upper price. Clear selections in one click.
- Six recent search queries, reset filters, and shareable search links. Links share filter values, not the collected dataset or precise GPS coordinates; recipients must collect their own data. History and favorites are local to the device.
- Optional multi-area OSM collection, local cache refresh and last-session restore. Source metadata and actual customer review excerpts remain distinct. No fabricated review, price or rating.

## Verification for this release

Run `npm ci && npm test && npm run build`. The 53 tests cover original ingestion and ranking, new feature regressions, frontend element IDs, actual worker message protocol, and a production-build HTTP integration test (real local server/API, mocked external Overpass response). Fixtures exist only inside tests. CI runs automatically on GitHub pushes and pull requests.

Local verification: Node.js 22.16.0, 53/53 passed and build passed. Browser navigation was blocked by the execution environment and live Overpass DNS resolution failed; actual browser interaction and live external collection on Vercel still need deployment smoke testing. After deployment open the site, collect an OSM area, search, select a category, try favorites/comparison, collect another area with merge enabled, reload, and restore the saved session.

## Product UI 3.0

- Consumer search-first layout, 3/2/1-column responsive cards, category shortcuts and collapsible advanced filters.
- Automatic startup with saved sessions and first-visit OSM collection; clear loading, retry and retained-data states.
- Data settings moved into an accessible native dialog; keyboard Escape closes it.
- All category artwork is local SVG illustration, not restaurant photography. No third-party font or image requests.
- `npm test` covers startup decisions, source labels, asset presence, existing recommendation rules and HTTP integration using external fixtures. Live provider availability and real browser rendering must still be checked after deployment.
