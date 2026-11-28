from datetime import datetime, timezone, date, timedelta
from typing import Optional, Any
from fastapi import APIRouter, Depends, HTTPException, status
from app.database import get_database, ObjectId
from app.dependencies import get_current_user, require_admin
from app.schemas import (
    ContributionSubmit,
    ContributionReject,
    KittyDisbursementCreate,
    KittyReconcileRequest,
    AdminCollectPayment,
    RevertReasonRequest,
)
from app.services.audit import record_audit_log
from app.services.notifications import send_notification, send_bulk_notifications, resolve_sms_provider
from app.config import settings

router = APIRouter(prefix="/groups/{group_code}/kitty", tags=["Savings Kitty"])


async def _get_member_group(db, group_code: str, user: dict):
    group = await db.groups.find_one({"group_code": group_code.upper(), "is_active": True})
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    membership = await db.memberships.find_one({
        "group_id": str(group["_id"]),
        "user_id": str(user["_id"]),
    })
    if not membership:
        raise HTTPException(status_code=403, detail="You are not a member of this group")
    return group


def calculate_due_date(start_date: Any, month_index: int) -> datetime:
    """Calculate the 10th of each respective month in the savings timeline."""
    if isinstance(start_date, str):
        try:
            start_date = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
        except Exception:
            start_date = datetime.now(timezone.utc)
    elif not isinstance(start_date, (datetime, date)):
        start_date = datetime.now(timezone.utc)

    year = start_date.year + (start_date.month - 1 + (month_index - 1)) // 12
    month = ((start_date.month - 1 + (month_index - 1)) % 12) + 1
    day = 10
    return datetime(year, month, day, 23, 59, 59, tzinfo=timezone.utc)


def _format_date(val: Any) -> Optional[str]:
    if not val:
        return None
    if isinstance(val, str):
        return val[:10]
    if hasattr(val, "date"):
        return val.date().isoformat()
    if hasattr(val, "isoformat"):
        return val.isoformat()[:10]
    return str(val)[:10]


def _format_iso(val: Any) -> Optional[str]:
    if not val:
        return None
    if isinstance(val, str):
        return val
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return str(val)


async def ensure_group_contributions(db, group: dict, specific_user_id: Optional[str] = None):
    """
    Ensures that 12-month contribution obligation records exist for all group members.
    Uses a single batch read instead of per-month queries for fast SQLite/Supabase performance.
    """
    group_id_str = str(group["_id"])
    duration = group.get("duration_months", 12)
    monthly_amt = group.get("monthly_contribution", 2000)
    start_dt = group.get("start_date") or datetime.now(timezone.utc)

    if specific_user_id:
        user_ids = [specific_user_id]
        existing_cursor = db.contributions.find({"group_id": group_id_str, "user_id": specific_user_id})
    else:
        cursor = db.memberships.find({"group_id": group_id_str})
        user_ids = [m["user_id"] async for m in cursor]
        existing_cursor = db.contributions.find({"group_id": group_id_str})

    existing_keys = {(c["user_id"], c["month_index"]) async for c in existing_cursor}
    if len(existing_keys) >= len(user_ids) * duration and all(
        (uid, m_idx) in existing_keys for uid in user_ids for m_idx in range(1, duration + 1)
    ):
        return

    now = datetime.now(timezone.utc)
    to_insert = []
    for uid in user_ids:
        for m_idx in range(1, duration + 1):
            if (uid, m_idx) not in existing_keys:
                due_dt = calculate_due_date(start_dt, m_idx)
                cycle_str = due_dt.strftime("%b-%Y")
                to_insert.append({
                    "group_id": group_id_str,
                    "user_id": uid,
                    "month_index": m_idx,
                    "cycle_month": cycle_str,
                    "due_date": due_dt,
                    "amount": monthly_amt,
                    "amount_due": monthly_amt,
                    "amount_paid": 0,
                    "utr_reference": None,
                    "proof_url": None,
                    "status": "pending",  # pending | submitted | verified | rejected
                    "submitted_at": None,
                    "verified_at": None,
                    "verified_by": None,
                    "rejection_reason": None,
                    "notes": "",
                    "created_at": now,
                })
    if to_insert:
        await db.contributions.insert_many(to_insert)


