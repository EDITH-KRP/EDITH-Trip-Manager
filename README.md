<div align="center">

<img src="frontend/img/hero-himalayas.jpg" alt="EDITH Trip Manager Monochrome Showcase" width="100%" />

<br />
<br />

# EDITH TRIP MANAGER

**Private Group Travel Treasury · Itemized OCR Expense Splitter · Safar India AI Planner**

*A full-stack fintech and travel coordination platform built with FastAPI, PostgreSQL/SQLite WAL, Gemini Vision OCR, TextBee Android SIM SMS automation, and a monochrome Apple-inspired UI.*

<p>
  <img src="https://img.shields.io/badge/Python-3.12%2B-111111?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/FastAPI-ASGI%20Multi--Worker-111111?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/PostgreSQL-Supabase%20%2B%20SQLite%20WAL-111111?style=for-the-badge&logo=postgresql&logoColor=white" alt="PostgreSQL and SQLite" />
  <img src="https://img.shields.io/badge/Safar%20AI-Gemini%20Vision%20OCR-111111?style=for-the-badge&logo=googlegemini&logoColor=white" alt="Safar AI and Gemini Vision" />
  <img src="https://img.shields.io/badge/Security-Argon2id%20%C2%B7%20HS256%20%C2%B7%20CSP-111111?style=for-the-badge" alt="Security Hardened" />
</p>

<p>
  <a href="#-portfolio--sandbox-routes">Live Routes</a> ·
  <a href="#-core-capabilities">Capabilities</a> ·
  <a href="#-architecture">Architecture</a> ·
  <a href="#-security--hardening">Security</a> ·
  <a href="#-quick-start">Quick Start</a> ·
  <a href="#-project-structure">Project Structure</a>
</p>

</div>

---

## 🎯 Portfolio & Sandbox Routes

Explore the application safely without signing in or modifying production records:

| Route | Purpose | Data Isolation |
| :--- | :--- | :--- |
| **`/guest`** | Apple-inspired monochrome showcase & stateless **Safar India AI Trip Calculator** | Zero login, zero DB writes |
| **`/demo`** | Full interactive browser sandbox with live **Demo Admin ↔ Demo Member** role switching | 100% in-memory sandbox store |
| **`/`** | Private group crew workspace (authentication required) | Tab-scoped `sessionStorage` JWT |
| **`/health`** | Live runtime & PostgreSQL/SQLite diagnostics (with sanitized error reporting) | Read-only status probe |

> Default Render blueprint target: `https://edith-trip-manager.onrender.com/guest` & `https://edith-trip-manager.onrender.com/demo` (see [`render.yaml`](render.yaml)).

---

## ✨ Core Capabilities

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="frontend/img/showcase-studio.jpg" alt="EDITH Monochrome Studio Interface" width="100%" />
      <h3>01 · Dual-Ledger Travel Treasury</h3>
      <p>
        Strictly isolates collective monthly savings inflows (<code>contributions</code>) and shared advance disbursements (<code>kitty_transactions</code>) from personal out-of-pocket expenses—so pooled deposits never distort personal IOUs.
      </p>
      <ul>
        <li>12-month recurring savings schedule with UTR submission, verification, rejection &amp; direct admin collection</li>
        <li>Immutable compensating reversals &amp; physical bank balance custodian reconciliation</li>
        <li>Privacy-preserving schedule views scoped by role (Admin vs. Crew Member)</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <img src="frontend/img/sample-receipt.jpg" alt="Monochrome Café Bill OCR Sample" width="100%" />
      <h3>02 · Itemized OCR &amp; Debt Minimization</h3>
      <p>
        Compresses receipt images client-side to lightweight JPEGs (<code>720px</code>) before upload, extracts dish line items via <b>Gemini Vision</b> (or text parser fallback), and distributes tax proportionally per diner.
      </p>
      <ul>
        <li>Equal, custom amount, percentage, and dish-level itemized splits</li>
        <li>Greedy creditor/debtor matching for <b>minimum cash-flow settlements</b></li>
        <li>Two-phase settlement flow (<code>proposed</code> → receiver/admin <code>confirmed</code>) with reversible audit log</li>
      </ul>
    </td>
  </tr>
