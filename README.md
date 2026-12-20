# Golden Hour Bid

**Golden Hour Studio • Orbital & Civil Command** — Federal government contracting capture, RFP shredding, teaming compliance, and proposal studio built with Streamlit 1.68 and persistent SQLite (WAL).

## Core Modules
1. **Golden Hour Radar:** Sources Sought, RFIs, Pre-Solicitations, and Recompete Radar with capture side-drawers, live SAM.gov / USASpending sync, and RFC 5545 `.ics` deadline exports (`48h` & `24h` `VALARM`).
2. **Bid / No-Bid & Pricing:** 8-factor weighted PWin scorecard, incumbent burn-rate vulnerability intelligence, agency spend trends, and indirect wrap-rate BOE / Price-to-Win calculator.
3. **RFP Shredder & Compliance:** Upload PDF/TXT solicitations (with size, page, and scanned-PDF guardrails) for Section C/L/M extraction, deterministic page/clause citations, and FAR/DFARS risk flags.
4. **Teaming & Set-Aside Hub:** Automated 8(a)/SDVOSB/HUBZone/WOSB and clearance gap detection, partner matching, NDA/TA tracking, and live **FAR 52.219-14** (50% rule + Similarly Situated Entity) compliance checking.
5. **Proposal Studio & Vault:** CPARS past performance matching, Feature-Benefit-Proof win themes, compliance-linked drafting, and print-clean ReportLab PDFs with automatic `DRAFT` watermarks until marked `Final Ready`.
6. **Company Profile & APIs:** Multi-tenant workspace isolation, Visk avatar uploader persisted in `GHB_ASSETS_DIR`, shareable Read-Only Demo Mode, and SQLite WAL / security diagnostics.

## Local Run
```bash
pip install -r requirements.txt
streamlit run streamlit_app.py --server.port 8501
```

## GitHub + Railway Deployment
1. Initialize and push to a dedicated `golden-hour-bid` GitHub repository (`.gitignore` excludes `*.db*`, `.env*`, `assets/`, and secrets).
2. Create a Railway service from the repo (`Dockerfile` + `railway.toml` auto-detected).
3. Mount a Railway **Persistent Volume** at `/data`.
4. Set environment variables:
   - `GHB_DB_PATH=/data/golden_hour_bid.db`
   - `GHB_ASSETS_DIR=/data/ghb_assets`
   - `GHB_WORKSPACE_KEYS=acme:strong-secret-1,beta:strong-secret-2` (or single `GHB_ACCESS_KEY=...`)
   - `GHB_ALLOW_DEMO_MODE=false`
   - `GHB_MAX_UPLOAD_MB=15`
5. Staging verification after deploy:
   - Upload a sample PDF and verify page counts + deterministic `Audit citation` entries.
   - Upload a custom Visk avatar in Company Profile, redeploy, and confirm the avatar persists from `/data/ghb_assets`.
   - Download a `.ics` file and verify `-PT48H` and `-PT24H` `VALARM` reminders.
   - Export a PDF in `Pink Team` stage (confirm diagonal `DRAFT` watermark + workspace/solicitation footer) and switch to `Final Ready` (confirm clean approved PDF).