async def get_kitty_balance_data(db, group_id_str: str) -> dict:
    """Calculates live verified kitty total, disbursements, adjustments, and balance."""
    verified_cursor = db.contributions.find({"group_id": group_id_str, "status": "verified"})
    total_verified_contributions = 0
    async for c in verified_cursor:
        total_verified_contributions += c.get("amount_paid") or c.get("amount_due") or c.get("amount") or 0

    tx_cursor = db.kitty_transactions.find({"group_id": group_id_str})
    total_disbursements = 0
    total_adjustments = 0
    async for tx in tx_cursor:
        if tx.get("status") == "reversed":
            continue
        if tx.get("transaction_type") == "disbursement":
            total_disbursements += tx.get("amount", 0)
        elif tx.get("transaction_type") == "adjustment":
            adj_type = tx.get("adjustment_type", "credit")
            amt = tx.get("amount", 0)
            if adj_type == "credit":
                total_adjustments += amt
            else:
                total_adjustments -= amt

    current_balance = total_verified_contributions - total_disbursements + total_adjustments
    return {
        "total_verified": total_verified_contributions,
        "total_disbursed": total_disbursements,
        "total_adjustments": total_adjustments,
        "current_balance": current_balance,
    }


@router.post("/initialize", status_code=200)
async def initialize_kitty_schedule(group_code: str, user=Depends(get_current_user)):
    db = get_database()
    group = await _get_member_group(db, group_code, user)
    await ensure_group_contributions(db, group)
    return {"message": "Savings schedule initialized successfully for all members"}


@router.get("/summary")
async def get_kitty_summary(group_code: str, user=Depends(get_current_user)):
    db = get_database()
    group = await _get_member_group(db, group_code, user)
    group_id_str = str(group["_id"])

    await ensure_group_contributions(db, group)

    bal_data = await get_kitty_balance_data(db, group_id_str)
    member_count = await db.memberships.count_documents({"group_id": group_id_str})
    target = group.get("monthly_contribution", 2000) * group.get("duration_months", 12) * member_count
    remaining = max(0, target - bal_data["total_verified"])
    pct = (bal_data["total_verified"] / target * 100.0) if target > 0 else 0.0

    # User personal progress
    my_verified = await db.contributions.count_documents({
        "group_id": group_id_str,
        "user_id": str(user["_id"]),
        "status": "verified",
    })
    my_pending = await db.contributions.count_documents({
        "group_id": group_id_str,
        "user_id": str(user["_id"]),
        "status": {"$in": ["pending", "rejected"]},
    })

    return {
        "group_name": group["name"],
        "group_code": group["group_code"],
        "monthly_contribution": group["monthly_contribution"],
        "duration_months": group["duration_months"],
        "member_count": member_count,
        "fund_target": target,
        "fund_collected": bal_data["total_verified"],
        "fund_remaining": remaining,
        "fund_disbursed": bal_data["total_disbursed"],
        "fund_adjustments": bal_data["total_adjustments"],
        "kitty_balance": bal_data["current_balance"],
        "progress_percentage": round(pct, 1),
        "my_stats": {
            "verified_months": my_verified,
            "pending_months": my_pending,
            "total_months": group["duration_months"],
        },
    }


@router.get("/contributions/my")
async def get_my_contributions(group_code: str, user=Depends(get_current_user)):
    db = get_database()
    group = await _get_member_group(db, group_code, user)
    group_id_str = str(group["_id"])
    user_id_str = str(user["_id"])

    await ensure_group_contributions(db, group, specific_user_id=user_id_str)

    cursor = db.contributions.find({
        "group_id": group_id_str,
        "user_id": user_id_str,
    }).sort("month_index", 1)

    items = []
    async for c in cursor:
        items.append({
            "id": str(c["_id"]),
            "user_id": c["user_id"],
            "user_name": user.get("name", "Member"),
            "member_name": user.get("name", "Member"),
            "month_index": c["month_index"],
            "cycle_month": c.get("cycle_month"),
            "due_date": _format_date(c.get("due_date")),
            "amount_due": c["amount_due"],
            "amount_paid": c.get("amount_paid", 0),
            "utr_reference": c.get("utr_reference"),
            "proof_url": c.get("proof_url"),
            "status": c["status"],
            "submitted_at": _format_iso(c.get("submitted_at")),
            "verified_at": _format_iso(c.get("verified_at")),
            "rejection_reason": c.get("rejection_reason"),
            "notes": c.get("notes", ""),
        })

    return {"contributions": items, "count": len(items)}


