import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from app.config import settings
from app.database import get_database, ObjectId, DuplicateKeyError
from app.dependencies import get_current_user, require_admin
from app.schemas import GroupCreate, TripPlanUpdate, AITripPlanRequest
from app.services.ai_planner import generate_safar_trip_plan
from app.services.audit import record_audit_log
from app.services.notifications import send_bulk_notifications
from app.routes.kitty import ensure_group_contributions, get_kitty_balance_data, _format_date as _kitty_fmt_date, _format_iso as _kitty_fmt_iso

router = APIRouter(prefix="/groups", tags=["Groups"])


def _fmt_date(val):
    if not val:
        return None
    if isinstance(val, str):
        return val[:10]
    if hasattr(val, "date"):
        return val.date().isoformat()
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return str(val)


def serialize_group(group: dict) -> dict:
    return {
        "id": str(group["_id"]),
        "name": group["name"],
        "group_code": group["group_code"],
        "monthly_contribution": group["monthly_contribution"],
        "duration_months": group["duration_months"],
        "start_date": _fmt_date(group.get("start_date")),
        "custody_holder_name": group["custody_holder_name"],
        "currency": group["currency"],
        "created_by": group["created_by"],
        "trip_destination": group.get("trip_destination") or "To be decided",
        "trip_start_date": _fmt_date(group.get("trip_start_date")),
        "trip_end_date": _fmt_date(group.get("trip_end_date")),
        "planned_trip_budget": group.get("planned_trip_budget") or 0,
        "trip_notes": group.get("trip_notes") or "",
        "trip_stops": group.get("trip_stops") or [],
        "trip_title": group.get("trip_title") or group["name"],
    }


@router.post("", status_code=201)
async def create_group(payload: GroupCreate, admin=Depends(require_admin)):
    db = get_database()
    if payload.trip_start_date and payload.trip_end_date and payload.trip_end_date < payload.trip_start_date:
        raise HTTPException(status_code=422, detail="Trip end date cannot be before trip start date")
    now = datetime.now(timezone.utc)
    document = {
        "name": payload.name,
        "group_code": payload.group_code.upper(),
        "monthly_contribution": payload.monthly_contribution,
        "duration_months": payload.duration_months,
        "start_date": datetime.combine(
            payload.start_date, datetime.min.time(), tzinfo=timezone.utc
        ),
        "custody_holder_name": payload.custody_holder_name,
        "currency": payload.currency,
        "trip_destination": payload.trip_destination,
        "trip_start_date": (
            datetime.combine(payload.trip_start_date, datetime.min.time(), tzinfo=timezone.utc)
            if payload.trip_start_date else None
        ),
        "trip_end_date": (
            datetime.combine(payload.trip_end_date, datetime.min.time(), tzinfo=timezone.utc)
            if payload.trip_end_date else None
        ),
        "planned_trip_budget": payload.planned_trip_budget,
        "trip_notes": payload.trip_notes,
        "created_by": str(admin["_id"]),
        "created_at": now,
        "is_active": True,
    }
    try:
        result = await db.groups.insert_one(document)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Group code already exists")

    group_id = result.inserted_id
    # Admin is automatically a member of the group.
    await db.memberships.insert_one({
        "group_id": str(group_id),
        "user_id": str(admin["_id"]),
        "role": admin.get("role", "admin"),
        "joined_at": now,
        "is_active": True,
    })
    created_group = {"_id": group_id, **document}
    await ensure_group_contributions(db, created_group, specific_user_id=str(admin["_id"]))

    await record_audit_log(
        db=db,
        actor=admin,
        action="create_group",
        resource_type="groups",
        resource_id=str(group_id),
        after_state={"name": payload.name, "group_code": document["group_code"]},
        notes=f"Created group {payload.name} ({document['group_code']})",
    )

    return serialize_group(created_group)