</table>

### 03 · Safar India AI Planner & Route Editor
- Generates city-to-destination cost breakdowns (return travel, local transport, twin-sharing stays, meals, permits, and an 8% buffer) across **Budget**, **Balanced**, and **Comfort** tiers.
- Returns affordable **reverse-budget alternatives** tailored to the target group budget, and applies chosen routes directly to the shared itinerary with automatic destination synchronization.

### 04 · Zero-Cost Android SIM SMS & Alerts
- Supports **TextBee** (`/api/v1/gateway/send-bulk-sms`), **SMS Gate**, **Telegram Bot**, **1-click WhatsApp pre-filled links**, and local simulation mode (`SMS_ENABLED=false`).
- Coordinates automated daily due reminders via PostgreSQL advisory locks (`pg_advisory_xact_lock`) and prunes expired `worker_slot` markers (`>48h`) and aged logs (`>90d`) automatically.

---

## 🏗 Architecture

```mermaid
flowchart LR
  UI["Monochrome Web PWA\n(boot.js · demo.js · app.js)"] --> FW["Security Firewall Middleware\nCSP · Host/Path Guard · Rate Limiter"]
  FW --> API["FastAPI ASGI (Multi-Worker)\nJWT RBAC · Safar AI · Splitter · /demo"]
  API --> DB[("Supabase PostgreSQL\npg_advisory_xact_lock\n+ SQLite WAL Fallback")]
  API --> AI["Gemini Vision & Trip AI\n(Header API Auth)"]
  API --> SMS["TextBee Android SIM / Telegram\nCluster-Locked Reminders"]
```

---

## 🛡 Security & Hardening

- **Authentication & JWT Revocation:** Argon2id password hashing (`pwdlib`), strict `HS256` verification with header algorithm & `iss` allowlisting, local CSPRNG `data/.jwt_secret` key generation fallback when env `SECRET_KEY` is unset/placeholder, and per-user `token_version` rotation that revokes prior JWTs immediately upon password change.
- **Session Hygiene:** Active tokens stay strictly inside tab-scoped `sessionStorage` (no persistent `localStorage` auto-login), paired with pre-paint anti-flash boot routing ([`boot.js`](frontend/js/boot.js)) and `Cache-Control: no-store` headers.
- **XSS & Injection Defenses:** Zero inline HTML `onclick` handlers (`data-action` delegation), strict `Content-Security-Policy` (`script-src 'self'`), backend + client raster image validation rejecting SVG/HTML/remote SSRF URIs, and SQL table/identifier allowlisting in [`database.py`](app/database.py).
- **Edge & Abuse Controls:** Host-header & traversal/UNC path blocking, `2 MB` request payload cap, sliding-window rate limits on `/auth/login` and `/demo/plan-trip`, `X-Webhook-Secret` constant-time verification on notification callbacks, and non-root multi-stage container execution.

---

## 🚀 Quick Start

### 1. Local Setup (Zero Configuration — Uses SQLite WAL)

```bash
git clone https://github.com/EDITH-KRP/EDITH-Trip-Manager.git
cd EDITH-Trip-Manager

# Install dependencies
pip install -r requirements.txt

# Configure local environment (optional; runs on SQLite WAL out of the box)
cp .env.example .env

# Start ASGI server (serves UI & API on http://127.0.0.1:8000)
python -m app.server
```

On Windows, you can also double-click [`start.bat`](start.bat).  
Open **`http://127.0.0.1:8000/guest`** (Portfolio Showcase), **`/demo`** (Sandbox), or **`/`** (Crew Login configured via `.env`).

### 2. Automated Tests & Database Maintenance

```bash
# Run the full 156-check end-to-end feature & security suite (no __pycache__ left behind)
python -B -u edith_tests/test_all_features_e2e.py

# Reset transactional tables cleanly & compact SQLite storage
python -B scripts/clean_production_data.py
```

---

<details>
<summary><b>☁️ Environment Variables, Supabase PostgreSQL & Cloud Deployment Guide</b></summary>