@router.get("/contributions/all")
async def get_all_contributions(group_code: str, admin=Depends(require_admin)):
    db = get_database()
    group = await _get_member_group(db, group_code, admin)
    group_id_str = str(group["_id"])

    await ensure_group_contributions(db, group)

    cursor = db.contributions.find({"group_id": group_id_str}).sort([("month_index", 1), ("user_id", 1)])
    
    # Pre-fetch user names
    users_cursor = db.users.find({}, {"name": 1, "email": 1, "_id": 1})
    name_map = {str(u["_id"]): u.get("name", "Member") async for u in users_cursor}

    items = []
    async for c in cursor:
        m_name = name_map.get(c["user_id"], "Member")
        items.append({
            "id": str(c["_id"]),
            "user_id": c["user_id"],
            "user_name": m_name,
            "member_name": m_name,
            "month_index": c["month_index"],
            "cycle_month": c.get("cycle_month"),
            "due_date": _format_date(c.get("due_date")),
            "amount_due": c["amount_due"],
            "amount_paid": c.get("amount_paid", 0),
            "utr_reference": c.get("utr_reference"),
            "proof_url": c.get("proof_url"),
            "status": c["status"],
            "submitted_at": _format_iso(c.get("submitted_at")),
            "verified_at": _format_iso(c.get("verified_at")),
            "rejection_reason": c.get("rejection_reason"),
        })

    return {"contributions": items, "count": len(items)}


@router.post("/contributions/{contribution_id}/submit")
async def submit_contribution_payment(
    group_code: str,
    contribution_id: str,
    payload: ContributionSubmit,
    user=Depends(get_current_user),
):
    db = get_database()
    group = await _get_member_group(db, group_code, user)
    if not ObjectId.is_valid(contribution_id):
        raise HTTPException(status_code=400, detail="Invalid contribution ID")

    c = await db.contributions.find_one({
        "_id": ObjectId(contribution_id),
        "group_id": str(group["_id"]),
    })
    if not c:
        raise HTTPException(status_code=404, detail="Contribution record not found")

    # Only owner or admin can submit
    if c["user_id"] != str(user["_id"]) and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Cannot submit payment for another member")

    if c["status"] == "verified":
        raise HTTPException(status_code=400, detail="This contribution has already been verified")

    utr_clean = payload.utr_reference.strip().upper()
    # Check for duplicate UTR within group
    duplicate = await db.contributions.find_one({
        "group_id": str(group["_id"]),
        "utr_reference": utr_clean,
        "_id": {"$ne": c["_id"]},
    })
    if duplicate:
        raise HTTPException(status_code=409, detail=f"UTR Reference {utr_clean} has already been registered")

    now = datetime.now(timezone.utc)
    payment_dt = datetime.combine(payload.payment_date, datetime.min.time(), tzinfo=timezone.utc)

    update = {
        "status": "submitted",
        "utr_reference": utr_clean,
        "amount_paid": c["amount_due"],
        "payment_date": payment_dt,
        "proof_url": payload.proof_url,
        "notes": payload.notes,
        "submitted_at": now,
        "rejection_reason": None,
    }

    before_state = {"status": c["status"], "utr_reference": c.get("utr_reference")}
    await db.contributions.update_one({"_id": c["_id"]}, {"$set": update})

    await record_audit_log(
        db=db,
        actor=user,
        action="submit_contribution",
        resource_type="contributions",
        resource_id=str(c["_id"]),
        before_state=before_state,
        after_state=update,
        notes=f"Submitted Month {c['month_index']} contribution with UTR {utr_clean}",
    )

    return {
        "message": "Payment details submitted for verification",
        "contribution_id": str(c["_id"]),
        "status": "submitted",
        "utr_reference": utr_clean,
    }


