import asyncio
import base64
import json
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from app.config import settings

# Approved Indian TRAI DLT / Message Templates
DLT_TEMPLATES = {
    "EDT_REMINDER_01": {
        "template_id": "1107168920192837461",
        "format": "EDITH TRP: Dear {member_name}, your monthly trip contribution of Rs {amount} for {month_cycle} is due on {due_date}. Please pay via UPI to {custodian_vpa}. - EDITH",
    },
    "EDT_VERIFIED_02": {
        "template_id": "1107168920192837462",
        "format": "EDITH TRP: Hi {member_name}, your trip contribution of Rs {amount} with Ref {utr} has been verified and added to the Kitty. Current Total: Rs {total}. - EDITH",
    },
    "EDT_REJECTED_03": {
        "template_id": "1107168920192837463",
        "format": "EDITH TRP: Hi {member_name}, your submission for Rs {amount} could not be verified. Reason: {reason}. Please update in the app. - EDITH",
    },
    "EDT_EXPENSE_04": {
        "template_id": "1107168920192837464",
        "format": "EDITH TRP: {payer_name} paid Rs {amount} for {title}. Your share is Rs {share}. Check details in EDITH App. - EDITH",
    },
    "EDT_SETTLE_05": {
        "template_id": "1107168920192837465",
        "format": "EDITH TRP: Settlement of Rs {amount} from {debtor_name} to {creditor_name} has been confirmed. Balance updated. - EDITH",
    },
    "EDT_ITINERARY_06": {
        "template_id": "1107168920192837466",
        "format": "EDITH TRP: Trip Itinerary updated by Admin. Destination: {destination}. Check app for transit and stay details. - EDITH",
    },
}


def format_indian_e164(phone: Optional[str]) -> Optional[str]:
    """Extracts last 10 digits and returns E.164 +91XXXXXXXXXX format."""
    if not phone:
        return None
    digits = "".join(filter(str.isdigit, str(phone)))[-10:]
    if len(digits) != 10:
        return None
    return f"+91{digits}"


def resolve_sms_provider() -> str:
    """Determines active notification provider (supports free Android SIM gateways & Telegram)."""
    mode = (settings.sms_provider or "auto").strip().lower()
    if mode != "auto":
        return mode
    if settings.textbee_api_key:
        return "textbee"
    if settings.sms_gate_username and settings.sms_gate_password:
        return "smsgate"
    if settings.sms_gateway_api_key and settings.sms_gateway_api_key != "your_dlt_sms_api_key_here":
        return "fast2sms"
    if settings.telegram_bot_token and settings.telegram_chat_id:
        return "telegram"
    return "simulation"


async def _post_json(url: str, payload: dict[str, Any], hdrs: dict[str, str]) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "EDITH-Trip-Manager/2.0",
            **hdrs,
        },
        method="POST",
    )

    def _send():
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {"ok": True}
        except urllib.error.HTTPError as he:
            detail = he.read().decode("utf-8", "ignore")[:300]
            raise RuntimeError(f"HTTP {he.code} from {url}: {detail or he.reason}") from he

    return await asyncio.to_thread(_send)


