# GT TIRES HUNTER — V1 Technical Specification

**Version:** 1.0  
**Status:** Draft for architecture review — no implementation authorized yet  
**Market:** Ukraine  
**Primary purpose:** Find, verify, compare and evaluate profitable tire, wheel and selected automotive-parts offers across marketplaces and supplier sources.

---

## 1. Product goal

GT TIRES HUNTER is a market-intelligence and procurement assistant. It must not merely return the cheapest listing. It must determine whether an offer is technically suitable, genuinely attractive after all costs, sufficiently trustworthy, and economically worth buying.

The system should answer:

1. What matching products are available and where?
2. Is each offer new, used, retreaded or otherwise classified?
3. Are the specifications actually comparable?
4. What is the total landed cost per unit and for the requested quantity?
5. How does that cost compare with a realistic market range?
6. What is the expected saving, resale price, profit, margin and ROI?
7. What risks or missing information could change the decision?
8. What is the original source, URL and timestamp for every important fact?

**Non-negotiable:** never fabricate listings, prices, stock, ratings, suppliers, specifications, discounts, savings or profit. Clearly label source facts, user inputs, estimates and AI inferences.

## 2. Scope of V1

### 2.1 Initial product focus

Prioritize the user's first search cases:

- Truck tire: `385/65 R22.5`
- Truck tire: `385/60 R22.5`
- Agricultural tire: `VF 620/70 R26`

Support both new and used tires. The data model must also allow passenger, van, agricultural, construction and special-equipment tires later without redesign.

Wheels/discs are a secondary extensible category. For wheels, preserve at minimum diameter, width, PCD/bolt pattern, ET/offset, center bore/DIA, load rating, material and condition where provided. Do not mix wheel compatibility assumptions with verified technical facts.

### 2.2 Geography

- Search coverage: Ukraine.
- Initial priority areas: Kyiv, Brovary and Velyka Dymerka.
- Allow a user-selected destination and pickup radius.
- Do not assume a delivery price. Use a carrier quote, supplier quote or clearly labelled manual estimate. Keep delivery unknown when not available.

### 2.3 V1 user workflows

**Workflow A — Find tires to buy**
1. User enters size, quantity, condition (new/used/both), budget and optional brand/model/technical constraints.
2. System searches enabled sources or imports source files.
3. Results are normalized, deduplicated and grouped into comparable products.
4. System calculates total cost and market comparison.
5. System ranks offers and explains why each one is or is not attractive.

**Workflow B — Evaluate a specific offer**
1. User pastes an offer URL or enters listing details manually.
2. System extracts only information it can actually verify.
3. It asks for missing critical facts rather than guessing.
4. It compares the offer with technically comparable records.
5. It gives a buy / negotiate / reject / insufficient-data recommendation, with reasons.

**Workflow C — Compare new and used**
1. Keep new and used price populations separate.
2. For used tires, compare condition, tread depth and age only when those data exist.
3. Show the additional inspection risk explicitly.

**Workflow D — Supplier price-list import**
1. User imports CSV/XLSX/JSON/XML price lists or a permitted supplier feed.
2. System maps columns, previews the import and asks the user to confirm field mapping.
3. Original file, supplier, import date and source provenance remain attached to every imported offer.

**Workflow E — Deal alert**
1. User saves a search/watch.
2. The system checks manually or on a configured schedule when a permitted connector is available.
3. Notify only when a new or changed offer meets the configured conditions.

## 3. What V1 is NOT

- Not an autonomous buyer. It must never purchase, contact a seller, publish listings or commit money without explicit approval.
- Not a guaranteed complete index of OLX, Prom, Rozetka or all suppliers.
- Not a tire-safety certification tool. Photo analysis cannot certify a used tire as safe.
- Not a full ERP, CRM or accounting system.
- Not an unrestricted web scraper and not a CAPTCHA/anti-bot bypass tool.
- Not a multi-agent fleet of paid LLM calls. Most functions should be deterministic software modules. Use an LLM only where semantic interpretation adds clear value and only when enabled by the user.

