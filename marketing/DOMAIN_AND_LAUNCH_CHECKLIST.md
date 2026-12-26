# Golden Hour Bid — Domain, Stripe & Live Launch Checklist

Once you register your domain (e.g., `goldenhourbid.com` or `app.goldenhourbid.com`), follow this 10-minute checklist to go 100% live for paying GovCon customers.

---

## Step 1 — Connect Your Custom Domain on Railway
1. Open your **Golden Hour Bid** service in **Railway → Settings → Networking → Public Networking**.
2. Click **+ Custom Domain** and enter your domain (e.g., `app.goldenhourbid.com` or `goldenhourbid.com`).
3. Railway will display a `CNAME` (or `ALIAS`/`A`) DNS record.
4. Add that record in your domain registrar (Cloudflare, Namecheap, GoDaddy, Porkbun, etc.).
   - *Tip:* If using Cloudflare, set Proxy to **DNS Only (grey cloud)** first until Railway finishes issuing the TLS certificate (usually 1–3 minutes).
5. Verify `https://YOUR-DOMAIN/health` returns `{"status":"ok","service":"golden-hour-bid",...}`.

---

## Step 2 — Add Your Free `SAM_API_KEY` (Huge Demo Win)
1. Sign in at `https://sam.gov` → click your **Account Details** (top right).
2. Under **Public API Key**, generate/copy your free API key.
3. In **Railway → Variables**, add:
   - `SAM_API_KEY` = *(your SAM.gov public key)*
4. Confirm `GEMINI_API_KEY` is also present in Railway Variables so **Ask Visk**, **Shipley Red-Team AI**, **AI Proposal Drafting**, and **Scanned-PDF Vision OCR** all run live.

---

## Step 3 — Wire Live Stripe Billing (Single-Container Ready!)
Because `ghb_server.py` serves both Streamlit and `/webhooks/stripe` on the exact same Railway container & `/data` volume, you do **not** need a second service:

1. In **Stripe Dashboard → Product Catalog**, create 2 recurring monthly products:
   - **Golden Hour Bid — Capture Growth**: `$1,495.00 / month` → copy its Price ID (`price_...`)
   - **Golden Hour Bid — Enterprise Command**: `$2,995.00 / month` → copy its Price ID (`price_...`)
2. In **Stripe Dashboard → Developers → Webhooks → + Add endpoint**:
   - **Endpoint URL:** `https://YOUR-DOMAIN/webhooks/stripe`
   - **Events to listen to:**
     - `checkout.session.completed`
     - `customer.subscription.created`
     - `customer.subscription.updated`
     - `customer.subscription.deleted`
     - `invoice.payment_failed`
   - Copy the **Signing secret** (`whsec_...`).
3. In **Stripe Dashboard → Settings → Billing → Customer portal**, click **Activate link** so customers can download invoices, update cards, and manage subscriptions self-serve.
4. In **Railway → Variables**, add:
   - `GHB_PUBLIC_URL` = `https://YOUR-DOMAIN`
   - `STRIPE_SECRET_KEY` = `sk_live_...` *(or `sk_test_...` while testing)*
   - `STRIPE_WEBHOOK_SECRET` = `whsec_...`
   - `STRIPE_PRICE_GROWTH` = `price_...`
   - `STRIPE_PRICE_ENTERPRISE` = `price_...`

---

## Step 4 — Public Marketing & Demo Toggle
In **Railway → Variables**, verify:
- `GHB_ALLOW_SELF_SERVE_SIGNUP` = `true` *(default — lets visitors create their own 14-day trial workspace)*
- `GHB_ALLOW_DEMO_MODE` = `true` *(recommended for marketing — adds the 1-click Read-Only Demo Sandbox button on the landing page without touching any live tenant data)*
- `GHB_WORKSPACE_KEYS` = *(keep your admin/legacy keys active so production remains fail-closed)*

---

## Step 5 — 2-Minute Pre-Launch Smoke Test
1. Visit `https://YOUR-DOMAIN` in an Incognito window → confirm the **Executive Hero, Pricing Cards, and Start 14-Day Trial** form load cleanly in both Dark and Light mode.
2. Click **Open Interactive Read-Only Demo Sandbox** → confirm Radar, Bid/No-Bid, Shredder, Teaming, and Proposal Studio load smoothly and block writes.
3. Create a test trial workspace → verify the **14-Day Trial countdown** appears in the sidebar and **Upgrade Plan** opens Checkout cleanly.
4. Visit `https://YOUR-DOMAIN/health` → confirm `"db_journal_mode": "WAL"` and `"stripe_configured": true`.
