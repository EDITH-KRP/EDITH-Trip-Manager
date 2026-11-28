from pathlib import Path
from contextlib import asynccontextmanager
from collections import defaultdict, deque
from datetime import datetime, date, timezone
from urllib.parse import urlparse
import asyncio
import os
import posixpath
import re
import time
import urllib.request
from fastapi import FastAPI, Request, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import connect_to_db, close_db_connection, get_database, ObjectId
from app.security import hash_password
from app.routes import auth, admin, groups, expenses, kitty, notifications, demo
from app.routes.kitty import ensure_group_contributions
from app.services.notifications import send_bulk_notifications


@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_to_db()
    db = get_database()

    # Create optimized database indexes
    await db.users.create_index("email", unique=True)
    await db.groups.create_index("group_code", unique=True)
    await db.memberships.create_index([("group_id", 1), ("user_id", 1)], unique=True)
    await db.contributions.create_index([("group_id", 1), ("month_index", 1), ("user_id", 1)], unique=True)
    await db.contributions.create_index([("group_id", 1), ("utr_reference", 1)], sparse=True)
    await db.kitty_transactions.create_index([("group_id", 1), ("created_at", -1)])
    await db.expenses.create_index([("group_id", 1), ("expense_date", -1)])
    await db.settlements.create_index([("group_id", 1), ("status", 1)])
    await db.audit_logs.create_index([("timestamp", -1)])
    await db.notifications.create_index([("recipient_user_id", 1), ("created_at", -1)])

    # Bootstrap the 4 official EDITH crew members and group
    now = datetime.now(timezone.utc)
    crew = [
        {"name": "Prajwal", "email": "prajwal@edith.travel", "role": "admin", "password": "Prajwal784"},
        {"name": "Parichay", "email": "parichay@edith.travel", "role": "member", "password": "Parichay392"},
        {"name": "Srujan", "email": "srujan@edith.travel", "role": "member", "password": "Srujan516"},
        {"name": "Nitish", "email": "nitish@edith.travel", "role": "member", "password": "Nitish628"},
    ]

    user_map = {}
    for member in crew:
        user = await db.users.find_one({"email": member["email"]})
        if not user:
            res = await db.users.insert_one({
                "name": member["name"],
                "email": member["email"],
                "phone": None,
                "password_hash": hash_password(member["password"]),
                "role": member["role"],
                "is_active": True,
                "created_at": now,
                "must_change_password": False,
                "token_version": 0,
            })
            user = await db.users.find_one({"_id": res.inserted_id})
        user_map[member["name"]] = user

    # Ensure group EDITH-TRIP-01 exists
    group = await db.groups.find_one({"group_code": "EDITH-TRIP-01"})
    if not group:
        prajwal_user = user_map.get("Prajwal")
        prajwal_id = str(prajwal_user["_id"]) if prajwal_user else "admin"
        res = await db.groups.insert_one({
            "name": "EDITH Annual Trip",
            "group_code": "EDITH-TRIP-01",
            "monthly_contribution": 2000,
            "duration_months": 12,
            "start_date": now,
            "custody_holder_name": "Prajwal",
            "currency": "INR",
            "created_by": prajwal_id,
            "trip_destination": "Manali & Spiti Valley",
            "trip_start_date": "2027-04-15",
            "trip_end_date": "2027-04-25",
            "planned_trip_budget": 96000,
            "trip_notes": "Official 4-member road trip through Himachal & Ladakh.",
            "trip_stops": [
                {"stop_number": 1, "destination_name": "Delhi", "arrival_date": "2027-04-15", "nights": 1, "transit_mode": "flight"},
                {"stop_number": 2, "destination_name": "Manali", "arrival_date": "2027-04-16", "nights": 3, "transit_mode": "van"},
                {"stop_number": 3, "destination_name": "Kaza / Spiti", "arrival_date": "2027-04-19", "nights": 4, "transit_mode": "suv"},
                {"stop_number": 4, "destination_name": "Shimla", "arrival_date": "2027-04-23", "nights": 2, "transit_mode": "suv"}
            ],
            "trip_title": "EDITH Northern Expedition",
            "is_active": True,
            "created_at": now,
        })
        group = await db.groups.find_one({"_id": res.inserted_id})

    # Link all 4 members to EDITH-TRIP-01
    group_id_str = str(group["_id"])
    for name, user in user_map.items():
        uid_str = str(user["_id"])
        membership = await db.memberships.find_one({"group_id": group_id_str, "user_id": uid_str})
        if not membership:
            await db.memberships.insert_one({
                "group_id": group_id_str,
                "user_id": uid_str,
                "role": user.get("role", "member"),
                "joined_at": now,
                "is_active": True,
            })

    # Ensure 12-month savings kitty schedules exist for all 4 members
    await ensure_group_contributions(db, group)

    # Start background keep-alive and automated reminder workers
    bg_tasks = []
    if settings.keep_alive_enabled:
        bg_tasks.append(asyncio.create_task(keep_alive_worker()))
    bg_tasks.append(asyncio.create_task(automated_reminder_worker()))

    yield

    for task in bg_tasks:
        task.cancel()
    if bg_tasks:
        await asyncio.gather(*bg_tasks, return_exceptions=True)
    await close_db_connection()