## 4. Source strategy and access constraints

Create a configurable **Source Registry**. No source is marked `connected` until it has been tested successfully and its access method is documented.

Each source record must include:

- `source_id`, display name, source type and canonical URL;
- supported product categories and search capabilities;
- method: official API, authorized feed, supplier file, public page, manual URL, manual entry;
- permission/terms review status;
- rate limits and safe request interval, if known;
- last successful scan, last error, last checked timestamp;
- data-quality rating and notes;
- status: `planned`, `manual_only`, `permission_required`, `connected`, `paused`, `blocked_by_terms`, `error`.

### 4.1 Candidate sources

Initial source registry entries (all require validation; this list is not proof of access):

**Marketplaces / classified ads**
- OLX Ukraine
- Prom.ua
- ROZETKA
- Autoline
- Truck1

**Potential official suppliers / tire businesses**
- Askania Auto
- Megatrac
- VOP
- Spets Agro Shina
- Intershyna
- ST-SHINA

The supplier entries must begin as `planned` or `manual_only`. Do not imply they have granted us API, feed, wholesale pricing or inventory access. Record the exact public page or contact route used to verify them.

### 4.2 Important platform distinction

- OLX Partner API is designed for partner integrations to publish/manage the authenticated user's adverts, handle orders and messages. Do not assume it is a public search API for every competitor listing. Public-market discovery must use only methods permitted by OLX's applicable terms or an approved partnership.
- Prom public API documentation describes access to the authenticated company's own cabinet data (including its own products, orders, clients and messages). Do not treat it as an API to enumerate all Prom sellers or competitor listings.
- ROZETKA seller documentation describes seller-side product/listing workflows and API tools. Do not assume it provides unrestricted competitor-catalog access. Public product discovery must use a permitted method or an authorized data provider.
- For all platforms: no login scraping, cookie theft, private endpoint reverse engineering, CAPTCHA bypass, proxy rotation to evade blocks, or rate-limit circumvention. If automated access is not clearly permitted, use manual link input, official feeds, partner access or mark the source as unavailable.

### 4.3 Open-source references — inspect, do not blindly install

- `oldmoldycake/Snagr`: useful reference for marketplace hunting, job queues, source watches, notifications and agent architecture. Its current README indicates FastAPI, PostgreSQL + pgvector, React, Playwright MCP and an LLM provider; requirements include Docker and a newer Python runtime. License is AGPL-3.0. Do not copy code into a proprietary/commercial product without reviewing and complying with the license. It is too heavy to install as-is on the user's current Celeron/5.8 GB RAM machine.
  - https://github.com/oldmoldycake/Snagr
- `aaronflorey/PriceStalker`: useful reference for price histories, product selectors, alerting and AI-assisted extraction. It uses React, Node, PostgreSQL, Puppeteer and Docker. The repo states MIT license, subject to checking the exact LICENSE file/version before reuse. Its complete stack is also too heavy for the initial local machine.
  - https://github.com/aaronflorey/PriceStalker
- `lerdem/olx-parser`: legacy reference for OLX search/RSS/CSV/Telegram patterns only. Inspect maintenance, dependencies, terms and license before adapting; do not assume current compatibility.
  - https://github.com/lerdem/olx-parser

The goal is to borrow proven design ideas, not to install every project or inherit unnecessary dependencies.

## 5. User interface

Responsive web application usable from a Windows PC and a phone browser. V1 interface language: Ukrainian and Russian, with a visible language switch. Use readable, compact layouts suitable for a small screen.

Initial screens:

1. **Dashboard** — latest scans, source health, new offers, saved searches, deal alerts.
2. **Search** — size, brand, model, condition, quantity, location, budget and technical filters.
3. **Offers** — normalized listings, filters and source links.
4. **Compare** — side-by-side technically comparable offers.
5. **Offer details** — raw source facts, normalized values, missing fields, seller, timestamp and risk notes.
6. **Deal analysis** — landed cost, market range, savings, estimated resale and ROI scenarios.
7. **Sources** — source registry, permission status, health and last scan.
8. **Imports** — CSV/XLSX/JSON/XML import preview and mapping.
9. **Watchlist / Alerts** — saved searches and alert thresholds.
10. **Settings** — language, destination, default currency, safe scan interval, backup/export.

