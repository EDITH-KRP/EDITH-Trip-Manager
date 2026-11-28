import asyncio
import base64
from datetime import datetime, timezone
from typing import Any, Optional
import uuid

import requests

from app.config import settings

TEXTBEE_BULK_URL = "https://api.textbee.dev/api/v1/gateway/send-bulk-sms"
TEXTBEE_SINGLE_URL = "https://api.textbee.dev/api/v1/gateway/send-sms"
TEXTBEE_DEVICES_URL = "https://api.textbee.dev/api/v1/gateway/devices"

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
    "EDT_TEST_00": {
        "template_id": "1107168920192837460",
        "format": "{message}",
    },
}


def format_indian_e164(phone: Optional[str]) -> Optional[str]:
    """Extracts last 10 digits and returns E.164 +91XXXXXXXXXX format."""
    if not phone:
        return None
    raw = str(phone).strip()
    digits = "".join(filter(str.isdigit, raw))
    if raw.startswith("+") and len(digits) >= 10:
        # Preserve non-Indian E.164 numbers if explicitly given with + and not 91, default 10-digit to +91
        if len(digits) == 10:
            return f"+91{digits}"
        if digits.startswith("91") and len(digits) == 12:
            return f"+{digits}"
        return f"+{digits}"
    last10 = digits[-10:]
    if len(last10) != 10:
        return None
    return f"+91{last10}"


def resolve_sms_provider() -> str:
    """Determines active notification provider (supports free Android SIM gateways & Telegram)."""
    mode = (settings.sms_provider or "auto").strip().lower()
    if mode != "auto":
        return mode
    if (settings.textbee_api_key or "").strip():
        return "textbee"
    if (settings.sms_gate_username or "").strip() and (settings.sms_gate_password or "").strip():
        return "smsgate"
    f2s = (settings.sms_gateway_api_key or "").strip()
    if f2s and f2s != "your_dlt_sms_api_key_here":
        return "fast2sms"
    if (settings.telegram_bot_token or "").strip() and (settings.telegram_chat_id or "").strip():
        return "telegram"
    return "simulation"


def _http_json_sync(method: str, url: str, payload: Optional[dict[str, Any]], hdrs: dict[str, str], timeout: int = 12) -> dict[str, Any]:
    headers = {
        "Accept": "application/json",
        "User-Agent": "EDITH-Trip-Manager/2.0",
        **hdrs,
    }
    if payload is not None:
        headers.setdefault("Content-Type", "application/json")
    resp = requests.request(method, url, json=payload, headers=headers, timeout=timeout)
    if resp.status_code >= 400:
        detail = (resp.text or "")[:300]
        raise RuntimeError(f"HTTP {resp.status_code} from {url}: {detail or resp.reason}")
    try:
        return resp.json() if resp.text else {"ok": True}
    except Exception:
        return {"ok": True, "raw": (resp.text or "")[:200]}


async def _post_json(url: str, payload: dict[str, Any], hdrs: dict[str, str]) -> dict[str, Any]:
    return await asyncio.to_thread(_http_json_sync, "POST", url, payload, hdrs, 12)


async def _get_json(url: str, hdrs: dict[str, str]) -> dict[str, Any]:
    return await asyncio.to_thread(_http_json_sync, "GET", url, None, hdrs, 8)


async def _send_textbee_messages(messages: list[dict[str, Any]], tb_key: str, tb_device: str) -> dict[str, Any]:
    """
    Dispatches 1 or more SMS via TextBee's official /gateway/send-bulk-sms API
    (`deviceId` + `messages: [{recipients, message}]`), falling back cleanly to
    /gateway/devices/{deviceId}/send-sms or /gateway/send-sms only on 404/405.
    """
    bulk_payload: dict[str, Any] = {"messages": messages}
    if tb_device:
        bulk_payload["deviceId"] = tb_device

    try:
        resp = await _post_json(TEXTBEE_BULK_URL, bulk_payload, {"x-api-key": tb_key})
        if resp.get("success") is False:
            raise RuntimeError(str(resp.get("error") or resp.get("message") or "TextBee bulk dispatch rejected"))
        data_obj = resp.get("data") or {}
        if isinstance(data_obj, dict) and data_obj.get("failureCount", 0) > 0 and data_obj.get("successCount", 0) == 0:
            raise RuntimeError(str(resp.get("message") or data_obj.get("error") or "TextBee reported 0 successful deliveries"))
        return resp
    except RuntimeError as exc:
        err_str = str(exc)
        is_route_mismatch = ("HTTP 404" in err_str or "HTTP 405" in err_str) and len(messages) == 1
        if not is_route_mismatch:
            raise

    single = messages[0]
    single_body: dict[str, Any] = {"recipients": single["recipients"], "message": single["message"]}
    if tb_device:
        single_body["deviceId"] = tb_device
    fallback_url = f"{TEXTBEE_DEVICES_URL}/{tb_device}/send-sms" if tb_device else TEXTBEE_SINGLE_URL
    return await _post_json(fallback_url, single_body, {"x-api-key": tb_key})