async def keep_alive_worker():
    """
    Background worker that runs every 10 minutes to keep Supabase and Render 100% active.
    Cluster-coordinated via try_claim_slot so load-balanced workers never duplicate self-pings.
    """
    while True:
        try:
            await asyncio.sleep(600)
            db = get_database()
            # Keep Postgres compute warm
            await db.users.find_one({})

            now = datetime.now(timezone.utc)
            slot = f"keepalive_{now.strftime('%Y-%m-%dT%H')}_{now.minute // 10}"
            app_url = (
                settings.render_external_url
                or settings.app_url
                or os.getenv("RENDER_EXTERNAL_URL")
                or os.getenv("APP_URL")
            )
            if app_url and await db.try_claim_slot(slot):
                await db.prune_ephemeral_records()
                target_url = f"{app_url.rstrip('/')}/health"
                parsed = urlparse(target_url)
                if parsed.scheme in ("http", "https") and parsed.netloc:
                    def _ping():
                        req = urllib.request.Request(target_url, headers={"User-Agent": "EDITH-KeepAlive/2.0"})
                        with urllib.request.urlopen(req, timeout=10):  # nosec B310
                            pass
                    await asyncio.to_thread(_ping)
            elif not app_url and await db.try_claim_slot(slot):
                await db.prune_ephemeral_records()
        except asyncio.CancelledError:
            break
        except Exception:
            pass


async def automated_reminder_worker():
    """
    Background worker running on a daily interval to send contribution reminders
    for pending savings. Uses cluster slot claiming so load-balanced instances never double-SMS.
    """
    while True:
        try:
            await asyncio.sleep(86400)
            db = get_database()
            now = datetime.now(timezone.utc)
            daily_slot = f"daily_sms_{now.strftime('%Y-%m-%d')}"
            if not await db.try_claim_slot(daily_slot):
                continue

            groups_cursor = db.groups.find({"is_active": True})
            async for grp in groups_cursor:
                start = grp.get("start_date")
                if isinstance(start, str):
                    try: start = datetime.fromisoformat(start.replace("Z", "+00:00"))
                    except Exception: start = now
                elif not isinstance(start, (datetime, date)):
                    start = now
                month_index = max(1, min(grp.get("duration_months", 12), (now.year - start.year) * 12 + now.month - start.month + 1))

                pending_cursor = db.contributions.find({
                    "group_id": str(grp["_id"]),
                    "month_index": month_index,
                    "status": {"$in": ["pending", "rejected"]},
                })
                pending_rows = await pending_cursor.to_list()
                if not pending_rows:
                    continue
                user_ids = [c["user_id"] for c in pending_rows]
                users_cursor = db.users.find({"_id": {"$in": user_ids}})
                user_lookup = {str(u["_id"]): u async for u in users_cursor}

                batch_items = []
                for c in pending_rows:
                    user = user_lookup.get(c["user_id"])
                    if user and user.get("phone"):
                        due_val = c.get("due_date")
                        if hasattr(due_val, "strftime"):
                            due_str = due_val.strftime("%d-%b")
                        elif isinstance(due_val, str) and len(due_val) >= 10:
                            due_str = due_val[:10]
                        else:
                            due_str = "10th"
                        batch_items.append({
                            "recipient_user_id": c["user_id"],
                            "phone_number": user.get("phone"),
                            "template_name": "EDT_REMINDER_01",
                            "variables": {
                                "member_name": user.get("name", "Member"),
                                "amount": c.get("amount_due", 2000),
                                "month_cycle": c.get("cycle_month", f"Month {month_index}"),
                                "due_date": due_str,
                                "custodian_vpa": grp.get("custody_holder_name", "Prajwal"),
                            },
                        })
                if batch_items:
                    await send_bulk_notifications(db, batch_items)
        except asyncio.CancelledError:
            break
        except Exception:
            pass


