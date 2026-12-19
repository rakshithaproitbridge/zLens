# zLens — multi-website analytics

zLens is a single web application for tracking visitor activity across many websites.
Each website gets a unique JavaScript snippet; zLens collects page views, visitors,
sessions, time on page, bounce rate, traffic sources, devices, browsers and countries,
and shows them on one dashboard with a site selector.

> Work in progress — full documentation (setup, architecture, metric definitions,
> features and limitations) will be added before submission.

## Repository layout

| Path | What it is |
|---|---|
| `backend/` | FastAPI + SQLAlchemy + Alembic API (auth, sites, event collection, stats) |
| `sdk/zlens.js` | Vanilla-JS tracking script served at `/zlens.js` |
| `sample-site/` | Demo website (fictional coffee shop) with the snippet installed, published via GitHub Pages |
| `Dockerfile`, `render.yaml` | Production deployment on Render |

## Attribution

IP geolocation by [DB-IP](https://db-ip.com), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