@router.put("/contributions/{contribution_id}/verify")
async def verify_contribution_payment(
    group_code: str,
    contribution_id: str,
    admin=Depends(require_admin),
):
    if admin.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    db = get_database()
    group = await _get_member_group(db, group_code, admin)
    if not ObjectId.is_valid(contribution_id):
        raise HTTPException(status_code=400, detail="Invalid contribution ID")

    c = await db.contributions.find_one({
        "_id": ObjectId(contribution_id),
        "group_id": str(group["_id"]),
    })
    if not c:
        raise HTTPException(status_code=404, detail="Contribution record not found")

    if c["status"] == "verified":
        return {"message": "Contribution is already verified"}

    now = datetime.now(timezone.utc)
    before_state = {"status": c["status"]}

    await db.contributions.update_one(
        {"_id": c["_id"]},
        {"$set": {
            "status": "verified",
            "amount_paid": c["amount_due"],
            "verified_at": now,
            "verified_by": str(admin["_id"]),
        }},
    )

    # Credit to kitty transaction ledger
    member = await db.users.find_one({"_id": ObjectId(c["user_id"])})
    member_name = member.get("name", "Member") if member else "Member"

    tx_doc = {
        "group_id": str(group["_id"]),
        "type": "contribution_inflow",
        "transaction_type": "contribution_credit",
        "amount": c["amount_due"],
        "category": "monthly_contribution",
        "reference_id": str(c["_id"]),
        "description": f"Month {c['month_index']} savings contribution verified for {member_name}",
        "recipient_name": member_name,
        "created_by": str(admin["_id"]),
        "authorized_by": str(admin["_id"]),
        "created_at": now,
        "balance_after": 0,
    }
    await db.kitty_transactions.insert_one(tx_doc)

    await record_audit_log(
        db=db,
        actor=admin,
        action="verify_contribution",
        resource_type="contributions",
        resource_id=str(c["_id"]),
        before_state=before_state,
        after_state={"status": "verified", "verified_by": str(admin["_id"])},
        notes=f"Approved Month {c['month_index']} contribution of Rs {c['amount_due']}",
    )

    # Trigger SMS notification to contributing member
    bal_data = await get_kitty_balance_data(db, str(group["_id"]))
    if member and member.get("phone"):
        await send_notification(
            db=db,
            recipient_user_id=c["user_id"],
            phone_number=member.get("phone"),
            template_name="EDT_VERIFIED_02",
            variables={
                "member_name": member_name,
                "amount": c["amount_due"],
                "utr": c.get("utr_reference", "N/A"),
                "total": bal_data["current_balance"],
            },
        )

    return {"message": "Contribution verified and added to Fund balance"}


@router.post("/contributions/admin-collect", status_code=200)
async def admin_record_collection(
    group_code: str,
    payload: AdminCollectPayment,
    admin=Depends(require_admin),
):
    """
    Direct payment recording by administrator (Prajwal) when money is collected
    via GPay, PhonePe, Cash, or Bank transfer.
    """
    if admin.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    db = get_database()
    group = await _get_member_group(db, group_code, admin)
    now = datetime.now(timezone.utc)
    amt = payload.amount or 2000

    member = await db.users.find_one({"_id": payload.user_id, "is_active": True})
    if not member:
        raise HTTPException(status_code=404, detail="Target member account not found")
    membership = await db.memberships.find_one({"group_id": str(group["_id"]), "user_id": payload.user_id})
    if not membership:
        raise HTTPException(status_code=422, detail="Target user is not a member of this group")
    member_name = member.get("name", "Member")

    # Find existing contribution record for this month
    c = await db.contributions.find_one({
        "group_id": str(group["_id"]),
        "user_id": payload.user_id,
        "month_index": payload.month_index,
    })

    if c:
        if c.get("status") == "verified":
            raise HTTPException(
                status_code=409,
                detail=f"Month {payload.month_index} payment for {member_name} is already verified.",
            )
        await db.contributions.update_one(
            {"_id": c["_id"]},
            {"$set": {
                "status": "verified",
                "amount": amt,
                "amount_due": amt,
                "amount_paid": amt,
                "utr_reference": payload.payment_mode or "DIRECT",
                "payment_date": now,
                "verified_at": now,
                "verified_by": str(admin["_id"]),
                "notes": payload.notes or "Collected directly by Admin",
            }}
        )
        contrib_id = str(c["_id"])
    else:
        res = await db.contributions.insert_one({
            "group_id": str(group["_id"]),
            "user_id": payload.user_id,
            "month_index": payload.month_index,
            "cycle_month": f"Month {payload.month_index}",
            "due_date": now,
            "amount": amt,
            "amount_due": amt,
            "amount_paid": amt,
            "status": "verified",
            "utr_reference": payload.payment_mode or "DIRECT",
            "payment_date": now,
            "verified_at": now,
            "verified_by": str(admin["_id"]),
            "notes": payload.notes or "Collected directly by Admin",
            "created_at": now,
        })
        contrib_id = str(res.inserted_id)

    # Log in fund transaction ledger
    tx_doc = {
        "group_id": str(group["_id"]),
        "type": "contribution_inflow",
        "transaction_type": "contribution_credit",
        "amount": amt,
        "category": "monthly_contribution",
        "description": f"Month {payload.month_index} savings received from {member_name} ({payload.payment_mode})",
        "recipient_name": member_name,
        "created_by": str(admin["_id"]),
        "authorized_by": str(admin["_id"]),
        "created_at": now,
        "balance_after": 0,
        "reference_id": contrib_id,
    }
    await db.kitty_transactions.insert_one(tx_doc)

    await record_audit_log(
        db=db,
        actor=admin,
        action="admin_direct_collection",
        resource_type="contributions",
        resource_id=contrib_id,
        before_state={"status": c.get("status") if c else "none"},
        after_state={"status": "verified", "amount": amt},
        notes=f"Admin directly recorded Month {payload.month_index} collection of Rs {amt:,} from {member_name}",
    )

    if member and member.get("phone"):
        bal_data = await get_kitty_balance_data(db, str(group["_id"]))
        await send_notification(
            db=db,
            recipient_user_id=payload.user_id,
            phone_number=member.get("phone"),
            template_name="EDT_VERIFIED_02",
            variables={
                "member_name": member_name,
                "amount": amt,
                "utr": payload.payment_mode or "DIRECT",
                "total": bal_data["current_balance"],
            },
        )

    return {
        "message": f"Recorded ₹{amt:,} from {member_name} for Month {payload.month_index} successfully.",
        "contribution_id": contrib_id,
    }