app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    description="Private group trip savings, multi-destination itinerary, and expense ledger.",
    lifespan=lifespan,
    docs_url=None if settings.environment == "production" else "/docs",
    redoc_url=None if settings.environment == "production" else "/redoc",
    openapi_url=None if settings.environment == "production" else "/openapi.json",
)

_SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]]{1,253}$")
_LOGIN_FAIL_WINDOW: dict[str, deque[float]] = defaultdict(deque)
_DEMO_RATE_WINDOW: dict[str, deque[float]] = defaultdict(deque)
_MAX_REQUEST_BYTES = 2 * 1024 * 1024  # 2 MB cap (prevents multipart/JSON DoS)


def _prune_window(bucket: deque[float], now_ts: float, window_sec: float) -> None:
    cutoff = now_ts - window_sec
    while bucket and bucket[0] < cutoff:
        bucket.popleft()


# Cloudflare Zero Trust / Access Middleware (inner to security firewall)
@app.middleware("http")
async def cloudflare_access_middleware(request: Request, call_next):
    if settings.cloudflare_access_enabled:
        path = posixpath.normpath(request.scope.get("path", "/"))
        # Exclude public probes, portfolio static assets, and health checks
        if not path.startswith(("/health", "/docs", "/openapi.json", "/redoc", "/css", "/js", "/img")):
            cf_email = request.headers.get("Cf-Access-Authenticated-User-Email")
            if not cf_email:
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "Cloudflare Access verification required"},
                )
    return await call_next(request)


@app.middleware("http")
async def security_firewall_and_headers_middleware(request: Request, call_next):
    # 1. Mitigate CVE-2026-48710 (BadHost header confusion) & CVE-2026-48818 (UNC/traversal StaticFiles paths)
    host_hdr = (request.headers.get("host") or "").strip()
    if host_hdr and not _SAFE_HOST_RE.match(host_hdr):
        return JSONResponse(status_code=400, content={"detail": "Invalid Host header"})

    raw_path_bytes = request.scope.get("raw_path") or request.scope.get("path", "/").encode("utf-8", "ignore")
    raw_path_str = raw_path_bytes.decode("latin-1", "ignore")
    norm_path = request.scope.get("path", "/")
    if (
        "\\" in raw_path_str
        or "%5c" in raw_path_str.lower()
        or "%00" in raw_path_str.lower()
        or "\x00" in norm_path
        or "/../" in f"{norm_path}/"
        or ".." in norm_path.split("/")
        or raw_path_str.startswith("//")
    ):
        return JSONResponse(status_code=400, content={"detail": "Invalid request path"})

    # 2. Enforce upper payload size bound
    cl_hdr = request.headers.get("content-length")
    if cl_hdr:
        try:
            if int(cl_hdr) > _MAX_REQUEST_BYTES:
                return JSONResponse(status_code=413, content={"detail": "Payload exceeds maximum allowed size"})
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "Malformed Content-Length header"})

    # 3. Rate limiting on authentication brute force & public demo calculator
    client_ip = request.client.host if request.client else "unknown"
    canonical_path = posixpath.normpath(norm_path)
    now_ts = time.monotonic()

    if len(_LOGIN_FAIL_WINDOW) > 2000:
        _LOGIN_FAIL_WINDOW.clear()
    if len(_DEMO_RATE_WINDOW) > 2000:
        _DEMO_RATE_WINDOW.clear()

    is_login = canonical_path == f"{settings.api_prefix}/auth/login" and request.method == "POST"
    if is_login:
        fail_bucket = _LOGIN_FAIL_WINDOW[client_ip]
        _prune_window(fail_bucket, now_ts, 900.0)
        if len(fail_bucket) >= 12:
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": "900"},
                content={"detail": "Too many failed login attempts. Please wait 15 minutes and try again."},
            )

    if canonical_path == f"{settings.api_prefix}/demo/plan-trip" and request.method == "POST":
        demo_bucket = _DEMO_RATE_WINDOW[client_ip]
        _prune_window(demo_bucket, now_ts, 60.0)
        if len(demo_bucket) >= 45:
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": "60"},
                content={"detail": "Demo rate limit exceeded. Please pause briefly and try again."},
            )
        demo_bucket.append(now_ts)

    response = await call_next(request)

    if is_login:
        if response.status_code == 401:
            _LOGIN_FAIL_WINDOW[client_ip].append(now_ts)
        elif response.status_code == 200:
            _LOGIN_FAIL_WINDOW.pop(client_ip, None)

    # 4. Cache-bust dynamic routes & attach OWASP HTTP security headers
    if canonical_path.startswith(("/api", "/js", "/css")) or canonical_path in ("/", "/guest", "/demo"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=(self), payment=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    if settings.environment == "production" or request.headers.get("x-forwarded-proto") == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if canonical_path not in ("/docs", "/redoc"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "font-src 'self'; "
            "connect-src 'self' http://127.0.0.1:8000 http://localhost:8000 http://127.0.0.1:5500; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'"
        )
    return response


_ALLOWED_ORIGINS = [
    origin.rstrip("/")
    for origin in {
        settings.frontend_origin,
        settings.app_url,
        settings.render_external_url,
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5500",
        "http://localhost:5500",
    }
    if origin
]

app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Cache-Control", "X-Webhook-Secret"],
)