async def get_sms_gateway_status() -> dict[str, Any]:
    """Returns current SMS configuration and live TextBee device connectivity status."""
    provider = resolve_sms_provider()
    tb_key = (settings.textbee_api_key or "").strip()
    tb_device = (settings.textbee_device_id or "").strip()
    status_out: dict[str, Any] = {
        "sms_enabled": bool(settings.sms_enabled),
        "provider": provider,
        "textbee_configured": bool(tb_key),
        "device_id": tb_device or None,
        "devices": [],
        "gateway_ok": False,
        "gateway_note": None,
    }
    if not settings.sms_enabled:
        status_out["gateway_note"] = "SMS_ENABLED is false (simulation mode)."
        return status_out
    if provider == "textbee" and tb_key:
        try:
            resp = await _get_json(TEXTBEE_DEVICES_URL, {"x-api-key": tb_key})
            raw_devs = resp.get("data") if isinstance(resp, dict) else []
            if isinstance(raw_devs, list):
                for d in raw_devs:
                    status_out["devices"].append({
                        "id": str(d.get("_id") or d.get("id") or ""),
                        "name": d.get("name") or d.get("model") or "Android Phone",
                        "enabled": bool(d.get("enabled", True)),
                        "last_heartbeat": d.get("lastHeartbeat"),
                        "battery": (d.get("batteryInfo") or {}).get("percentage"),
                        "sent_count": d.get("sentSMSCount"),
                    })
                matched = next((d for d in status_out["devices"] if not tb_device or d["id"] == tb_device), None)
                status_out["gateway_ok"] = bool(matched and matched.get("enabled", True))
                if not status_out["devices"]:
                    status_out["gateway_note"] = "No Android device paired in TextBee yet."
                elif tb_device and not matched:
                    status_out["gateway_note"] = f"TEXTBEE_DEVICE_ID {tb_device} not found in paired devices."
                elif matched and not matched.get("enabled"):
                    status_out["gateway_note"] = f"Device '{matched['name']}' is disabled inside TextBee app."
                else:
                    status_out["gateway_note"] = f"Ready ({matched['name']})" if matched else "Connected"
        except Exception as exc:
            status_out["gateway_note"] = f"TextBee status check failed: {exc}"
    elif provider != "simulation":
        status_out["gateway_ok"] = True
        status_out["gateway_note"] = f"Active provider: {provider}"
    return status_out


def _render_template(template_name: str, variables: dict[str, Any]) -> tuple[dict[str, Any], str]:
    tmpl = DLT_TEMPLATES.get(template_name)
    if not tmpl:
        raise ValueError(f"Unknown DLT template: {template_name}")
    try:
        message_body = tmpl["format"].format(**variables)
    except KeyError as e:
        message_body = f"Notification ({template_name}): missing variable {e}"
    return tmpl, message_body