async def send_notification(
    db: Any,
    recipient_user_id: str,
    phone_number: Optional[str],
    template_name: str,
    variables: dict[str, Any],
) -> dict:
    """
    Constructs a notification message, logs it in notifications table, and dispatches
    via configured free Android SIM SMS (TextBee / SMS Gate), free Telegram Bot, Fast2SMS,
    or simulation fallback.
    """
    tmpl = DLT_TEMPLATES.get(template_name)
    if not tmpl:
        raise ValueError(f"Unknown DLT template: {template_name}")

    try:
        message_body = tmpl["format"].format(**variables)
    except KeyError as e:
        message_body = f"Notification ({template_name}): missing variable {e}"

    notification_id = str(uuid.uuid4())
    provider_id = f"SIM-{notification_id[:8]}"
    dispatch_status = "delivered"
    error_detail = None
    channel = "sms"

    provider = resolve_sms_provider()
    e164_phone = format_indian_e164(phone_number)
    ten_digit = e164_phone[-10:] if e164_phone else None

    if settings.sms_enabled and provider != "simulation":
        try:
            tb_key = (settings.textbee_api_key or "").strip()
            tb_device = (settings.textbee_device_id or "").strip()
            sg_user = (settings.sms_gate_username or "").strip()
            sg_pass = (settings.sms_gate_password or "").strip()
            f2s_key = (settings.sms_gateway_api_key or "").strip()
            tg_tok = (settings.telegram_bot_token or "").strip()
            tg_chat = (settings.telegram_chat_id or "").strip()

            if provider == "textbee" and tb_key and e164_phone:
                body: dict[str, Any] = {
                    "recipients": [e164_phone],
                    "message": message_body,
                }
                if tb_device:
                    body["deviceId"] = tb_device
                resp = await _post_json(
                    "https://api.textbee.dev/api/v1/gateway/send-sms",
                    body,
                    {"x-api-key": tb_key},
                )
                provider_id = str(resp.get("data", {}).get("_id") or resp.get("id") or f"TB-{notification_id[:8]}")
                dispatch_status = "sent"
            elif provider == "smsgate" and sg_user and sg_pass and e164_phone:
                creds = base64.b64encode(f"{sg_user}:{sg_pass}".encode()).decode()
                resp = await _post_json(
                    settings.sms_gate_url,
                    {"textMessage": {"text": message_body}, "phoneNumbers": [e164_phone]},
                    {"Authorization": f"Basic {creds}"},
                )
                provider_id = str(resp.get("id") or f"SG-{notification_id[:8]}")
                dispatch_status = "sent"
            elif provider == "fast2sms" and f2s_key and ten_digit:
                if settings.sms_entity_id:
                    payload_data = {
                        "route": "dlt",
                        "sender_id": settings.sms_sender_id,
                        "message": tmpl["template_id"],
                        "variables_values": "|".join(str(v) for v in variables.values()),
                        "flash": 0,
                        "numbers": ten_digit,
                    }
                else:
                    payload_data = {
                        "route": "q",
                        "message": message_body,
                        "language": "english",
                        "flash": 0,
                        "numbers": ten_digit,
                    }
                resp = await _post_json(
                    settings.sms_gateway_url,
                    payload_data,
                    {"authorization": f2s_key},
                )
                provider_id = str(resp.get("request_id") or f"F2S-{notification_id[:8]}")
                dispatch_status = "sent"
            elif provider == "telegram" and tg_tok and tg_chat:
                channel = "telegram"
                resp = await _post_json(
                    f"https://api.telegram.org/bot{tg_tok}/sendMessage",
                    {"chat_id": tg_chat, "text": message_body},
                    {},
                )
                provider_id = f"TG-{resp.get('result', {}).get('message_id', notification_id[:8])}"
                dispatch_status = "sent"
            elif ten_digit:
                print(f"[SMS Simulation] Sent to +91-{ten_digit}: {message_body}")
        except Exception as exc:
            dispatch_status = "failed"
            error_detail = str(exc)
            print(f"[{provider} Dispatch Error] {exc}")
    elif ten_digit:
        print(f"[SMS Simulation] Sent to +91-{ten_digit}: {message_body}")

    # Optional mirror to Telegram group if SMS ran via SIM gateway and Telegram bot is also configured
    if settings.sms_enabled and provider in ("textbee", "smsgate") and settings.telegram_bot_token and settings.telegram_chat_id:
        try:
            await _post_json(
                f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
                {"chat_id": settings.telegram_chat_id, "text": message_body},
                {},
            )
        except Exception:
            pass

    doc = {
        "recipient_user_id": str(recipient_user_id),
        "channel": channel,
        "recipient_phone": phone_number,
        "phone_number": phone_number,
        "template_name": template_name,
        "template_id": tmpl["template_id"],
        "message_text": message_body,
        "message_body": message_body,
        "status": dispatch_status,
        "provider_message_id": provider_id,
        "error_detail": error_detail,
        "created_at": datetime.now(timezone.utc),
    }

    try:
        res = await db.notifications.insert_one(doc)
        doc["_id"] = str(res.inserted_id)
    except Exception as e:
        print(f"[Notification Store Error] {e}")

    return doc