@router.post("/{group_code}/join")
async def join_group(group_code: str, user=Depends(get_current_user)):
    db = get_database()
    group = await db.groups.find_one({
        "group_code": group_code.upper(),
        "is_active": True,
    })
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    existing = await db.memberships.find_one({
        "group_id": str(group["_id"]),
        "user_id": str(user["_id"]),
    })
    if existing:
        return {"message": "Already a member of this group"}

    current_count = await db.memberships.count_documents({
        "group_id": str(group["_id"])
    })
    if current_count >= 4:
        raise HTTPException(status_code=409, detail="This private group is limited to four members")

    membership = {
        "group_id": str(group["_id"]),
        "user_id": str(user["_id"]),
        "role": user.get("role", "member"),
        "joined_at": datetime.now(timezone.utc),
        "is_active": True,
    }
    try:
        await db.memberships.insert_one(membership)
    except DuplicateKeyError:
        return {"message": "Already a member of this group"}

    # Automatically generate 12-month contribution schedule for the new member
    await ensure_group_contributions(db, group, specific_user_id=str(user["_id"]))

    await record_audit_log(
        db=db,
        actor=user,
        action="join_group",
        resource_type="memberships",
        resource_id=str(group["_id"]),
        after_state={"user_id": str(user["_id"]), "group_code": group["group_code"]},
        notes=f"{user.get('name', 'Member')} joined group {group['name']}",
    )

    return {"message": f"Joined {group['name']} successfully"}


@router.get("/mine")
async def my_groups(user=Depends(get_current_user)):
    db = get_database()
    memberships = db.memberships.find({"user_id": str(user["_id"])})
    group_ids = []
    async for membership in memberships:
        if ObjectId.is_valid(membership["group_id"]):
            group_ids.append(ObjectId(membership["group_id"]))

    groups = []
    cursor = db.groups.find({"_id": {"$in": group_ids}, "is_active": True})
    async for group in cursor:
        groups.append(serialize_group(group))
    return {"groups": groups}


@router.get("/{group_code}/summary")
async def group_summary(group_code: str, user=Depends(get_current_user)):
    db = get_database()
    group = await db.groups.find_one({
        "group_code": group_code.upper(),
        "is_active": True,
    })
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    membership = await db.memberships.find_one({
        "group_id": str(group["_id"]),
        "user_id": str(user["_id"]),
    })
    if not membership:
        raise HTTPException(status_code=403, detail="You are not a member of this group")

    group_id_str = str(group["_id"])
    bal_data = await get_kitty_balance_data(db, group_id_str)
    member_count = await db.memberships.count_documents({"group_id": group_id_str})
    target = (
        group["monthly_contribution"]
        * group["duration_months"]
        * member_count
    )

    return {
        "group": serialize_group(group),
        "member_count": member_count,
        "fund_collected": bal_data["total_verified"],
        "fund_target": target,
        "fund_disbursed": bal_data["total_disbursed"],
        "fund_remaining": max(0, target - bal_data["total_verified"]),
        "kitty_balance": bal_data["current_balance"],
        "individual_financial_records_visible": False,
        "note": "Verified collections and balances are actively synchronized with the Kitty Ledger.",
    }


@router.patch("/{group_code}/trip")
async def update_trip_details(
    group_code: str,
    payload: GroupCreate,
    admin=Depends(require_admin),
):
    db = get_database()
    if payload.trip_start_date and payload.trip_end_date and payload.trip_end_date < payload.trip_start_date:
        raise HTTPException(status_code=422, detail="Trip end date cannot be before trip start date")
    group = await db.groups.find_one({"group_code": group_code.upper(), "is_active": True})
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    admin_membership = await db.memberships.find_one({"group_id": str(group["_id"]), "user_id": str(admin["_id"])})
    if not admin_membership:
        raise HTTPException(status_code=403, detail="You are not a member of this group")

    update = {
        "name": payload.name,
        "monthly_contribution": payload.monthly_contribution,
        "duration_months": payload.duration_months,
        "custody_holder_name": payload.custody_holder_name,
        "trip_destination": payload.trip_destination,
        "trip_start_date": (
            datetime.combine(payload.trip_start_date, datetime.min.time(), tzinfo=timezone.utc)
            if payload.trip_start_date else None
        ),
        "trip_end_date": (
            datetime.combine(payload.trip_end_date, datetime.min.time(), tzinfo=timezone.utc)
            if payload.trip_end_date else None
        ),
        "planned_trip_budget": payload.planned_trip_budget,
        "trip_notes": payload.trip_notes,
        "updated_at": datetime.now(timezone.utc),
        "updated_by": str(admin["_id"]),
    }
    await db.groups.update_one({"_id": group["_id"]}, {"$set": update})
    updated = await db.groups.find_one({"_id": group["_id"]})
    return serialize_group(updated)