Avoid decorative charts before reliable data exists. An empty source or no-data state must be clear and honest.

## 6. Technical architecture for the user's current PC

Current known machine: Intel Celeron P4500 1.87 GHz, about 5.8 GB RAM, Intel HD Graphics, Windows. This is a low-resource development target.

V1 must be deliberately lightweight:

- Python 3.11+ (check what is installed before choosing exact version).
- FastAPI for a small local HTTP API, only if installed runtime permits it.
- SQLite using Python's built-in `sqlite3` for the first database. No separate database server.
- Simple server-rendered HTML or lightweight vanilla JavaScript/CSS; no React/Vite build step in initial MVP.
- `httpx`/`requests` and BeautifulSoup only for approved, simple public-page requests where terms permit. Start with manual URL and supplier-file import before live collection.
- `openpyxl` only if XLSX import is needed; CSV import should work without it.
- No Docker, PostgreSQL, pgvector, Redis, Playwright, Puppeteer, browser farm or local LLM in initial MVP.
- No always-on crawler on the user's PC. Manual scan first; scheduled scans can be added later via Windows Task Scheduler with low concurrency and safe intervals.
- App binds to `127.0.0.1` by default. LAN/phone access is a separate opt-in step with explicit firewall/network instructions. Never expose the development server to the public internet by default.
- Backups: one-click SQLite backup/export; keep original supplier import files or a traceable copy.

The LLM used through Qwen Code is a **development assistant**, not automatically an in-product agent. V1 must work without Claude/Anthropic API calls. Any future in-product LLM feature must be optional, cost-visible, and disabled by default until the user explicitly configures it.

Architecture should be portable to a VPS later, but do not add server complexity prematurely.

## 7. Core modules

Build modules as normal Python services/functions, not separate costly AI agents:

1. `source_registry` — manage source metadata, access status and scan history.
2. `source_adapters` — consistent interface for each approved source/import type.
3. `offer_ingestion` — validate and store raw offer data.
4. `normalizer` — normalize size, units, brands, model names, condition and locations.
5. `deduplicator` — detect duplicates without merging uncertain matches.
6. `tire_specs` — validate tire-specific fields and compatibility inputs.
7. `wheel_specs` — later module for wheel dimensions/fitment.
8. `market_stats` — calculate comparable price distributions.
9. `landed_cost` — calculate full purchase cost.
10. `deal_score` — transparent, deterministic scoring with configurable weights.
11. `profit_calculator` — conservative/base/optimistic resale scenarios.
12. `alerts` — threshold and new-offer notifications; Telegram integration later.
13. `import_export` — CSV first, then XLSX/JSON/XML as dependencies permit.
14. `audit_log` — record imports, edits, source errors and user decisions.

## 8. Canonical data model

Use SQLite tables with migrations or a versioned schema. Suggested V1 tables:

- `sources`: source registry and permission/access status.
- `source_runs`: scan/import history, status, duration, result counts, errors.
- `products`: canonical identity (category, brand, model, canonical size, product family).
- `tire_specs`: size, load index, speed index, construction, season, axle/application, tubeless flag and source confidence.
- `wheel_specs`: diameter, width, PCD, ET, DIA, load rating, material, condition.
- `sellers`: seller/store identity, location, source-specific ID, verification notes.
- `offers`: one source listing or supplier offer; raw title, raw URL, raw text/data, normalized product link, price, currency, quantity, condition, availability, location, delivery facts, first_seen, last_seen, source timestamp, confidence, status.
- `offer_photos`: optional photo URLs/references and notes; never claim a tire is safe from photos alone.
- `price_history`: timestamped price and availability changes per offer.
- `imports`: uploaded filename, source/supplier, import date, mapping and checksum.
- `deal_analyses`: inputs, comparable-offer IDs, formula version, score, assumptions and result.
- `watchlists`: saved search criteria and alert thresholds.
- `alerts`: created/delivered/read status.
- `audit_logs`: important user/system changes.