@router.put("/contributions/{contribution_id}/reject")
async def reject_contribution_payment(
    group_code: str,
    contribution_id: str,
    payload: ContributionReject,
    admin=Depends(require_admin),
):
    if admin.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    db = get_database()
    group = await _get_member_group(db, group_code, admin)
    if not ObjectId.is_valid(contribution_id):
        raise HTTPException(status_code=400, detail="Invalid contribution ID")

    c = await db.contributions.find_one({
        "_id": ObjectId(contribution_id),
        "group_id": str(group["_id"]),
    })
    if not c:
        raise HTTPException(status_code=404, detail="Contribution record not found")

    now = datetime.now(timezone.utc)
    before_state = {"status": c["status"]}

    await db.contributions.update_one(
        {"_id": c["_id"]},
        {"$set": {
            "status": "rejected",
            "rejection_reason": payload.reason,
            "rejected_at": now,
            "rejected_by": str(admin["_id"]),
        }},
    )

    await record_audit_log(
        db=db,
        actor=admin,
        action="reject_contribution",
        resource_type="contributions",
        resource_id=str(c["_id"]),
        before_state=before_state,
        after_state={"status": "rejected", "rejection_reason": payload.reason},
        notes=f"Rejected Month {c['month_index']} contribution: {payload.reason}",
    )

    member = await db.users.find_one({"_id": ObjectId(c["user_id"])})
    if member and member.get("phone"):
        await send_notification(
            db=db,
            recipient_user_id=c["user_id"],
            phone_number=member.get("phone"),
            template_name="EDT_REJECTED_03",
            variables={
                "member_name": member.get("name", "Member"),
                "amount": c["amount_due"],
                "reason": payload.reason,
            },
        )

    return {"message": "Contribution marked as rejected", "reason": payload.reason}