@router.get("/{group_code}/members")
async def list_group_members(group_code: str, user=Depends(get_current_user)):
    db = get_database()
    group = await db.groups.find_one({"group_code": group_code.upper(), "is_active": True})
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    membership = await db.memberships.find_one({
        "group_id": str(group["_id"]),
        "user_id": str(user["_id"]),
    })
    if not membership:
        raise HTTPException(status_code=403, detail="You are not a member of this group")

    cursor = db.memberships.find({"group_id": str(group["_id"])})
    user_ids = [item["user_id"] async for item in cursor]
    members = []
    if user_ids:
        users_cursor = db.users.find(
            {"_id": {"$in": user_ids}},
            {"name": 1, "role": 1, "phone": 1, "email": 1},
        )
        user_lookup = {str(p["_id"]): p async for p in users_cursor}
        for uid in user_ids:
            person = user_lookup.get(uid)
            if person:
                members.append({
                    "id": str(person["_id"]),
                    "name": person.get("name", "Member"),
                    "role": person.get("role", "member"),
                    "email": person.get("email", ""),
                    "phone": person.get("phone"),
                })
    return {"members": members, "count": len(members)}


@router.patch("/{group_code}/trip-plan")
@router.put("/{group_code}/trip-plan")
async def update_trip_plan(
    group_code: str,
    payload: TripPlanUpdate,
    admin=Depends(require_admin),
):
    if admin.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    db = get_database()
    if payload.trip_start_date and payload.trip_end_date and payload.trip_end_date < payload.trip_start_date:
        raise HTTPException(status_code=422, detail="Trip end date cannot be before trip start date")
    for stop in payload.stops:
        if stop.arrival_date and stop.departure_date and stop.departure_date < stop.arrival_date:
            raise HTTPException(status_code=422, detail=f"Departure cannot precede arrival for {stop.destination}")

    group = await db.groups.find_one({"group_code": group_code.upper(), "is_active": True})
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    admin_membership = await db.memberships.find_one({"group_id": str(group["_id"]), "user_id": str(admin["_id"])})
    if not admin_membership:
        raise HTTPException(status_code=403, detail="You are not a member of this group")

    stops = []
    for stop in payload.stops:
        stops.append({
            "destination": stop.destination,
            "arrival_date": stop.arrival_date.isoformat() if stop.arrival_date else None,
            "departure_date": stop.departure_date.isoformat() if stop.departure_date else None,
            "notes": stop.notes,
            "transport": stop.transport,
            "accommodation": stop.accommodation,
        })
    resolved_destination = (
        payload.trip_destination.strip()
        if payload.trip_destination and payload.trip_destination.strip()
        else (", ".join(s["destination"] for s in stops[:2]) or payload.trip_title)
    )
    await db.groups.update_one(
        {"_id": group["_id"]},
        {"$set": {
            "trip_title": payload.trip_title,
            "trip_destination": resolved_destination,
            "trip_start_date": (
                datetime.combine(payload.trip_start_date, datetime.min.time(), tzinfo=timezone.utc)
                if payload.trip_start_date else None
            ),
            "trip_end_date": (
                datetime.combine(payload.trip_end_date, datetime.min.time(), tzinfo=timezone.utc)
                if payload.trip_end_date else None
            ),
            "planned_trip_budget": payload.planned_trip_budget,
            "trip_stops": stops,
            "trip_notes": payload.notes,
            "updated_at": datetime.now(timezone.utc),
            "updated_by": str(admin["_id"]),
        }},
    )
    updated = await db.groups.find_one({"_id": group["_id"]})

    await record_audit_log(
        db=db,
        actor=admin,
        action="update_trip_plan",
        resource_type="groups",
        resource_id=str(group["_id"]),
        after_state={"stops_count": len(stops), "title": payload.trip_title},
        notes=f"Updated trip plan with {len(stops)} stops",
    )

    # Notify members of itinerary update
    dest_summary = ", ".join(s["destination"] for s in stops[:3]) or "New destinations"
    member_rows = await db.memberships.find({"group_id": str(group["_id"])}).to_list()
    other_ids = [m["user_id"] for m in member_rows if m["user_id"] != str(admin["_id"])]
    if other_ids:
        users_cursor = db.users.find({"_id": {"$in": other_ids}})
        batch_alerts = [
            {
                "recipient_user_id": str(member_user["_id"]),
                "phone_number": member_user.get("phone"),
                "template_name": "EDT_ITINERARY_06",
                "variables": {"destination": dest_summary},
            }
            async for member_user in users_cursor
            if member_user.get("phone")
        ]
        if batch_alerts:
            await send_bulk_notifications(db, batch_alerts)

    return serialize_group(updated)