Retain the original source title and data alongside normalized fields. Never discard raw provenance.

## 9. Tire normalization and comparability

Normalize equivalent size spellings to one canonical form, for example:

- `385/65 R22.5`
- `385 65 22.5`
- `385/65R22.5`

But do not merge offers solely because the size is the same.

Identity/comparability priority:

1. Exact brand + model + size + load/speed index + condition class.
2. Exact brand + model + size, with missing secondary specs explicitly shown.
3. Same size + application + condition class, clearly marked as a substitute rather than the same product.
4. If technical identity is uncertain, keep records separate and mark `needs_review`.

For used tires capture where available:

- DOT/date code and confidence;
- tread depth in millimeters (not merely a guessed percentage);
- measured points if supplied (inner/center/outer);
- repairs, punctures, cuts, cracks, sidewall and bead condition;
- retread status and casing notes;
- number of tires and whether price is per unit or for the set;
- source photos and inspection status.

Condition classes: `new`, `used_inspected`, `used_uninspected`, `retreaded`, `carcass_only`, `unknown`. Never compare new and used in the same market median. For used comparisons, show tread depth/age differences and downgrade confidence where not comparable.

## 10. Price and deal calculations

All calculations must be pure, deterministic, tested Python functions. The UI must show every input used.

### 10.1 Total landed acquisition cost

For a quantity `Q`:

`purchase_total = unit_price * Q` (unless source states a set/lot price; then require unit interpretation).

`total_landed_cost = purchase_total + delivery_total + buyer_fees + payment_fees + non_recoverable_tax + inspection_cost + preparation_or_repair_cost + other_known_costs`

`landed_cost_per_unit = total_landed_cost / Q`

VAT must be treated according to the user's accounting status and whether it is recoverable. Do not silently add or subtract VAT; require an explicit setting or leave it excluded and flagged.

### 10.2 Comparable market range

- Compare only same technical identity/compatible substitute group and same condition class.
- Default to median (`P50`) as central reference, not minimum price.
- Calculate minimum, maximum, median, P25, P75 and sample size when enough valid comparables exist.
- Require at least 5 comparable offers for a normal-confidence market recommendation. With 3–4, label small sample/low confidence. With fewer than 3, do not claim a reliable market range.
- Exclude obvious duplicates and stale/inactive offers; preserve excluded records and reasons.
- A market statistic must include `sample_size`, source count, calculation time and comparability rules.

### 10.3 Savings

`estimated_saving_per_unit = comparable_market_median_landed_cost_per_unit - candidate_landed_cost_per_unit`

`estimated_saving_percent = estimated_saving_per_unit / comparable_market_median_landed_cost_per_unit * 100`

Only calculate when denominator and comparability evidence are valid. Otherwise show `not enough comparable data`.

### 10.4 Resale and ROI

`expected_profit = expected_resale_revenue - total_acquisition_cost - expected_selling_costs - storage_and_other_costs`

`ROI_percent = expected_profit / total_acquisition_cost * 100`

`gross_margin_percent = expected_profit / expected_resale_revenue * 100`

Calculate conservative/base/optimistic scenarios separately. Show break-even resale price. Do not treat the median listing price as a guaranteed sale price; apply a configurable negotiation/discount factor and mark it as an estimate.

### 10.5 Deal Score

Use a transparent, configurable initial score (0–100). Suggested weighted components:

- 30 points: price advantage after landed costs vs comparable median;
- 25 points: technical fit and condition;
- 15 points: seller/source reliability;
- 10 points: delivery/availability certainty;
- 10 points: resale demand/liquidity evidence;
- 10 points: data completeness and freshness.

Hard-stop rules override the score:

