import hmac
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from app.config import settings
from app.database import get_database
from app.dependencies import require_admin
from app.schemas import TestSmsRequest
from app.services.notifications import get_sms_gateway_status, resolve_sms_provider, send_notification

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("/status")
async def sms_gateway_status(admin=Depends(require_admin)):
    """Returns live SMS gateway settings, TextBee device health, and recent delivery status."""
    db = get_database()
    gw = await get_sms_gateway_status()
    recent_raw = await db.notifications.find({}).sort("created_at", -1).limit(5).to_list()
    recent = []
    for r in recent_raw:
        ts = r.get("created_at")
        recent.append({
            "id": str(r["_id"]),
            "phone": r.get("phone_number") or r.get("recipient_phone"),
            "template": r.get("template_name"),
            "status": r.get("status"),
            "error_detail": r.get("error_detail"),
            "provider_message_id": r.get("provider_message_id"),
            "created_at": ts.isoformat() if hasattr(ts, "isoformat") else str(ts or ""),
        })
    return {**gw, "recent_logs": recent}


@router.post("/test")
async def send_test_sms(payload: TestSmsRequest, admin=Depends(require_admin)):
    """Sends a live test SMS immediately using the active gateway (e.g. TextBee send-bulk-sms)."""
    db = get_database()
    provider = resolve_sms_provider()
    doc = await send_notification(
        db=db,
        recipient_user_id=str(admin["_id"]),
        phone_number=payload.phone,
        template_name="EDT_TEST_00",
        variables={"message": payload.message},
    )
    simulated = not settings.sms_enabled or provider == "simulation"
    return {
        "status": doc.get("status"),
        "provider": provider,
        "simulated": simulated,
        "provider_message_id": doc.get("provider_message_id"),
        "error_detail": doc.get("error_detail"),
        "message": (
            f"Simulation mode active (set SMS_ENABLED=true in Render to send real SMS)."
            if simulated
            else (
                f"Test SMS failed: {doc.get('error_detail')}"
                if doc.get("status") == "failed"
                else f"Test SMS queued via {provider} ({doc.get('provider_message_id')})!"
            )
        ),
    }


@router.get("/history")
async def list_notification_history(
    limit: int = Query(default=50, ge=1, le=200),
    admin=Depends(require_admin),
):
    """Admin view of recently dispatched SMS and app alerts."""
    db = get_database()
    cursor = db.notifications.find({}).sort("created_at", -1).limit(limit)

    logs = []
    async for item in cursor:
        item["id"] = str(item.pop("_id"))
        if "created_at" in item and item["created_at"]:
            item["created_at"] = item["created_at"].isoformat()
        logs.append(item)

    return {"notifications": logs, "count": len(logs)}


@router.post("/webhook")
async def sms_gateway_webhook(request: Request):
    """
    Receives authenticated delivery report callbacks from SMS gateways.
    Requires a configured WEBHOOK_SECRET verified via constant-time comparison.
    """
    expected = (settings.webhook_secret or "").strip()
    supplied = (request.headers.get("X-Webhook-Secret") or "").strip()
    if not expected or not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=403, detail="Invalid or unconfigured webhook signature")

    db = get_database()
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Invalid webhook payload")

    raw_id = body.get("request_id") or body.get("message_id")
    provider_id = str(raw_id).strip()[:64] if raw_id else ""
    raw_status = str(body.get("status") or "").strip().lower()[:32]

    if provider_id:
        mapped_status = "delivered" if "deliv" in raw_status else "failed"
        sanitized_cb = {
            "provider_id": provider_id,
            "status": raw_status or mapped_status,
        }
        await db.notifications.update_one(
            {"provider_message_id": provider_id},
            {"$set": {"status": mapped_status, "gateway_response": sanitized_cb}},
        )

    return {"status": "received"}