@router.post("/contributions/{contribution_id}/revert")
async def revert_contribution_payment(
    group_code: str,
    contribution_id: str,
    payload: RevertReasonRequest | None = None,
    admin=Depends(require_admin),
):
    """
    Admin reverts a mistakenly verified contribution back to pending, updating
    the fund balance and preserving an immutable reversal entry in the ledger.
    """
    if admin.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    db = get_database()
    group = await _get_member_group(db, group_code, admin)
    if not ObjectId.is_valid(contribution_id):
        raise HTTPException(status_code=400, detail="Invalid contribution ID")

    group_id_str = str(group["_id"])
    c = await db.contributions.find_one({"_id": ObjectId(contribution_id), "group_id": group_id_str})
    if not c:
        raise HTTPException(status_code=404, detail="Contribution record not found")
    if c.get("status") != "verified":
        raise HTTPException(status_code=400, detail="Only verified payments can be reverted")

    reason = payload.reason.strip() if payload and payload.reason else "Reverted mistakenly recorded payment"
    reverted_amt = c.get("amount_paid") or c.get("amount_due") or c.get("amount") or group.get("monthly_contribution", 2000)
    default_amt = group.get("monthly_contribution", 2000)
    now = datetime.now(timezone.utc)

    member = await db.users.find_one({"_id": ObjectId(c["user_id"])})
    member_name = member.get("name", "Member") if member else "Member"

    await db.contributions.update_one(
        {"_id": c["_id"]},
        {"$set": {
            "status": "pending",
            "amount": default_amt,
            "amount_due": default_amt,
            "amount_paid": 0,
            "utr_reference": None,
            "payment_date": None,
            "submitted_at": None,
            "verified_at": None,
            "verified_by": None,
            "rejection_reason": None,
            "notes": f"Reverted: {reason}",
        }},
    )

    # Mark original inflow ledger rows for this contribution as reversed and log audit reversal row
    await db.kitty_transactions.update_many(
        {"group_id": group_id_str, "reference_id": str(c["_id"]), "status": {"$ne": "reversed"}},
        {"$set": {
            "status": "reversed",
            "reversed_by": str(admin["_id"]),
            "reversed_at": now,
            "reversal_reason": reason,
        }},
    )
    await db.kitty_transactions.insert_one({
        "group_id": group_id_str,
        "type": "contribution_reversal",
        "transaction_type": "contribution_reversal",
        "amount": reverted_amt,
        "category": "reversal",
        "description": f"Reverted Month {c['month_index']} payment for {member_name}: {reason}",
        "recipient_name": member_name,
        "status": "reversed",
        "reversed_by": str(admin["_id"]),
        "reversed_at": now,
        "reversal_reason": reason,
        "created_by": str(admin["_id"]),
        "authorized_by": str(admin["_id"]),
        "created_at": now,
        "balance_after": 0,
        "reference_id": str(c["_id"]),
    })

    await record_audit_log(
        db=db,
        actor=admin,
        action="revert_contribution",
        resource_type="contributions",
        resource_id=str(c["_id"]),
        before_state={"status": "verified", "amount_paid": reverted_amt},
        after_state={"status": "pending", "amount_paid": 0, "reason": reason},
        notes=f"Reverted Month {c['month_index']} payment of Rs {reverted_amt} for {member_name}: {reason}",
    )

    bal_data = await get_kitty_balance_data(db, group_id_str)
    return {
        "message": f"Reverted Month {c['month_index']} payment (₹{reverted_amt:,}) for {member_name}.",
        "new_balance": bal_data["current_balance"],
    }


@router.post("/disbursements", status_code=201)
async def create_kitty_disbursement(
    group_code: str,
    payload: KittyDisbursementCreate,
    admin=Depends(require_admin),
):
    """
    Records an expenditure directly funded from the collective Kitty pool
    (e.g., flight booking, hotel deposit advance, rental vehicle).
    Does NOT create personal debt in Kitty Split.
    """
    if admin.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    db = get_database()
    group = await _get_member_group(db, group_code, admin)
    group_id_str = str(group["_id"])

    bal_data = await get_kitty_balance_data(db, group_id_str)
    if bal_data["current_balance"] < payload.amount:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient Kitty balance. Current balance is Rs {bal_data['current_balance']}, cannot disburse Rs {payload.amount}",
        )

    now = datetime.now(timezone.utc)
    disb_date = (
        datetime.combine(payload.disbursement_date, datetime.min.time(), tzinfo=timezone.utc)
        if payload.disbursement_date else now
    )

    doc = {
        "group_id": group_id_str,
        "type": "disbursement",
        "transaction_type": "disbursement",
        "amount": payload.amount,
        "category": payload.category,
        "description": payload.description,
        "recipient": payload.recipient,
        "recipient_name": payload.recipient,
        "created_by": str(admin["_id"]),
        "authorized_by": str(admin["_id"]),
        "disbursement_date": disb_date,
        "created_at": now,
        "balance_after": 0,
    }
    result = await db.kitty_transactions.insert_one(doc)

    await record_audit_log(
        db=db,
        actor=admin,
        action="kitty_disbursement",
        resource_type="kitty_transactions",
        resource_id=str(result.inserted_id),
        before_state={"kitty_balance": bal_data["current_balance"]},
        after_state={"kitty_balance": bal_data["current_balance"] - payload.amount, "disbursed": payload.amount},
        notes=f"Disbursed Rs {payload.amount} for {payload.description} ({payload.category})",
    )

    return {
        "id": str(result.inserted_id),
        "message": f"Kitty disbursement of Rs {payload.amount} recorded",
        "new_balance": bal_data["current_balance"] - payload.amount,
    }


