# Golden Hour Bid

**Golden Hour Studio • Orbital & Civil Command** — End-to-end federal government contracting (GovCon) capture, deterministic RFP shredding, pricing intelligence, teaming compliance, and Shipley Red-Team proposal studio.

Built as a single-container Python SaaS (`Starlette` + `Uvicorn` gateway proxying `Streamlit 1.68`) backed by persistent `SQLite (WAL)` with a drop-in PostgreSQL scale-out migration kit.

---

## Core Platform Capabilities

1. **Golden Hour Radar (`app_pages/golden_hour_radar.py`)**
   - Tracks high-leverage **Sources Sought, RFIs, Pre-Solicitations, Expiring Recompetes, and Active RFPs** with live deadline countdowns.
   - Live **SAM.gov Opportunities v2** and **USASpending.gov** connectors, capture side-drawers, Slack/SMTP/`.eml` alert digests, and RFC 5545 `.ics` calendar exports (`-PT48H` & `-PT24H` `VALARM` reminders).
2. **Bid / No-Bid & Pricing Intelligence (`app_pages/bid_intelligence.py`)**
   - 8-factor weighted **PWin Gate Scorecard** with Executive Gate Brief PDF exports.
   - Incumbent burn-rate & vulnerability tracking, agency spend trends, **GSA CALC+** labor-rate benchmarks, and multi-year **Basis of Estimate (BOE)** indirect wrap-rate & ODC pricing (Fringe, Overhead, G&A, Fee, escalation).
3. **RFP Shredder & Compliance Matrix (`app_pages/rfp_shredder.py`)**
   - Upload `.pdf`, `.docx`, or `.txt` solicitations (size & page guardrails + **Gemini Vision OCR** fallback for scanned PDFs).
   - Extracts Section C / L / M requirements and FAR/DFARS risk clauses with **deterministic page/clause audit citations**, CO Q&A trackers, and solicitation amendment diffs.
4. **Teaming & Set-Aside Hub (`app_pages/teaming_hub.py`)**
   - Detects socioeconomic set-aside (`8(a)`, `SDVOSB`, `HUBZone`, `WOSB`), facility clearance (`FCL`), and NAICS gaps; ranks partner complementarity.
   - Live **FAR 52.219-14** Limitations on Subcontracting (50% rule + Similarly Situated Entity) verifier and 1-click OOXML `.docx` Mutual NDA & Teaming Agreement exports.
5. **Proposal Studio & Past Performance Vault (`app_pages/proposal_studio.py`)**
   - CPARS Past Performance Vault with relevance matching, Feature-Benefit-Proof win themes, Gemini AI-assisted drafting (with PII/CUI redaction & Zero-Training API posture), and **Shipley Red-Team / Section M Grader**.
   - Exports editable `.docx` proposal packages, 1-page Capability Statement PDFs, and print-clean ReportLab PDFs with automatic `DRAFT` watermarks until approved (`Final Ready`).
6. **SaaS Storefront, Multi-Tenant Auth & Company Profile (`core/landing.py`, `core/auth.py`, `core/billing.py`, `app_pages/company_profile.py`)**
   - Executive landing storefront with **7-Day Capture Trial** (3 seats, 15 AI actions/day), **Capture Growth** (`$1,495/mo`, 5 seats, 150 AI actions/day), and **Enterprise Command** (`$2,995/mo`, 25 seats, 500 AI actions/day).
   - Hard paywall + Stripe Checkout, Customer Portal, and HMAC-SHA256 webhook sync (`POST /webhooks/stripe`), Founder Console, per-user PBKDF2 RBAC with brute-force lockout & password reset, GovCon B2B Terms / Non-CUI policy, SHA-256 audit log, and isolated JSON workspace backup/restore.

---

## Single-Container Architecture

[`ghb_server.py`](ghb_server.py) binds `$PORT` (default `8501`) and serves:
- `GET /health` — Readiness check reporting SQLite `WAL` journal mode and Stripe configuration status
- `POST /webhooks/stripe` — HMAC-SHA256 verified Stripe subscription lifecycle handler sharing the same `/data` volume
- `/*` & WebSockets — Transparent reverse proxy to internal Streamlit (`127.0.0.1:8502`)

