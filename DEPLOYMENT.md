# 🚀 EDITH Trip Manager — Live Production Deployment & Hosting Guide

This guide walks you through taking **EDITH Trip Manager** live to production with **Supabase PostgreSQL** and free cloud hosting so all 4 members can access it securely from any mobile phone or browser.

---

## 🏗️ Architecture Overview

| Component | Technology | Free Tier Provider |
| :--- | :--- | :--- |
| **Database** | PostgreSQL 15+ (ACID relational) | [Supabase](https://supabase.com) (500MB free managed Postgres) |
| **Backend & Frontend** | FastAPI + Monochrome HTML5/CSS3/Vanilla JS | [Render.com](https://render.com) (Free 750 hrs/month) or [Railway](https://railway.app) |
| **Alternative Hosts** | Docker Container | [Koyeb](https://koyeb.com) / [Fly.io](https://fly.io) / [Hetzner VPS](https://hetzner.com) |
| **Keep-Alive (24/7)** | GitHub Actions + FastAPI Worker | 100% Free (No Render sleep & No Supabase pause) |
| **SMS Automation** | Fast2SMS Gateway | Automated reminders, payment confirmations, itinerary alerts |
| **Security** | Argon2id + JWT + Role Guard | Built-in (Admin vs Member RBAC) |

> **Single-Service Architecture:** FastAPI directly serves both the high-performance JSON API (`/api/v1/*`) and the static monochrome web application from the root `/`. You only deploy **one single service** — zero CORS issues, instant HTTPS, and single-click deploys.

---

## 👥 Production Crew Credentials

The production database is clean with zero dummy expenses, zero test disbursements, and zero fake settlements. The 4 official members and their login credentials are:

| Name | Role | Email Identifier | First Name Login | Password | Monthly Target |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Prajwal** | **Admin** | `prajwal@edith.travel` | `Prajwal` | `Prajwal784` | ₹2,000 / month |
| **Parichay** | **Member** | `parichay@edith.travel` | `Parichay` | `Parichay392` | ₹2,000 / month |
| **Srujan** | **Member** | `srujan@edith.travel` | `Srujan` | `Srujan516` | ₹2,000 / month |
| **Nitish** | **Member** | `nitish@edith.travel` | `Nitish` | `Nitish628` | ₹2,000 / month |

*(Members can log in by entering simply their first name `Prajwal` or full email `prajwal@edith.travel`)*.

---

## Part 1: Supabase Database Setup (3 Minutes)

### Step 1: Create a Supabase Project
1. Go to [https://supabase.com](https://supabase.com) and log in (or sign in with GitHub).
2. Click **New Project**.
3. Fill in:
   - **Name:** `EDITH-Trip-Manager`
   - **Database Password:** Set a strong password (e.g. `Ammapappais123`). *Save this password!*
   - **Region:** Choose `South Asia (Mumbai)` or `Southeast Asia (Singapore)` (closest to India).
   - **Pricing Plan:** Free Tier ($0/month).
4. Click **Create new project** and wait ~60 seconds for initialization.

### Step 2: Run the Schema Migration (Zero Dummy Data)
1. In your Supabase dashboard, click the **SQL Editor** tab (left sidebar icon with `>_`).
2. Click **New query**.
3. Open the file `supabase_schema.sql` from this codebase, copy all contents, paste it into the SQL editor.
4. Click the green **Run** button.
5. All 9 relational tables (`users`, `groups`, `memberships`, `contributions`, `kitty_transactions`, `expenses`, `settlements`, `notifications`, `audit_logs`) and the 4 crew members are initialized. **There are zero dummy expenses or test transactions.**

### Step 3: Get Your Supabase Connection String (CRITICAL FOR RENDER)
1. Click the **Connect** button at the top of your Supabase Dashboard (or go to **Project Settings** ➔ **Database**).
2. Select **Method: Session pooler** (or **Transaction pooler**) — **DO NOT** use Direct Connection (`db.*.supabase.co:5432`) on Render Free Tier because Supabase direct endpoints are IPv6-only and Render requires IPv4!
   - Also double-check your database password under **Project Settings** ➔ **Database** ➔ **Reset database password** if unsure (special characters like `@`, `#`, `?`, `/` inside a URL password must be URL-encoded or avoided).
   - **Session Pooler (IPv4, Recommended for Render — copy exact host from Supabase, `aws-0` or `aws-1`):**
     ```text
     postgresql://postgres.[PROJECT-REF]:[PASSWORD]@aws-[0|1]-[REGION].pooler.supabase.com:5432/postgres
     ```
   - **Transaction Pooler (IPv4, Port 6543):**
     ```text
     postgresql://postgres.[PROJECT-REF]:[PASSWORD]@aws-[0|1]-[REGION].pooler.supabase.com:6543/postgres
     ```
3. Verify your Render `/health` endpoint returns `"database": "supabase_postgresql"` (if it says `"local_sqlite"`, check `"database_error"` on `/health` to see the exact connection failure reason!).

---

## Part 2: Host on Render.com (Recommended — 100% Free & Automatic)

Render is the simplest and best host for FastAPI. It provides automatic HTTPS (`https://*.onrender.com`), continuous deployment on every git push, and zero infrastructure maintenance.

### Method A: 1-Click Blueprint Deploy (Fastest)
1. Log in to [https://render.com](https://render.com) using your GitHub account.
2. Click **New +** (top right) ➔ **Blueprint**.
3. Connect your repository: `https://github.com/EDITH-KRP/EDITH-Trip-Manager.git`.
4. Render will read the `render.yaml` file in the repository automatically.
5. In the environment variables prompt, paste your `SUPABASE_DB_URL`.
6. Click **Apply**.
7. In ~2 minutes, your live site will be ready at:
   ```
   https://edith-trip-manager.onrender.com
   ```

### Method B: Manual Web Service Setup
1. On [Render.com](https://render.com), click **New +** ➔ **Web Service**.
2. Connect `https://github.com/EDITH-KRP/EDITH-Trip-Manager.git`.
3. Configure the service:
   - **Name:** `edith-trip-manager`
   - **Region:** Singapore
   - **Branch:** `main`
   - **Runtime:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python -m app.server`
   - **Instance Type:** `Free`
4. Under **Environment Variables**, add:
   - `ENVIRONMENT`: `production`
   - `SECRET_KEY`: *(click generate or enter random 64-char string)*
   - `SUPABASE_DB_URL`: *(your Supabase Session/Transaction Pooler URI)*
   - `WEB_CONCURRENCY`: `2` *(load-balanced ASGI workers when Postgres is active)*
   - `GEMINI_API_KEY`: *(Optional: Google AI Studio key for live Gemini trip generation & receipt photo scanning)*
   - `ADMIN_NAME`: `Prajwal`
   - `ADMIN_EMAIL`: `prajwal@edith.travel`
   - `ADMIN_PASSWORD`: `Prajwal784`
   - `APP_URL`: `https://edith-trip-manager.onrender.com` (Your live Render URL)
   - `KEEP_ALIVE_ENABLED`: `true`
   - `SMS_ENABLED`: `true`
   - `SMS_GATEWAY_API_KEY`: *(Optional: Your Fast2SMS API key)*
5. Click **Deploy Web Service**!

---

## ⚡ Part 3: 24/7 Keep-Alive Automation (Never Sleep)

Both Render's free tier (spins down after 15 min inactivity) and Supabase's free tier (pauses after 7 days inactivity) are kept **100% active 24 hours a day, 7 days a week** through our dual-layer keep-alive architecture:

### Layer 1: GitHub Actions 24/7 External Ping Workflow
- The repository includes `.github/workflows/keep-alive.yml`.
- It executes automatically every 14 minutes using GitHub's free runners.
- Set your GitHub Repository Secret:
  1. In your GitHub repository, go to **Settings** ➔ **Secrets and variables** ➔ **Actions**.
  2. Click **New repository secret**.
  3. **Name:** `APP_URL`
  4. **Value:** `https://your-app-name.onrender.com`
- Every 14 minutes, GitHub triggers a health check to `/health`, preventing Render from ever sleeping.

### Layer 2: Internal Supabase Keep-Alive Background Worker
- In `app/main.py`, a background asynchronous worker `keep_alive_worker()` runs every 10 minutes.
- It performs an active query against PostgreSQL (`users` table).
- This ensures Supabase records continuous active queries and never triggers its 7-day pause rule.
- Whenever an external ping hits `/health`, FastAPI also actively executes a database query to keep the database connection pool warm.

---

## 📲 Part 4: Free SMS, WhatsApp & Automated Reminders ($0 Options)

Crew members receive payment reminders, verifications, expense shares, and itinerary updates via **100% free WhatsApp**, **free Android SIM SMS**, or **Telegram**:

### Option 1: 1-Click WhatsApp Reminders & Group Shares (₹0 Forever, Zero Setup)
- Already built into the web app UI!
- Click **WhatsApp Update** inside **Trip Fund**, **WhatsApp Split** inside **Split Expenses**, or the **WA** button next to any member's pending dues/debt.
- Opens WhatsApp pre-filled with the exact amount and member name—works immediately on mobile & desktop with zero API keys or Business accounts.

### Option 2: 100% Free Automated Real SMS via Your Android SIM
If you have an Indian Jio/Airtel/Vi SIM with daily free SMS (100/day), pick **either** free Android bridge:
- **A) TextBee (300 Free SMS/month forever, 50/day, no credit card):**
  1. Sign up at [https://textbee.dev](https://textbee.dev) and install the TextBee Android app on your phone.
  2. Grab your API Key & optional Device ID.
  3. Set in Render: `SMS_ENABLED=true`, `SMS_PROVIDER=auto`, `TEXTBEE_API_KEY=<key>`, `TEXTBEE_DEVICE_ID=<id>`.
- **B) SMS Gate (`sms-gate.app` — Open Source, uses your Jio/Airtel SIM directly):**
  1. Install **SMS Gateway for Android** (`capcom6`) and enable **Cloud Server** mode in the app (auto-generates username & password without registration).
  2. Set in Render: `SMS_ENABLED=true`, `SMS_PROVIDER=auto`, `SMS_GATE_USERNAME=<user>`, `SMS_GATE_PASSWORD=<pass>`.

### Option 3: Free Automated Crew Group Alerts via Telegram Bot (₹0 Unlimited)
1. Create a bot via `@BotFather` on Telegram and add it to your crew group chat.
2. Set in Render: `SMS_ENABLED=true`, `TELEGRAM_BOT_TOKEN=<token>`, `TELEGRAM_CHAT_ID=<chat_id>`.

### Option 4 (Optional Paid Carrier Gateway): Fast2SMS India
- **Quick SMS Route (`route=q`, no DLT paperwork):** Needs ₹100+ wallet recharge + **Quick API Access** enabled (~₹7/SMS). Leave `SMS_ENTITY_ID` blank.
- **DLT Route (~₹0.25/SMS):** Needs TRAI DLT `SMS_ENTITY_ID`, `SMS_SENDER_ID`, and approved template IDs.

### Managing Crew Numbers & Triggers:
- **Admin Crew Phone Roster:** Admin Prajwal clicks **Crew Phones** inside **Trip Fund** (or **Account & Security**) to save all 4 members' 10-digit numbers cleanly.
- **Daily Background Automation:** Cluster-coordinated worker (`pg_advisory_xact_lock`) checks daily without duplicate sends across load-balanced workers.
- **Manual Send Button:** Click **Send SMS Reminders** inside **Trip Fund**.

---

## Part 3: Host on Railway.app (Alternative)

Railway provides native Docker container hosting with ultra-fast builds:
1. Log in to [https://railway.app](https://railway.app) with GitHub.
2. Click **New Project** ➔ **Deploy from GitHub repo**.
3. Select `EDITH-KRP/EDITH-Trip-Manager`.
4. Under **Variables**, add:
   - `SUPABASE_DB_URL` = your Supabase connection URI
   - `SECRET_KEY` = random secret string
   - `ADMIN_EMAIL` = `prajwal@edith.travel`
   - `ADMIN_PASSWORD` = `Prajwal784`
5. Under **Settings** ➔ **Networking**, click **Generate Domain**.
6. Railway assigns a public URL like `https://edith-trip-manager-production.up.railway.app`.

---

## Part 4: Self-Hosted Docker VPS (DigitalOcean / Hetzner / AWS Lightsail)

If you prefer hosting on your own Linux server or VPS ($4–$5/month):
```bash
# Clone the repository
git clone https://github.com/EDITH-KRP/EDITH-Trip-Manager.git
cd EDITH-Trip-Manager

# Clean any test data
python scripts/clean_production_data.py

# Create production environment file
cp .env.example .env
nano .env

# Build and start the production container in background
docker compose up -d --build
```
The app runs on port `8000`. You can configure Caddy or Nginx with Let's Encrypt for automatic HTTPS:
```caddy
trip.yourdomain.com {
    reverse_proxy localhost:8000
}
```

---

## 📱 Installing on Mobile Phones (Crew App Experience)

The frontend is fully mobile-optimized with a dark obsidian & graphite craft aesthetic, bottom navigation, and touch-friendly chips.

Once live, send the link to Parichay, Srujan, Nitish, and Prajwal:
* **iOS (Safari):** Open the link ➔ Tap **Share** icon (box with up arrow) ➔ Tap **Add to Home Screen**.
* **Android (Chrome):** Open the link ➔ Tap **Three dots** (top right) ➔ Tap **Install App** or **Add to Home screen**.

The app opens full-screen without URL bars, looking and behaving like a native iOS/Android application.