app.include_router(auth.router, prefix=settings.api_prefix)
app.include_router(admin.router, prefix=settings.api_prefix)
app.include_router(groups.router, prefix=settings.api_prefix)
app.include_router(kitty.router, prefix=settings.api_prefix)
app.include_router(expenses.router, prefix=settings.api_prefix)
app.include_router(notifications.router, prefix=settings.api_prefix)
app.include_router(demo.router, prefix=settings.api_prefix)

# Serve static frontend files directly from FastAPI for single-service cloud deployments
frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
if frontend_dir.exists():
    css_dir = frontend_dir / "css"
    js_dir = frontend_dir / "js"
    img_dir = frontend_dir / "img"
    if css_dir.exists():
        app.mount("/css", StaticFiles(directory=str(css_dir)), name="css")
    if js_dir.exists():
        app.mount("/js", StaticFiles(directory=str(js_dir)), name="js")
    if img_dir.exists():
        app.mount("/img", StaticFiles(directory=str(img_dir)), name="img")

    @app.get("/", include_in_schema=False)
    @app.get("/guest", include_in_schema=False)
    @app.get("/demo", include_in_schema=False)
    async def serve_index():
        return FileResponse(str(frontend_dir / "index.html"))


@app.get("/health")
@app.get("/api/v1/health")
async def health():
    db = get_database()
    db_ok = True
    try:
        # Actively queries database to keep Supabase connection and compute active
        await db.users.find_one({})
    except Exception:
        db_ok = False

    return {
        "status": "healthy" if db_ok else "degraded",
        "service": settings.app_name,
        "database": "supabase_postgresql" if db.is_supabase else "local_sqlite",
        "is_supabase": db.is_supabase,
        "environment": settings.environment,
        "database_connected": db_ok,
        "database_error": None if db.is_supabase else db.connection_error,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/v1/info")
async def info():
    db = get_database()
    return {
        "application": settings.app_name,
        "version": "2.0.0",
        "database": "Supabase PostgreSQL" if db.is_supabase else "Local SQLite (data/edith.db)",
        "database_mode": "supabase_postgresql" if db.is_supabase else "local_sqlite",
        "is_supabase": db.is_supabase,
        "database_error": None if db.is_supabase else db.connection_error,
        "environment": settings.environment,
        "docs": "/docs",
    }