---

## Local Development & Testing

```bash
pip install -r requirements.txt

# Run Streamlit directly (dev)
streamlit run streamlit_app.py --server.port 8501

# Or run the full production single-container gateway (Streamlit + /health + /webhooks/stripe)
python ghb_server.py
```

Run the security & smoke test suite (`17` automated checks covering RBAC, IDOR hardening, multi-tenant isolation, Stripe webhook signatures, shredder guardrails, `.ics` alarms, and exports):

```bash
python -m unittest discover -s tests
```

---

## Railway Deployment & Environment Variables

`Dockerfile` and `railway.toml` are configured for single-service Railway deployment with a Persistent Volume mounted at `/data` and healthcheck on `/health`.

| Variable | Description |
| --- | --- |
| `GHB_DB_PATH` | Persistent SQLite path (default `/data/golden_hour_bid.db` on Railway) |
| `GHB_ASSETS_DIR` | Persistent uploaded assets dir (default `/data/ghb_assets`) |
| `GHB_PUBLIC_URL` | Public HTTPS origin (e.g., `https://app.goldenhourbid.com`) |
| `GHB_WORKSPACE_KEYS` | Multi-tenant admin/workspace keys (`ws1:key1,ws2:key2`) or single `GHB_ACCESS_KEY` |
| `GHB_ALLOW_SELF_SERVE_SIGNUP` | `true` to allow visitors to start a 7-day trial workspace |
| `GHB_ALLOW_DEMO_MODE` | `true` to expose the isolated Read-Only Demo Sandbox |
| `GHB_MAX_UPLOAD_MB` | RFP upload size guardrail in MB (default `15`) |
| `SAM_API_KEY` | Free SAM.gov Public API key for live solicitation sync |
| `GEMINI_API_KEY` | Gemini API key for Ask Visk, Shipley Red-Team AI, AI drafting, and Vision OCR |
| `STRIPE_SECRET_KEY` | Stripe secret key (`sk_live_...` / `sk_test_...`) |
| `STRIPE_WEBHOOK_SECRET` | Stripe webhook signing secret (`whsec_...`) for `/webhooks/stripe` |
| `STRIPE_PRICE_GROWTH` | Stripe recurring Price ID for Capture Growth (`$1,495/mo`) |
| `STRIPE_PRICE_ENTERPRISE` | Stripe recurring Price ID for Enterprise Command (`$2,995/mo`) |

For PostgreSQL scale-out, see [`migrations/postgres_schema.sql`](migrations/postgres_schema.sql) and [`scripts/migrate_sqlite_to_postgres.py`](scripts/migrate_sqlite_to_postgres.py).

---

## Go-To-Market & Outbound Kit

- [`marketing/govcon_prospects_100.csv`](marketing/govcon_prospects_100.csv) — 100 deduplicated small-business federal primes pulled from USASpending.gov with UEIs, award totals, top agency, NAICS, recompete dates, 1-click LinkedIn decision-maker searches, SAM.gov entity lookups, and tailored outreach hooks.
- [`scripts/pull_govcon_prospects.py`](scripts/pull_govcon_prospects.py) — Refresh or pull new targeted NAICS/agency batches from USASpending.gov.
- [`marketing/OUTREACH_SEQUENCES.md`](marketing/OUTREACH_SEQUENCES.md), [`marketing/DEMO_PLAYBOOK.md`](marketing/DEMO_PLAYBOOK.md), [`marketing/GHB_ONE_PAGER.md`](marketing/GHB_ONE_PAGER.md), [`marketing/DOMAIN_AND_LAUNCH_CHECKLIST.md`](marketing/DOMAIN_AND_LAUNCH_CHECKLIST.md) — Sales scripts, 1-pager, demo flow, and launch checklist.
- [`marketing/B2B_TERMS_AND_DISCLAIMERS_DRAFT.md`](marketing/B2B_TERMS_AND_DISCLAIMERS_DRAFT.md) — Counsel-ready B2B Terms, Non-CUI policy, liability cap, and ROSCA trial terms.