@router.post("/disbursements/{transaction_id}/revert")
async def revert_kitty_disbursement(
    group_code: str,
    transaction_id: str,
    payload: RevertReasonRequest | None = None,
    admin=Depends(require_admin),
):
    """
    Admin reverts a fund spending disbursement recorded in error and restores funds to the pool.
    """
    if admin.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    db = get_database()
    group = await _get_member_group(db, group_code, admin)
    if not ObjectId.is_valid(transaction_id):
        raise HTTPException(status_code=400, detail="Invalid transaction ID")

    group_id_str = str(group["_id"])
    tx = await db.kitty_transactions.find_one({
        "_id": ObjectId(transaction_id),
        "group_id": group_id_str,
        "transaction_type": "disbursement",
    })
    if not tx:
        raise HTTPException(status_code=404, detail="Disbursement transaction not found")
    if tx.get("status") == "reversed":
        raise HTTPException(status_code=400, detail="Disbursement is already reversed")

    reason = payload.reason.strip() if payload and payload.reason else "Reverted fund spending entry"
    now = datetime.now(timezone.utc)
    amt = int(tx.get("amount", 0))

    await db.kitty_transactions.update_one(
        {"_id": tx["_id"]},
        {"$set": {
            "status": "reversed",
            "reversed_by": str(admin["_id"]),
            "reversed_at": now,
            "reversal_reason": reason,
        }},
    )

    bal_data = await get_kitty_balance_data(db, group_id_str)
    await record_audit_log(
        db=db,
        actor=admin,
        action="revert_disbursement",
        resource_type="kitty_transactions",
        resource_id=str(tx["_id"]),
        before_state={"status": "active", "amount": amt},
        after_state={"status": "reversed", "reason": reason, "new_balance": bal_data["current_balance"]},
        notes=f"Reverted fund disbursement of Rs {amt} ({tx.get('description', '')}): {reason}",
    )

    return {
        "message": f"Reverted fund spending of ₹{amt:,} and restored balance.",
        "new_balance": bal_data["current_balance"],
    }


@router.get("/transactions")
async def list_kitty_transactions(group_code: str, user=Depends(get_current_user)):
    db = get_database()
    group = await _get_member_group(db, group_code, user)
    cursor = db.kitty_transactions.find({"group_id": str(group["_id"])}).sort("created_at", -1)

    txs = []
    async for item in cursor:
        item["id"] = str(item.pop("_id"))
        if "created_at" in item:
            item["created_at"] = _format_iso(item.get("created_at"))
        if "disbursement_date" in item:
            item["disbursement_date"] = _format_date(item.get("disbursement_date"))
        txs.append(item)

    return {"transactions": txs, "count": len(txs)}


@router.post("/reconcile")
async def reconcile_kitty_balance(
    group_code: str,
    payload: KittyReconcileRequest,
    admin=Depends(require_admin),
):
    """
    Physical balance audit: compares confirmed physical funds held by Custodian
    against system recorded balance and optionally applies compensating adjustment.
    """
    if admin.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    db = get_database()
    group = await _get_member_group(db, group_code, admin)
    group_id_str = str(group["_id"])

    bal_data = await get_kitty_balance_data(db, group_id_str)
    system_bal = bal_data["current_balance"]
    actual_bal = payload.actual_bank_balance
    variance = actual_bal - system_bal

    now = datetime.now(timezone.utc)
    adjustment_applied = False

    if payload.apply_adjustment and variance != 0:
        adj_type = "credit" if variance > 0 else "debit"
        doc = {
            "group_id": group_id_str,
            "transaction_type": "adjustment",
            "adjustment_type": adj_type,
            "amount": abs(variance),
            "description": payload.notes or f"Reconciliation adjustment ({adj_type})",
            "authorized_by": str(admin["_id"]),
            "created_at": now,
        }
        await db.kitty_transactions.insert_one(doc)
        adjustment_applied = True

    await record_audit_log(
        db=db,
        actor=admin,
        action="reconcile_kitty",
        resource_type="kitty_reconciliation",
        resource_id=group_id_str,
        before_state={"system_balance": system_bal},
        after_state={"actual_balance": actual_bal, "variance": variance, "adjusted": adjustment_applied},
        notes=payload.notes,
    )

    return {
        "system_balance": system_bal,
        "actual_balance": actual_bal,
        "variance": variance,
        "adjustment_applied": adjustment_applied,
        "status": "balanced" if variance == 0 or adjustment_applied else "variance_detected",
    }


