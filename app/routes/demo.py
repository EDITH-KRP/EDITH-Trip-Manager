from datetime import datetime, timezone
from fastapi import APIRouter
from app.database import get_database
from app.schemas import AITripPlanRequest
from app.services.ai_planner import _fallback_safar_plan

router = APIRouter(prefix="/demo", tags=["Portfolio Showcase & Demo"])


@router.get("/showcase")
async def get_public_showcase():
    """
    Public read-only showcase metadata for portfolio /guest and /demo pages.
    Exposes zero crew PII, zero credentials, and performs no database mutations.
    """
    db = get_database()
    return {
        "application": "EDITH Trip Manager",
        "version": "2.0.0",
        "edition": "Portfolio Guest Showcase & Interactive Sandbox",
        "storage_engine": "Supabase PostgreSQL" if db.is_supabase else "SQLite WAL",
        "isolated_sandbox": True,
        "highlights": [
            {
                "code": "01",
                "title": "Dual-Ledger Treasury",
                "summary": "Strictly isolates shared monthly savings kitty inflows and advances from personal out-of-pocket expense splits.",
            },
            {
                "code": "02",
                "title": "Itemized OCR & Min Cash-Flow",
                "summary": "Compresses bill photos client-side, extracts dish items, splits tax proportionally, and minimizes crew settlements.",
            },
            {
                "code": "03",
                "title": "Safar India AI Planner",
                "summary": "Calculates return transit, stays, meals, permits, and reverse-budget recommendations across Indian circuits.",
            },
            {
                "code": "04",
                "title": "Production Cloud & SIM SMS",
                "summary": "Multi-worker FastAPI ASGI, advisory worker locks, Argon2id + JWT RBAC, and zero-cost TextBee SIM automation.",
            },
        ],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/plan-trip")
async def demo_calculate_trip_plan(payload: AITripPlanRequest):
    """
    Stateless deterministic Safar India trip cost calculator for Guest & Demo visitors.
    Never writes to the database and never consumes external paid AI quotas.
    """
    return _fallback_safar_plan(
        origin_city=payload.origin_city,
        destination=payload.destination,
        days=payload.days,
        travelers=payload.travelers,
        total_budget=payload.total_budget,
        start_date=payload.start_date,
        style=payload.style,
        season=payload.season,
        preferences=payload.preferences,
    )