@router.get("/{group_code}/bootstrap")
async def bootstrap_group_workspace(group_code: str, user=Depends(get_current_user)):
    """
    Single high-speed endpoint loading group profile, crew members, savings schedule,
    fund transactions, shared expenses, calculated balances, settlements, and DB/AI metadata
    in one HTTP roundtrip with parallel DB execution.
    """
    db = get_database()
    group = await db.groups.find_one({"group_code": group_code.upper(), "is_active": True})
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")

    group_id_str = str(group["_id"])
    user_id_str = str(user["_id"])
    membership = await db.memberships.find_one({"group_id": group_id_str, "user_id": user_id_str})
    if not membership:
        raise HTTPException(status_code=403, detail="You are not a member of this group")

    member_rows, contribs_raw, tx_raw, exp_raw, settle_raw = await asyncio.gather(
        db.memberships.find({"group_id": group_id_str}).to_list(),
        db.contributions.find({"group_id": group_id_str}).to_list(),
        db.kitty_transactions.find({"group_id": group_id_str}).sort("created_at", -1).to_list(),
        db.expenses.find({"group_id": group_id_str}).sort("expense_date", -1).to_list(),
        db.settlements.find({"group_id": group_id_str}).sort("created_at", -1).to_list(),
    )

    member_ids = [m["user_id"] for m in member_rows]
    duration = group.get("duration_months", 12)
    existing_keys = {(c["user_id"], c["month_index"]) for c in contribs_raw}
    if any((uid, m_idx) not in existing_keys for uid in member_ids for m_idx in range(1, duration + 1)):
        await ensure_group_contributions(db, group)
        contribs_raw = await db.contributions.find({"group_id": group_id_str}).to_list()

    users_raw = await db.users.find({"_id": {"$in": member_ids}}).to_list() if member_ids else []
    user_map = {str(u["_id"]): u for u in users_raw}

    members = [
        {
            "id": uid,
            "name": user_map[uid].get("name", "Member"),
            "role": user_map[uid].get("role", "member"),
            "email": user_map[uid].get("email", ""),
            "phone": user_map[uid].get("phone"),
        }
        for uid in member_ids
        if uid in user_map
    ]
    names = {uid: (user_map[uid].get("name", "Member") if uid in user_map else "Member") for uid in member_ids}

    # Fund math
    total_verified = sum(
        (c.get("amount_paid") or c.get("amount_due") or c.get("amount") or 0)
        for c in contribs_raw
        if c.get("status") == "verified"
    )
    total_disbursed = 0
    total_adjustments = 0
    transactions = []
    for tx in tx_raw:
        if tx.get("status") != "reversed":
            if tx.get("transaction_type") == "disbursement":
                total_disbursed += tx.get("amount", 0)
            elif tx.get("transaction_type") == "adjustment":
                adj_t = tx.get("adjustment_type", "credit")
                total_adjustments += tx.get("amount", 0) if adj_t == "credit" else -tx.get("amount", 0)
        item = dict(tx)
        item["id"] = str(item.pop("_id"))
        if "created_at" in item:
            item["created_at"] = _kitty_fmt_iso(item.get("created_at"))
        if "disbursement_date" in item:
            item["disbursement_date"] = _kitty_fmt_date(item.get("disbursement_date"))
        transactions.append(item)

    current_balance = total_verified - total_disbursed + total_adjustments
    member_count = len(member_ids)
    target = group.get("monthly_contribution", 2000) * duration * member_count

    contribs_sorted = sorted(contribs_raw, key=lambda c: (c.get("month_index", 0), c.get("user_id", "")))
    my_contributions = []
    all_contributions = []
    my_verified = 0
    my_pending = 0
    is_admin = user.get("role") == "admin"

    for c in contribs_sorted:
        uid = c["user_id"]
        m_name = names.get(uid, "Member")
        row = {
            "id": str(c["_id"]),
            "user_id": uid,
            "user_name": m_name,
            "member_name": m_name,
            "month_index": c["month_index"],
            "cycle_month": c.get("cycle_month"),
            "due_date": _kitty_fmt_date(c.get("due_date")),
            "amount_due": c.get("amount_due", 2000),
            "amount_paid": c.get("amount_paid", 0),
            "utr_reference": c.get("utr_reference"),
            "proof_url": c.get("proof_url"),
            "status": c["status"],
            "submitted_at": _kitty_fmt_iso(c.get("submitted_at")),
            "verified_at": _kitty_fmt_iso(c.get("verified_at")),
            "rejection_reason": c.get("rejection_reason"),
            "notes": c.get("notes", ""),
        }
        if uid == user_id_str:
            my_contributions.append(row)
            if row["status"] == "verified":
                my_verified += 1
            elif row["status"] in ("pending", "rejected"):
                my_pending += 1
        if is_admin:
            all_contributions.append(row)

    fund_summary = {
        "group_name": group["name"],
        "group_code": group["group_code"],
        "monthly_contribution": group.get("monthly_contribution", 2000),
        "duration_months": duration,
        "member_count": member_count,
        "fund_target": target,
        "fund_collected": total_verified,
        "fund_remaining": max(0, target - total_verified),
        "fund_disbursed": total_disbursed,
        "fund_adjustments": total_adjustments,
        "kitty_balance": current_balance,
        "progress_percentage": round((total_verified / target * 100.0) if target > 0 else 0.0, 1),
        "my_stats": {"verified_months": my_verified, "pending_months": my_pending, "total_months": duration},
    }

    # Expenses & Balances calculation
    net = defaultdict(int)
    total_expenses = 0
    expenses = []
    for e in exp_raw:
        e_out = dict(e)
        e_out["id"] = str(e_out.pop("_id"))
        expenses.append(e_out)
        if e.get("status") != "reversed":
            amt = int(e["amount"])
            total_expenses += amt
            net[e["paid_by_user_id"]] += amt
            for s in e.get("splits") or []:
                net[s["user_id"]] -= int(s["share_amount"])

    settlements = []
    for s in settle_raw:
        if s.get("status") == "confirmed":
            net[s["from_user_id"]] += int(s["amount"])
            net[s["to_user_id"]] -= int(s["amount"])
        settlements.append({
            "id": str(s["_id"]),
            "from_user_id": s["from_user_id"],
            "from_name": names.get(s["from_user_id"], "Member"),
            "to_user_id": s["to_user_id"],
            "to_name": names.get(s["to_user_id"], "Member"),
            "amount": int(s["amount"]),
            "status": s["status"],
            "note": s.get("note", ""),
            "reversal_reason": s.get("reversal_reason"),
            "settlement_date": str(s.get("settlement_date") or "")[:10],
            "created_at": str(s.get("created_at") or ""),
        })

    creditors = [[uid, bal] for uid, bal in net.items() if bal > 0]
    debtors = [[uid, -bal] for uid, bal in net.items() if bal < 0]
    creditors.sort(key=lambda x: x[1], reverse=True)
    debtors.sort(key=lambda x: x[1], reverse=True)
    transfers = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        amt = min(debtors[i][1], creditors[j][1])
        if amt:
            transfers.append({
                "from_user_id": debtors[i][0],
                "from_name": names.get(debtors[i][0], "Member"),
                "to_user_id": creditors[j][0],
                "to_name": names.get(creditors[j][0], "Member"),
                "amount": amt,
            })
        debtors[i][1] -= amt
        creditors[j][1] -= amt
        if debtors[i][1] == 0: i += 1
        if creditors[j][1] == 0: j += 1

    return {
        "group": serialize_group(group),
        "members": members,
        "fund_summary": fund_summary,
        "my_contributions": my_contributions,
        "all_contributions": all_contributions,
        "transactions": transactions,
        "expenses": expenses,
        "balances": {
            "group_code": group["group_code"],
            "total_expenses": total_expenses,
            "balances": {uid: net.get(uid, 0) for uid in member_ids},
            "member_balances": [
                {"user_id": uid, "name": names.get(uid, "Member"), "net_balance": net.get(uid, 0)}
                for uid in member_ids
            ],
            "suggested_settlements": transfers,
        },
        "settlements": settlements,
        "server_info": {
            "is_supabase": db.is_supabase,
            "database_mode": "supabase_postgresql" if db.is_supabase else "local_sqlite",
            "database_error": None if db.is_supabase else db.connection_error,
            "ai_vision_enabled": bool(settings.gemini_api_key),
        },
    }


@router.post("/{group_code}/ai/plan-trip")
async def ai_generate_trip_plan(
    group_code: str,
    payload: AITripPlanRequest,
    user=Depends(get_current_user),
):
    """
    Safar-style AI Indian Trip & Budget Calculator endpoint.
    Generates itemized travel, stay, food & activity estimates + day-by-day route stops.
    """
    db = get_database()
    group = await db.groups.find_one({"group_code": group_code.upper(), "is_active": True})
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    membership = await db.memberships.find_one({"group_id": str(group["_id"]), "user_id": str(user["_id"])})
    if not membership:
        raise HTTPException(status_code=403, detail="You are not a member of this group")

    plan = await generate_safar_trip_plan(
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
    return plan