@router.post("/reminders")
async def trigger_contribution_reminders(
    group_code: str,
    month_index: int | None = None,
    admin=Depends(require_admin),
):
    """
    Sends automated SMS reminders to all members whose contribution is pending.
    Defaults to the current active month cycle if month_index is omitted.
    """
    if admin.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    db = get_database()
    group = await _get_member_group(db, group_code, admin)
    group_id_str = str(group["_id"])

    # Determine target month
    if not month_index or month_index < 1:
        start = group.get("start_date")
        now = datetime.now(timezone.utc)
        if isinstance(start, str):
            try: start = datetime.fromisoformat(start.replace("Z", "+00:00"))
            except Exception: start = now
        elif not isinstance(start, (datetime, date)):
            start = now
        month_index = max(1, min(group.get("duration_months", 12), (now.year - start.year) * 12 + now.month - start.month + 1))

    pending_rows = await db.contributions.find({
        "group_id": group_id_str,
        "month_index": month_index,
        "status": {"$in": ["pending", "rejected"]},
    }).to_list()

    user_ids = [c["user_id"] for c in pending_rows]
    user_lookup = {}
    if user_ids:
        u_cursor = db.users.find({"_id": {"$in": user_ids}})
        user_lookup = {str(u["_id"]): u async for u in u_cursor}

    batch_items = []
    batch_names = []
    for c in pending_rows:
        member = user_lookup.get(c["user_id"])
        if member and member.get("phone"):
            due_val = c.get("due_date")
            if hasattr(due_val, "strftime"):
                due_str = due_val.strftime("%d-%b")
            elif isinstance(due_val, str) and len(due_val) >= 10:
                due_str = due_val[:10]
            else:
                due_str = "10th"

            batch_items.append({
                "recipient_user_id": c["user_id"],
                "phone_number": member.get("phone"),
                "template_name": "EDT_REMINDER_01",
                "variables": {
                    "member_name": member.get("name", "Member"),
                    "amount": c.get("amount_due", 2000),
                    "month_cycle": c.get("cycle_month", f"Month {month_index}"),
                    "due_date": due_str,
                    "custodian_vpa": group.get("custody_holder_name", "Prajwal"),
                },
            })
            batch_names.append(member.get("name", "Member"))

    notifs = await send_bulk_notifications(db, batch_items)
    dispatched = sum(1 for n in notifs if n.get("status") != "failed")
    failed = sum(1 for n in notifs if n.get("status") == "failed")
    last_error = next((n.get("error_detail") for n in notifs if n.get("status") == "failed" and n.get("error_detail")), None)
    members_notified = [nm for nm, n in zip(batch_names, notifs) if n.get("status") != "failed"]
    provider = resolve_sms_provider()
    simulated = not settings.sms_enabled or provider == "simulation"

    names_str = ", ".join(members_notified) if members_notified else "no members with phone numbers"
    if failed and not dispatched:
        msg = f"Failed to send {failed} SMS reminder(s): {last_error}"
    elif failed:
        msg = f"Reminders dispatched to {dispatched} member(s) ({names_str}) for Month {month_index}; {failed} failed ({last_error})"
    elif dispatched == 0:
        msg = f"No pending members for Month {month_index} have mobile numbers saved yet — open Crew Phones first."
    elif simulated:
        msg = f"Simulated reminders dispatched to {dispatched} member(s) ({names_str}) for Month {month_index} — set SMS_ENABLED=true in Render for real SMS."
    else:
        msg = f"Reminders dispatched via {provider} to {dispatched} member(s) ({names_str}) for Month {month_index}"

    return {
        "message": msg,
        "count": dispatched,
        "dispatched": dispatched,
        "failed": failed,
        "provider": provider,
        "simulated": simulated,
        "month_index": month_index,
    }