### Environment Configuration ([`.env.example`](.env.example))
- `SECRET_KEY`: Random 32+ character string for HS256 JWT signing (auto-generated on Render via [`render.yaml`](render.yaml)).
- `SUPABASE_DB_URL`: IPv4 Session/Transaction Pooler URI from Supabase (`postgresql://postgres.[REF]:[PASSWORD]@aws-[0|1]-[REGION].pooler.supabase.com:5432/postgres`). Leave blank for local SQLite (`data/edith.db`).
- `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`: Initial crew administrator bootstrap values.
- `GEMINI_API_KEY`: Optional Google AI Studio / Express key enabling live Gemini route suggestions and bill photo OCR.
- `SMS_ENABLED`, `SMS_PROVIDER`, `TEXTBEE_API_KEY`, `TEXTBEE_DEVICE_ID`: Optional Android SIM SMS automation settings (`WEBHOOK_SECRET` secures `/api/v1/notifications/webhook`).

### Supabase Initialization
1. Create a PostgreSQL project on [Supabase](https://supabase.com).
2. Run [`supabase_schema.sql`](supabase_schema.sql) inside the Supabase SQL Editor to create all tables cleanly.
3. Paste your Session Pooler URI into `SUPABASE_DB_URL` and confirm `/health` reports `"database": "supabase_postgresql"`.

### Render.com & Docker Deployment
- **Render Blueprint:** Connect your fork on [Render](https://render.com) using [`render.yaml`](render.yaml) (`pip install -r requirements.txt` -> `python -m app.server`).
- **GitHub Actions Keep-Alive:** [`keep-alive.yml`](.github/workflows/keep-alive.yml) pings `/health` every 14 minutes alongside `keep_alive_worker()` in [`main.py`](app/main.py).
- **Docker Compose + Nginx:**
  ```bash
  docker compose up -d --build
  ```
  Runs two `uvicorn` workers behind hardened [`nginx.conf`](nginx.conf) with least-connections load balancing on port `8000`.

</details>

---

## 📂 Project Structure

```text
edith-trp/
├── app/
│   ├── routes/                  # Modular FastAPI routers (auth, admin, groups, kitty, expenses, notifications, demo)
│   ├── services/                # Safar AI & Gemini OCR planner, audit trail ledger, TextBee/SMS/Telegram dispatch
│   ├── config.py                # Pydantic settings (.env)
│   ├── database.py              # Thread-safe PostgreSQL & SQLite WAL adapter + pruning + identifier validation
│   ├── dependencies.py          # JWT Bearer & role guards (with token_version check)
│   ├── main.py                  # ASGI app, security firewall middleware, CSP, static hosting & workers
│   ├── schemas.py               # Input & raster image URI Pydantic validators
│   ├── security.py              # Argon2id hashing & hardened HS256 JWT helpers
│   └── server.py                # Auto-scaled uvicorn worker launcher
├── frontend/
│   ├── css/style.css            # Pure black & grey monochrome theme + Apple scroll motion + bottom sheet UI
│   ├── img/                     # Compressed showcase assets (hero-himalayas, showcase-studio, sample-receipt)
│   ├── js/
│   │   ├── boot.js              # Pre-paint route detection & legacy session cleanup
│   │   ├── demo.js              # Isolated in-browser Demo VM (Admin & Member simulation)
│   │   └── app.js               # Delegated SPA client, bill compressor & IntersectionObserver choreography
│   └── index.html               # Accessible SPA shell for /, /guest, and /demo
├── edith_tests/
│   └── test_all_features_e2e.py # 156-check live server, ledger, security & regression suite
├── scripts/
│   └── clean_production_data.py # Production reset & SQLite VACUUM utility
├── .github/workflows/
│   └── keep-alive.yml           # Scheduled health ping workflow
├── docker-compose.yml           # Load-balanced container stack
├── Dockerfile                   # Multi-stage non-root runtime image
├── nginx.conf                   # Hardened reverse proxy config
├── render.yaml                  # Render production deployment blueprint
├── requirements.txt             # Patched Python dependencies
├── start.bat                    # One-click Windows local runner
└── supabase_schema.sql          # Relational PostgreSQL DDL schema
```