async def send_bulk_notifications(db: Any, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Sends 1 or many notifications efficiently. When TextBee is active, batches all valid
    SMS into a single /api/v1/gateway/send-bulk-sms request matching TextBee's v1 API.
    """
    if not items:
        return []

    provider = resolve_sms_provider()
    tb_key = (settings.textbee_api_key or "").strip()
    tb_device = (settings.textbee_device_id or "").strip()
    tg_tok = (settings.telegram_bot_token or "").strip()
    tg_chat = (settings.telegram_chat_id or "").strip()

    prepared = []
    for it in items:
        tmpl, msg_body = _render_template(it["template_name"], it.get("variables") or {})
        e164_phone = format_indian_e164(it.get("phone_number"))
        prepared.append({
            **it,
            "tmpl": tmpl,
            "message_body": msg_body,
            "e164_phone": e164_phone,
            "ten_digit": e164_phone[-10:] if e164_phone else None,
        })

    # Fast batch path for TextBee (1 HTTP call for all recipients)
    if settings.sms_enabled and provider == "textbee" and tb_key:
        valid_entries = [p for p in prepared if p["e164_phone"]]
        batch_id = None
        batch_err = None
        batch_status = "sent"
        if valid_entries:
            try:
                tb_messages = [
                    {"recipients": [p["e164_phone"]], "message": p["message_body"]}
                    for p in valid_entries
                ]
                resp = await _send_textbee_messages(tb_messages, tb_key, tb_device)
                data_obj = resp.get("data") or {}
                batch_id = str(
                    data_obj.get("smsBatchId")
                    or data_obj.get("_id")
                    or resp.get("id")
                    or f"TB-{uuid.uuid4().hex[:8]}"
                )
            except Exception as exc:
                batch_status = "failed"
                batch_err = str(exc)
                print(f"[textbee Bulk Dispatch Error] {exc}")

        if batch_status == "sent" and valid_entries and tg_tok and tg_chat:
            try:
                summary_text = "\n".join(p["message_body"] for p in valid_entries)
                await _post_json(f"https://api.telegram.org/bot{tg_tok}/sendMessage", {"chat_id": tg_chat, "text": summary_text}, {})
            except Exception:
                pass

        docs_out = []
        now = datetime.now(timezone.utc)
        for p in prepared:
            if not p["e164_phone"]:
                st, err, pid = "failed", "Missing or invalid 10-digit mobile number", f"ERR-{uuid.uuid4().hex[:8]}"
            else:
                st, err, pid = batch_status, batch_err, batch_id or f"TB-{uuid.uuid4().hex[:8]}"
            doc = {
                "recipient_user_id": str(p["recipient_user_id"]),
                "channel": "sms",
                "recipient_phone": p.get("phone_number"),
                "phone_number": p.get("phone_number"),
                "template_name": p["template_name"],
                "template_id": p["tmpl"]["template_id"],
                "message_text": p["message_body"],
                "message_body": p["message_body"],
                "status": st,
                "provider_message_id": pid,
                "error_detail": err,
                "created_at": now,
            }
            try:
                res = await db.notifications.insert_one(doc)
                doc["_id"] = str(res.inserted_id)
            except Exception as e:
                print(f"[Notification Store Error] {e}")
            docs_out.append(doc)
        return docs_out

    # Other providers (SMS Gate / Fast2SMS / Telegram / Simulation)
    docs_out = []
    for p in prepared:
        docs_out.append(
            await send_notification(
                db=db,
                recipient_user_id=p["recipient_user_id"],
                phone_number=p.get("phone_number"),
                template_name=p["template_name"],
                variables=p.get("variables") or {},
            )
        )
    return docs_out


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
    tmpl, message_body = _render_template(template_name, variables)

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
                resp = await _send_textbee_messages(
                    [{"recipients": [e164_phone], "message": message_body}],
                    tb_key,
                    tb_device,
                )
                data_obj = resp.get("data") or {}
                provider_id = str(
                    data_obj.get("smsBatchId")
                    or data_obj.get("_id")
                    or resp.get("id")
                    or f"TB-{notification_id[:8]}"
                )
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
            elif not e164_phone:
                dispatch_status = "failed"
                error_detail = "Missing or invalid 10-digit mobile number"
            else:
                print(f"[SMS Simulation] Sent to +91-{ten_digit}: {message_body}")
        except Exception as exc:
            dispatch_status = "failed"
            error_detail = str(exc)
            print(f"[{provider} Dispatch Error] {exc}")
    elif ten_digit:
        print(f"[SMS Simulation] Sent to +91-{ten_digit}: {message_body}")

    # Optional mirror to Telegram group if SMS ran via SIM gateway and Telegram bot is also configured
    if settings.sms_enabled and dispatch_status == "sent" and provider in ("textbee", "smsgate") and settings.telegram_bot_token and settings.telegram_chat_id:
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