- known technical mismatch → `AVOID`;
- material safety concern or insufficient used-tire inspection → `REQUIRES_INSPECTION` or `AVOID`, never an automatic buy recommendation;
- missing essential identity or quantity/price interpretation → `INSUFFICIENT_DATA`;
- suspected fraud/false listing → `SUSPICIOUS` pending human review.

Suggested labels: `EXCELLENT_DEAL` (85–100), `GOOD_DEAL` (70–84), `FAIR` (50–69), `WEAK` (0–49), plus the hard-stop labels above. These thresholds are starting heuristics, not statistically validated; make them configurable and record formula version. Do not award a high-confidence score if market sample size or source quality is weak.

## 11. Source adapter contract

Each adapter exposes:

- `source_id` and `capabilities`;
- `health_check()`;
- `search(criteria)` only where permitted and supported;
- `fetch_offer(url_or_id)` only where permitted;
- `import_file(path, mapping)` for supplier files;
- `normalize(raw_record)`;
- `get_terms_and_access_notes()` or a link to the reviewed source policy.

Do not use a hidden/undocumented API as if it were official. Adapters must return structured errors such as `AUTH_REQUIRED`, `PERMISSION_REQUIRED`, `RATE_LIMITED`, `TERMS_REVIEW_REQUIRED`, `SOURCE_CHANGED`, `NOT_SUPPORTED` rather than silently failing.

Implement V1 source connectivity in this order:

1. Manual offer entry and pasted URL.
2. CSV import and export.
3. Supplier CSV/XLSX price list import with column mapping.
4. Official API/feed only after credentials and scope are verified.
5. Public-page adapter only after the source's permitted collection method is reviewed and a safe test succeeds.

Do not claim automated OLX/Prom/ROZETKA competitor search is available merely because their seller APIs exist.

## 12. Alerts and automation

V1 starts with manual scans/imports and user-triggered analysis. After stable manual workflows:

- saved searches;
- configurable scan interval per source, respecting published limits/terms;
- low concurrency (one source task at a time on the user's PC);
- random jitter is not to evade detection; scheduling exists only to avoid excessive request frequency and to distribute permitted checks;
- stop switch `SCANNING_ENABLED=false`;
- exponential backoff on transient failures;
- stop retrying on permission, authentication or terms errors;
- Telegram alerts are optional and require the user to provide their own bot token locally.

## 13. Security and privacy

- Never paste API keys, cookies, passwords or tokens into source code or chat.
- Store secrets in a local `.env` file excluded by `.gitignore`; provide `.env.example` without secrets.
- Never log authorization headers or full tokens.
- Keep the app local-only by default.
- Validate uploaded file size/type and sanitize filenames.
- Never execute imported files or scripts.
- Add database backup before schema migrations or bulk imports.
- No automatic purchases, seller messages, listing publication or data deletion.

## 14. Testing and acceptance criteria for V1

V1 is not complete until all of the following pass:

1. App starts on the current Windows PC without Docker or a separate database server.
2. Responsive interface is usable on desktop and phone browser over the same local network after explicit opt-in.
3. User can add an offer manually with URL, price, quantity, condition and source.
4. CSV import works with preview and mapping.
5. Tire size normalization maps common variants of `385/65 R22.5` to one canonical size.
6. New and used offers never enter the same price median.
7. Duplicate detection flags likely duplicates but does not auto-merge uncertain listings.
8. Price median and quartiles are calculated correctly on known test data.
9. Landed cost, savings, profit, margin, ROI and break-even calculations pass unit tests.
10. Every recommendation shows original source URL, source timestamp and confidence.
11. Fewer than 3 comparable offers yields `INSUFFICIENT_DATA`; 3–4 yields an explicit low-confidence label.
12. Used-tire safety is never certified by AI/photo alone.
13. No source is shown as connected unless a real integration test passes.
14. User can export offers and back up the database.
15. Errors are visible and logged without leaking secrets.

Use synthetic fixtures only for automated tests and visibly label all demo data. Never present test fixtures as real market offers.

## 15. Build phases

**Phase 0 — Audit only**
- Inspect current folder and environment.
- Check Python, pip, Git, available RAM and disk space.
- Confirm the folder is a new project or identify existing files.
- Read this specification completely.
- Do not install packages or edit project files.
- Produce architecture, file tree, dependency list, risks and function register proposal. Stop for user approval.

**Phase 1 — Minimal foundation**
- Create project skeleton and instructions.
- Add SQLite schema and backup utility.
- Add a responsive bilingual UI shell.
- Add health/status view.
- No live site crawling yet.

**Phase 2 — Offer records and import**
- Manual entry and URL storage.
- CSV import/export with preview.
- Raw provenance and source registry.
- Tire normalization and duplicate candidate flags.

**Phase 3 — Price intelligence**
- Comparable groups and sample-count rules.
- Median/quartiles and stale-offer handling.
- Landed-cost calculator.
- Unit tests for each formula.

**Phase 4 — Deal and resale intelligence**
- Transparent Deal Score.
- Conservative/base/optimistic resale scenarios.
- Risk, confidence and recommendation explanation.

**Phase 5 — First permitted live source**
- Select exactly one source based on verified permitted access.
- Implement adapter, safe rate limits, tests and failure handling.
- Do not proceed to another source until the first is stable.

**Phase 6 — Suppliers and alerts**
- Supplier file/feeds.
- Saved searches and notifications.
- Optional Telegram integration.

**Phase 7 — Mobile/LAN and deployment**
- Explicit opt-in LAN access.
- Backup/restore.
- Later VPS migration only if needed.

## 16. Development protocol

- Work one function at a time by default.
- Before editing existing files, inspect them and create a backup or Git checkpoint.
- Do not rewrite the project wholesale.
- Do not install heavy dependencies without explaining why and obtaining approval.
- After each function: implement → test → verify → update function register/changelog → show result → stop.
- Do not automatically continue to the next function.
- Report real progress only. Documentation does not count as implemented functionality.
- The user command `ПОГНАЛИ` means continue with exactly the next eligible function and then stop again.

## 17. Required V1 project documents

After architecture approval, maintain:

- `README.md` — how to run the app on Windows;
- `PROJECT_MASTER.md` — scope, principles and current decisions;
- `ARCHITECTURE.md` — components and data flow;
- `DATABASE.md` — tables and relationships;
- `SOURCE_REGISTRY.md` — source access, terms, status and evidence;
- `FUNCTION_REGISTER.md` — every function, dependencies, status and tests;
- `ROADMAP.md` — phases and next eligible task;
- `CHANGELOG.md` — verified changes only;
- `TEST_STATUS.md` — tests and results;
- `.env.example` — placeholders only;
- `.gitignore` — exclude secrets, databases/backups as appropriate, local data and caches.

## 18. First instruction to Qwen Code — architecture review only

Read this entire file: `GT_TIRES_HUNTER_V1_SPEC.md`.

Then perform **Phase 0 — Audit only**. Do not write application code. Do not install dependencies. Do not run crawlers or contact marketplaces. Do not request or store credentials. Do not modify or delete existing files. First inspect the current folder and environment; if the current folder is not an empty/new project, report what is there and stop before modifying anything.

Return:

1. Summary of the V1 goal and explicit non-goals.
2. Exact environment findings (Python/pip/Git/RAM/disk) — do not guess.
3. Proposed lightweight file tree compatible with this Windows PC.
4. Proposed SQLite schema and relationships.
5. Proposed module/function map, grouped by phase, with dependencies and test criteria.
6. Source registry draft for OLX, Prom, ROZETKA, Autoline, Truck1 and listed supplier candidates. Clearly separate official API, own-seller API, public page, file import, manual-only and permission-required. Do not label any source connected without an actual test.
7. Legal/technical access risks and which one source should be piloted first.
8. Cost strategy: V1 must run without in-product LLM API calls; explain which later optional features might incur costs.
9. Risks on this PC and any proposed simplifications.
10. Stop and wait for the user's explicit approval before creating files or installing anything.

Do not claim completion or fabricate scan results. Respond in Ukrainian, with short practical explanations.
