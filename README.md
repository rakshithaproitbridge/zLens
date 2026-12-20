# zLens: one analytics dashboard for many websites

zLens is a self-hosted web analytics platform built for the zPROx Data Scientist
assessment. Any website can be connected with **one script tag**. zLens then records how
visitors use it and shows every site on **one dashboard with a site selector**.

**The problem:** zPROx runs several websites. Giving each one its own third-party analytics
tool scatters the data and adds cost.
**The solution:** one login, one dashboard, one small tracking script per site, and all
data stored in a database zPROx controls.

---

## Live demo

| What | Link |
|---|---|
| **Dashboard** | https://zlens.onrender.com |
| **Sample website** (real, live tracking) | https://rakshithaproitbridge.github.io/zLens/ |
| API documentation (OpenAPI) | https://zlens.onrender.com/docs |
| Source code | https://github.com/rakshithaproitbridge/zLens |

> The free hosting tier may take ~30 seconds to wake up on the first request.

### Reviewer access

- **Email:** `reviewer@zlens-demo.com`
- **Password:** shared in the assessment submission, not stored in this public repository

The reviewer account owns two websites:

1. **Brewline Coffee (sample site)** has **real** visitor data from the live sample website.
2. **Demo (simulated data)** has 30 days of **generated** traffic so every chart has
   something to show. It is clearly labelled in the UI and kept completely separate from
   real data.

**To see live tracking:** open the sample website, click around (Menu → *Add to cart*,
Journal → scroll to the end, Contact → submit the form). Then refresh the Brewline
dashboard. New visits appear within seconds.

**Without the reviewer account:** sign up on the dashboard, add your own website, and
paste its snippet. Or press **Create demo site** to explore the dashboard with simulated
data.

---

## Features

### Core features (required by the assessment)

| Requirement | Status | Where |
|---|---|---|
| Add a website and generate a unique JS tracking snippet | ✅ | *Your websites* → Add website (each site gets a random public `zl_…` tracking ID) |
| Page views, unique visitors, sessions, time on page, bounce rate | ✅ | KPI cards, traffic chart, top pages |
| Traffic source (direct / search / social / referral), device, browser, country | ✅ | Traffic sources, Devices and Countries panels |
| Dashboard per website with date filters and charts | ✅ | Today, Yesterday, 7 / 30 / 90 days, custom range; chart and breakdowns |
| One login, multiple websites, site selector | ✅ | Multi-user accounts; selector in the top bar |

### Bonus features

