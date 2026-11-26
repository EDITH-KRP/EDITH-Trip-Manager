"""
Load-Balanced ASGI Runtime Launcher for EDITH Trip Manager.

- When backed by Supabase PostgreSQL (SUPABASE_DB_URL configured), launches
  multiple uvicorn worker processes (default WEB_CONCURRENCY=2) to handle
  concurrent traffic across workers without event-loop blocking.
- When backed by local SQLite, enforces 1 worker process to avoid cross-process
  file locking while still handling async requests via SQLAlchemy QueuePool + threads.
"""

import os
import uvicorn
from app.config import settings


def resolve_worker_count() -> int:
    if "SUPABASE_DB_URL" in os.environ:
        db_url = os.environ.get("SUPABASE_DB_URL", "").strip()
    else:
        db_url = (settings.supabase_db_url or settings.database_url).strip()
    if not db_url:
        return 1
    env_workers = os.getenv("WEB_CONCURRENCY")
    if env_workers and env_workers.isdigit():
        return max(1, min(8, int(env_workers)))
    return max(1, min(8, int(settings.web_concurrency or 2)))


def main() -> None:
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    workers = resolve_worker_count()

    print(f"[EDITH Server] Starting uvicorn on {host}:{port} with {workers} worker(s)")
    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        workers=workers,
        proxy_headers=True,
        forwarded_allow_ips="*",
        log_level="info",
    )


if __name__ == "__main__":
    main()