| Bonus | Status |
|---|---|
| Scroll depth tracking | ✅ Per page (average) plus the share of views reaching 25 / 50 / 75 / 100% |
| Custom events (button clicks, form submits) | ✅ `data-zlens-event="name"` (no code needed) or `zlens.track("name", props)` |
| Simple funnels | ✅ Session-based conversion funnel: website visit → `add_to_cart` → `checkout_click` (see [Conversion funnel](#conversion-funnel)) |
| AI insights | ⏳ Not implemented. See [Future work](#future-work) |
| Click heatmaps | ❌ Not implemented (design notes below) |
| Session recordings / replay | ❌ Not implemented (design notes below) |

### Conversion funnel

The **Conversion funnel** panel at the bottom of each website's dashboard shows how many
visits go on to take two actions, in order:

| Step | What is counted |
|---|---|
| 1. **Visited the site** | Sessions that **started** in the selected date range. These are the same sessions as the *Sessions* KPI card |
| 2. **`add_to_cart`** | Of those sessions, the ones that then recorded an `add_to_cart` custom event |
| 3. **`checkout_click`** | Of those, the ones that recorded `checkout_click` **after** `add_to_cart` |

For each step the panel shows:
- the number of sessions that reached it
- the conversion from the previous step
- the drop-off, as a count and a percentage
- the overall conversion from the first step to the last

How it is counted:
- **Session-based and ordered.** A step counts only if the previous step happened
  **earlier in the same session**. A session with three `add_to_cart` events counts
  once. A checkout before adding to cart, or in a different session, doesn't count.
- **Same rules as the rest of the dashboard.** It is scoped to the selected website, and
  ownership is checked on the server, so other users' websites return 404. It also
  follows the date range and the viewer's timezone.
- **`checkout_click` is a click on a checkout button, not a confirmed purchase.** zLens
  does not receive payment or order data.

The API also accepts other ordered event steps, up to four:
`/api/sites/{id}/stats/funnel?steps=signup,first_project`.

### Additional product features
- KPI cards show the change vs the **previous period**. Click a card to plot that metric.
- Every chart has a **table view**. Breakdowns double as accessible tables.
- Install status per site ("Receiving data · 2 min ago" or "Waiting for first event"),
  with the snippet shown until the first visit arrives.
- Site settings: rename, change domain (history kept), copy snippet, delete (with confirmation).
- Dark mode, mobile layout, automatic refresh every minute.
- Privacy by design: no cookies on tracked sites, no stored IP addresses, no form values.

---

## Architecture

```mermaid
flowchart LR
    subgraph Visitor["Visitor's browser"]
        S["Tracked website<br/>+ zlens.js"]
    end
    subgraph Owner["Site owner's browser"]
        D["React dashboard"]
    end
    subgraph Render["Render: one Docker web service"]
        API["FastAPI<br/>/api/collect · /api/auth · /api/sites · /api/.../stats"]
        ST["Static files<br/>dashboard build + /zlens.js"]
    end
    DB[("Neon PostgreSQL")]
    S -- "POST /api/collect (text/plain JSON)" --> API
    D -- "same-origin API calls (httpOnly cookie)" --> API
    D -. "loads" .-> ST
    S -. "loads /zlens.js" .-> ST
    API -- "SQLAlchemy" --> DB
```

**One service serves the API, the tracking script and the dashboard.** Because they share
an origin, the login cookie is a normal first-party `HttpOnly` cookie and the dashboard
needs no CORS setup. Only the two public endpoints (`/zlens.js` and `/api/collect`) allow
calls from any origin, and they never use cookies.

### Data flow

1. **Install:** the owner adds a site. zLens creates a public tracking ID and shows the
   snippet:
   ```html
   <script defer src="https://zlens.onrender.com/zlens.js" data-site-id="zl_XXXXXXXXXXXX"></script>
   ```
2. **Track:** on each page, `zlens.js`
   - sends a `pageview`
   - measures **visible** time and the deepest scroll point
   - sends a `leave` event when the tab is hidden or closed (`sendBeacon`)
   - sends `custom` events for tagged clicks and form submits
3. **Collect:** `POST /api/collect`, step by step:
   - validates the payload (Pydantic, size limits)
   - drops bots
   - rate-limits per IP
   - enriches the event: **country** from the IP (local DB-IP database; the IP is then
     discarded), **device / browser / OS** from the User-Agent, **traffic source** from
     the referrer and UTM tags
   - stores the event and updates the session row
4. **Report:** the dashboard calls the `/api/sites/{id}/stats/*` endpoints. These run SQL
   aggregations scoped to a site the logged-in user owns.

### Key design decisions

| Decision | Why |
|---|---|
| **Idempotent ingestion:** the SDK gives each event a UUID, stored with a `UNIQUE` constraint and inserted with `ON CONFLICT DO NOTHING` | A retried or duplicate delivery can never double-count. Session counters only change when an event is genuinely new |
| **Server time is the source of truth** | Visitors' clocks can be wrong. Client time is kept only for debugging |
| **`visit_sessions` table** updated as events arrive | Bounce rate, entry page, traffic source and device become simple `GROUP BY`s |
| **`text/plain` collect requests** | Counts as a "simple" CORS request, so the browser sends no extra preflight request, and it works with `sendBeacon` |
| **Session stored in `localStorage`, shared by all tabs** | Three tabs open at once count as one session, not three |
| **Timezone-aware reporting** | Timestamps are stored in UTC. The dashboard sends the viewer's IANA timezone; SQL buckets with `AT TIME ZONE` and fills empty days using `generate_series` |
| **Plain SQL aggregations on Postgres** | Indexed queries are milliseconds at this scale. Scaling path: daily roll-up tables, then a columnar store such as ClickHouse with a queue in front of ingestion |
| **Tenant isolation in one dependency** (`get_owned_site`) | Every site-scoped route loads the site *only if* the current user owns it. Otherwise it returns 404, so other sites' IDs can't even be confirmed to exist |

---

## Metric definitions

All metrics use the selected date range in the viewer's timezone, calculated as a
half-open UTC window `[from 00:00, to + 1 day 00:00)`.

| Metric | Definition |
|---|---|
| **Page views** | Number of `pageview` events (page loads and single-page-app route changes) |
| **Sessions** | Sessions that **started** in the range. A session ends after **30 minutes of inactivity** |
| **Unique visitors** | Distinct anonymous visitor IDs among those sessions. The ID is random, stored per site in the visitor's browser, and never shared across sites or devices |
| **Bounce rate** | Sessions with exactly one page view ÷ all sessions × 100. Shown as "—" when there are no sessions |
| **Avg. time on page** | For each page view, the largest visible time reported (capped at 30 min), averaged over page views. Time while the tab is hidden is not counted |
| **Traffic source** | Taken from the session's first page view, in this order: UTM tags → no referrer = **Direct** → same site = internal → known search engine = **Search** → known social network = **Social** → any other site = **Referral** |
| **Device / browser / OS / country** | From the session's first page view. A country that can't be determined is shown as **Unknown**, never guessed |
| **Scroll depth** | Deepest point scrolled per page view, as a % of the page |
| **Previous period** | The same number of days immediately before the selected range |
| **Funnel step** | Sessions (started in the range) that performed this step after the previous one, within the same session. Each session counts at most once per step. Order is by the time the server received the events |

---

## Tech stack

| Layer | Technology |
|---|---|
| Dashboard | React 19, TypeScript, Vite, Tailwind CSS 4, Recharts, TanStack Query, React Router |
| API | Python 3.14, FastAPI, Pydantic, SQLAlchemy 2, Alembic |
| Database | PostgreSQL (Neon) |
| Tracking SDK | Vanilla JavaScript, no dependencies |
| Hosting | Render (Docker), Neon (database), GitHub Pages (sample website) |

## Project structure

```
backend/
  app/
    main.py            app factory, security headers, serves the dashboard build
    deps.py            current user + get_owned_site (tenant isolation)
    models/            users, sites, visit_sessions, events
    routers/           auth, sites, collect, stats, health
    services/          enrichment (geo/UA/source/bots), ingest, stats SQL, funnel, demo data
  alembic/             database migrations
  data/                DB-IP Lite country database
  tests/               pytest suite (SQLite + PostgreSQL)
frontend/              React dashboard
sdk/zlens.js           tracking script served at /zlens.js
sample-site/           demo website (fictional coffee shop), deployed to GitHub Pages
Dockerfile             Node build stage + Python runtime
render.yaml            Render Blueprint (secrets are prompted, never committed)
```

---

## Running locally

**Prerequisites:** Python 3.11+ (developed and tested on 3.14), Node.js 20.19+ or 22.12+
(tested on 24), and a PostgreSQL database (a free Neon project works).

```bash
# 1. Backend
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-dev.txt
cp .env.example .env              # then edit .env: set DATABASE_URL and JWT_SECRET
alembic upgrade head              # create the tables
uvicorn app.main:app --reload     # http://127.0.0.1:8000

# 2. Dashboard (second terminal)
cd frontend
npm install
npm run dev                       # http://localhost:5173 (proxies /api to :8000)
```

Generate a `JWT_SECRET` with
`python -c "import secrets; print(secrets.token_urlsafe(48))"`.
To serve the built dashboard from FastAPI instead, run `npm run build`; FastAPI picks up
`frontend/dist` automatically.

### Tests

```bash
cd backend
pytest                            # 204 tests (184 without a test database, 20 skipped)
```

- Most tests use an in-memory SQLite database.
- The 20 PostgreSQL tests (timezones, `generate_series`, `ON CONFLICT`, demo data, funnel) run when
  `backend/.env.test` sets a `TEST_DATABASE_URL` (see `.env.test.example`).
- For safety, they **refuse to run** unless the database name ends with `_test` and differs
  from the application database. They create and drop their own tables.

The suite covers:
- authentication and cookie flags
- tenant isolation (another user's site returns 404)
- validation and duplicate events
- bot filtering, rate limits, User-Agent and source classification
- every metric on hand-made data with known answers (bounce, visitors vs sessions,
  time-on-page cap, timezone day shifts, empty days)
- the conversion funnel: step order, repeated events, missing steps, wrong order, steps
  split across sessions, date range, and website isolation
- dashboard serving and path traversal
- the demo generator never touching real sites

## Deployment

| Piece | How |
|---|---|
| **Render** | Blueprint from `render.yaml` → Docker web service. On start: `alembic upgrade head`, then uvicorn with proxy headers |
| **Environment** | `DATABASE_URL` (Neon production branch), `JWT_SECRET` (generated by Render), `COOKIE_SECURE=true`, optional `REVIEWER_EMAIL` / `REVIEWER_PASSWORD`. The reviewer account is created or updated on startup, so no password is ever in code |
| **Neon** | `main` branch for production only. A separate `dev` branch for development and an `_test` database for automated tests |
| **GitHub Pages** | `.github/workflows/pages.yml` publishes `sample-site/` on every push |

Pushing to `main` redeploys both automatically.

---

## Security and privacy

- Passwords hashed with **bcrypt**. Login and unknown-email errors are identical and take
  the same time.
- Login token is a signed JWT in an **`HttpOnly`, `Secure`, `SameSite=Lax`** cookie, so
  page JavaScript can't read it and other sites can't use it.
- **Every site-scoped API call checks ownership on the server.** The frontend is never
  trusted for authorisation.
- Login and sign-up are limited to 10 attempts per minute per IP. The collect endpoint is
  rate-limited and size-limited.
- HSTS, `nosniff` and `Referrer-Policy` headers. Tracked text (titles, paths) is rendered
  as plain text.
- **No secrets in the repository.** All credentials come from environment variables.
- **Privacy:**
  - the visitor's IP is used only in memory for the country lookup, then discarded
  - query strings are removed from stored URLs after UTM tags are read
  - the SDK never reads form fields
  - visitor IDs are per site, so there is no cross-site tracking

## Known limitations

- **Ad blockers and disabled JavaScript** prevent tracking, as with any JavaScript analytics.
- **Unique visitors are approximate:** clearing browser storage or switching devices
  creates a new visitor ID. No cross-device identity is claimed.
- **Country is approximate:** VPNs and proxies show the exit country.
- **iPads using desktop Safari mode** are counted as desktop. They send a Mac User-Agent.
- The rate limiter and the tracking-ID cache are in memory, which is fine for one
  instance. Several instances would need Redis.
- **On Windows, flag emojis** appear as two-letter country codes.
- **"Today" vs previous period:** the comparison uses the same number of whole days, so
  *Today* (a partial day, up to now) is compared with *all of yesterday*. Early in the day
  this can show misleadingly large drops, e.g. "▼ 70%" at 10 a.m. simply because the day
  isn't over. Longer ranges such as 7 or 30 days are barely affected. A fairer comparison
  would be "today so far" vs "yesterday up to the same time". The calculation is unchanged
  for now and this is noted as a known limitation.
- **The chart's visitor figure is a sum of daily visitors.** Someone who visits on two
  different days is counted once per day there. The true number of unique visitors for the
  whole range is the **Unique visitors** KPI card.

## Future work

- **Funnel editor:** choose funnel steps (including page-view steps) in the dashboard. Today
  the panel shows the default funnel, and custom steps are available through the API.
- **AI insights:** send only **aggregated** numbers (KPIs, deltas, top sources and pages)
  to an LLM with an instruction not to invent figures. Return a plain-English summary and
  suggestions. API key from an environment variable; the panel shows "unavailable" when
  no key is configured.
- **Click heatmaps:** record click position relative to the element plus a CSS selector,
  bucketed by device width; draw the overlay on an iframe of the page.
- **Session replay:** a DOM recorder (e.g. rrweb) with all inputs masked by default.
  Excluded here because of payload size and privacy risk.
- **Scale:** daily roll-up tables, a queue between collection and the database, and a
  columnar store.

## Attribution

IP geolocation by [DB-IP](https://db-ip.com), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
