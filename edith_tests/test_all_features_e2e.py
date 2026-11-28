import os
import sys
sys.dont_write_bytecode = True
from pathlib import Path

# Ensure app is importable
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE_ROOT))

# Prioritize local SQLite & safe simulated notifications during automated testing
os.environ["SUPABASE_DB_URL"] = ""
os.environ["SMS_ENABLED"] = "false"
os.environ["GEMINI_API_KEY"] = ""

import asyncio
import json
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, date, timedelta, timezone
from app.main import app, lifespan, health
from app.database import get_database, ObjectId, _sanitize_db_error
from app.schemas import (
    LoginRequest,
    PasswordChange,
    PhoneUpdateRequest,
    AdminCollectPayment,
    ContributionSubmit,
    ContributionReject,
    KittyDisbursementCreate,
    KittyReconcileRequest,
    ExpenseCreate,
    ExpenseSplitInput,
    ReceiptItemInput,
    BillParseRequest,
    RevertReasonRequest,
    AITripPlanRequest,
    SettlementCreate,
    TripPlanUpdate,
    TripStop,
)
from app.routes.auth import login, change_password, update_phone
from app.routes.admin import admin_list_audit_logs, admin_update_member_phone
from app.routes.groups import group_summary, update_trip_plan, list_group_members, bootstrap_group_workspace, ai_generate_trip_plan
from app.routes.kitty import (
    get_kitty_summary,
    get_all_contributions,
    get_my_contributions,
    admin_record_collection,
    submit_contribution_payment,
    verify_contribution_payment,
    reject_contribution_payment,
    revert_contribution_payment,
    create_kitty_disbursement,
    revert_kitty_disbursement,
    list_kitty_transactions,
    reconcile_kitty_balance,
    trigger_contribution_reminders,
)
from app.routes.expenses import (
    add_expense,
    parse_bill_items,
    reverse_expense,
    list_expenses,
    get_balances,
    record_settlement,
    confirm_settlement,
    revert_settlement,
)
from app.routes.admin import admin_list_audit_logs
from app.server import resolve_worker_count
from app.services.notifications import send_notification, send_bulk_notifications, resolve_sms_provider, format_indian_e164
from app.config import settings as app_settings
from fastapi import HTTPException

# Test reporter helper
class TestRunner:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.current_section = ""

    def section(self, name: str):
        self.current_section = name
        print(f"\n{'='*75}\n📌 [TEST SUITE] {name}\n{'='*75}")

    def check(self, condition: bool, description: str, detail: str = ""):
        if condition:
            self.passed += 1
            print(f"  ✅ PASS: {description} {f'({detail})' if detail else ''}")
        else:
            self.failed += 1
            print(f"  ❌ FAIL: {description} {f'({detail})' if detail else ''}")
            raise AssertionError(f"Test failed: {description}")

runner = TestRunner()

async def run_all_feature_tests():
    print("\n🚀 STARTING COMPREHENSIVE END-TO-END FEATURE VERIFICATION SUITE")
    print(f"Timestamp: {datetime.now(timezone.utc).isoformat()}")

    async with lifespan(app):
        db = get_database()

        # =====================================================================
        # FEATURE 1: CREW PROVISIONING & ROSTER
        # =====================================================================
        runner.section("1. Crew Identity & Auto-Provisioning")
        
        users_list = await db.users.find({}).to_list()
        user_map = {u["name"]: u for u in users_list}
        
        runner.check(len(users_list) == 4, "Exact 4-member crew provisioned", f"Found {len(users_list)}")
        runner.check("Prajwal" in user_map and user_map["Prajwal"]["role"] == "admin", "Prajwal is Admin", user_map["Prajwal"]["email"])
        runner.check("Parichay" in user_map and user_map["Parichay"]["role"] == "member", "Parichay is Member", user_map["Parichay"]["email"])
        runner.check("Srujan" in user_map and user_map["Srujan"]["role"] == "member", "Srujan is Member", user_map["Srujan"]["email"])
        runner.check("Nitish" in user_map and user_map["Nitish"]["role"] == "member", "Nitish is Member", user_map["Nitish"]["email"])

        group = await db.groups.find_one({"group_code": "EDITH-TRIP-01"})
        runner.check(group is not None, "Group EDITH-TRIP-01 provisioned", group["name"])
        runner.check(group.get("planned_trip_budget") == 96000, "Trip budget is ₹96,000", f"₹{group.get('planned_trip_budget'):,}")

        # =====================================================================
        # FEATURE 2: AUTHENTICATION MATRIX, SECURITY & PASSWORD CHANGE
        # =====================================================================
        runner.section("2. Authentication Matrix, Security & Password Change Workflow")

        # Test login for all 4 with first name
        tokens = {}
        for name, pwd, expected_role in [
            ("Prajwal", "Prajwal784", "admin"),
            ("Parichay", "Parichay392", "member"),
            ("Srujan", "Srujan516", "member"),
            ("Nitish", "Nitish628", "member"),
        ]:
            res = await login(LoginRequest(email=name, password=pwd))
            runner.check(res["user"]["name"] == name, f"Login via first name '{name}'", f"Role: {res['user']['role']}")
            runner.check(res["user"]["role"] == expected_role, f"Role check for '{name}'", expected_role)
            tokens[name] = res["access_token"]

        # Test login with full email
        email_res = await login(LoginRequest(email="prajwal@edith.travel", password="Prajwal784"))
        runner.check(email_res["user"]["email"] == "prajwal@edith.travel", "Login via full email 'prajwal@edith.travel'")

        # Test wrong password rejection
        try:
            await login(LoginRequest(email="Prajwal", password="WrongPassword123"))
            runner.check(False, "Wrong password must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 401, "Wrong password rejected with 401 Unauthorized")

        # Test non-existent user rejection
        try:
            await login(LoginRequest(email="UnknownPerson", password="SomePassword123"))
            runner.check(False, "Unknown user must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 401, "Non-existent user rejected with 401 Unauthorized")

        # Test Password Change Workflow
        prajwal_admin = user_map["Prajwal"]
        parichay_member = user_map["Parichay"]
        srujan_member = user_map["Srujan"]
        nitish_member = user_map["Nitish"]

        # 1. Change password to new password
        pwd_change_res = await change_password(
            PasswordChange(current_password="Prajwal784", new_password="PrajwalTemp456"),
            user=prajwal_admin,
        )
        runner.check("successfully" in pwd_change_res["message"].lower(), "Admin Prajwal changes password to 'PrajwalTemp456'")

        # 2. Login with old password fails
        try:
            await login(LoginRequest(email="Prajwal", password="Prajwal784"))
            runner.check(False, "Old password must be rejected after change")
        except HTTPException as e:
            runner.check(e.status_code == 401, "Old password rejected with 401 Unauthorized")

        # 3. Login with new password succeeds
        new_login = await login(LoginRequest(email="Prajwal", password="PrajwalTemp456"))
        runner.check(new_login["user"]["name"] == "Prajwal", "Login with new password 'PrajwalTemp456' succeeds")

        # 4. Change password back to Prajwal784
        # Refresh user dict with updated password_hash
        prajwal_admin = await db.users.find_one({"_id": prajwal_admin["_id"]})
        revert_pwd = await change_password(
            PasswordChange(current_password="PrajwalTemp456", new_password="Prajwal784"),
            user=prajwal_admin,
        )
        runner.check("successfully" in revert_pwd["message"].lower(), "Admin Prajwal reverts password back to 'Prajwal784'")
        prajwal_admin = await db.users.find_one({"_id": prajwal_admin["_id"]})

        # 5. Verify Prajwal784 works again
        revert_login = await login(LoginRequest(email="Prajwal", password="Prajwal784"))
        runner.check(revert_login["user"]["name"] == "Prajwal", "Reverted password 'Prajwal784' verified functional")

        # 6. Changing to same password rejected
        try:
            await change_password(
                PasswordChange(current_password="Prajwal784", new_password="Prajwal784"),
                user=prajwal_admin,
            )
            runner.check(False, "Changing to identical password must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 400, "Identical new password rejected with 400 Bad Request")

        # 7. Invalid current password rejected
        try:
            await change_password(
                PasswordChange(current_password="WrongCurrentPassword", new_password="NewOne999"),
                user=prajwal_admin,
            )
            runner.check(False, "Invalid current password must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 400, "Invalid current password rejected with 400 Bad Request")

        # =====================================================================
        # FEATURE 3: TRIP FUND (SAVINGS, ADMIN DIRECT COLLECTION & REJECTIONS)
        # =====================================================================
        runner.section("3. Trip Fund: Savings, Admin Direct Collection, Rejections & Disbursements")

        # Reset month records and transactions for clean, repeatable testing
        await db.contributions.update_many(
            {"group_id": str(group["_id"])},
            {"$set": {"status": "pending", "amount": 2000, "amount_due": 2000, "amount_paid": 0, "utr_reference": None, "notes": ""}}
        )
        await db.kitty_transactions.delete_many({"group_id": str(group["_id"])})
        await db.expenses.delete_many({"group_id": str(group["_id"])})
        await db.settlements.delete_many({"group_id": str(group["_id"])})

        # Check total schedule entries (4 members * 12 months = 48)
        all_contribs_data = await get_all_contributions("EDITH-TRIP-01", admin=prajwal_admin)
        all_contribs = all_contribs_data["contributions"]
        runner.check(len(all_contribs) == 48, "48 monthly savings schedules exist (4 members × 12 months)", f"{len(all_contribs)} rows")

        # Admin Direct Payment Recording (Prajwal collects directly via GPay / PhonePe / Bank)
        rec1 = await admin_record_collection(
            group_code="EDITH-TRIP-01",
            payload=AdminCollectPayment(
                user_id=str(parichay_member["_id"]),
                month_index=1,
                amount=2000,
                payment_mode="GPay",
                notes="Received via GPay on 5th",
            ),
            admin=prajwal_admin,
        )
        runner.check("Recorded ₹2,000 from Parichay" in rec1["message"], "Admin direct collection: Parichay Month 1 (GPay)")

        rec2 = await admin_record_collection(
            group_code="EDITH-TRIP-01",
            payload=AdminCollectPayment(
                user_id=str(srujan_member["_id"]),
                month_index=1,
                amount=2000,
                payment_mode="PhonePe",
                notes="Received via PhonePe UPI",
            ),
            admin=prajwal_admin,
        )
        runner.check("Recorded ₹2,000 from Srujan" in rec2["message"], "Admin direct collection: Srujan Month 1 (PhonePe)")

        rec3 = await admin_record_collection(
            group_code="EDITH-TRIP-01",
            payload=AdminCollectPayment(
                user_id=str(prajwal_admin["_id"]),
                month_index=1,
                amount=2000,
                payment_mode="Bank Transfer",
                notes="Self-transferred to trip fund account",
            ),
            admin=prajwal_admin,
        )
        runner.check("Recorded ₹2,000 from Prajwal" in rec3["message"], "Admin direct collection: Prajwal Month 1 (Bank)")

        # Interim summary check: 3 paid = ₹6,000
        sum1 = await get_kitty_summary("EDITH-TRIP-01", user=prajwal_admin)
        runner.check(sum1["fund_collected"] == 6000, "Trip Fund collected is now ₹6,000", f"₹{sum1['fund_collected']:,}")
        runner.check(sum1["kitty_balance"] == 6000, "Trip Fund balance is now ₹6,000", f"₹{sum1['kitty_balance']:,}")

        # Member UTR submission workflow for Nitish Month 1
        nitish_contribs_data = await get_my_contributions("EDITH-TRIP-01", user=nitish_member)
        m1_nitish = next(c for c in nitish_contribs_data["contributions"] if c["month_index"] == 1)
        
        sub_res = await submit_contribution_payment(
            group_code="EDITH-TRIP-01",
            contribution_id=m1_nitish["id"],
            payload=ContributionSubmit(utr_reference="UPI987654321000", payment_date=date.today(), proof_url=None),
            user=nitish_member,
        )
        runner.check("submitted" in sub_res["message"].lower(), "Nitish submits UTR reference 'UPI987654321000'")

        # Duplicate UTR reference rejection
        m2_nitish = next(c for c in nitish_contribs_data["contributions"] if c["month_index"] == 2)
        try:
            await submit_contribution_payment(
                group_code="EDITH-TRIP-01",
                contribution_id=m2_nitish["id"],
                payload=ContributionSubmit(utr_reference="UPI987654321000", payment_date=date.today()), # duplicate UTR
                user=nitish_member,
            )
            runner.check(False, "Duplicate UTR reference must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 409, "Duplicate UTR reference rejected with 409 Conflict")

        # Admin Prajwal verifies Nitish's Month 1 contribution
        ver_res = await verify_contribution_payment(
            group_code="EDITH-TRIP-01",
            contribution_id=m1_nitish["id"],
            admin=prajwal_admin,
        )
        runner.check("verified" in ver_res["message"].lower(), "Admin Prajwal verifies Nitish's contribution")

        # Now all 4 members have completed Month 1 -> ₹8,000
        sum2 = await get_kitty_summary("EDITH-TRIP-01", user=prajwal_admin)
        runner.check(sum2["fund_collected"] == 8000, "All 4 members paid Month 1: Total collected is ₹8,000", f"₹{sum2['fund_collected']:,}")
        runner.check(sum2["kitty_balance"] == 8000, "Trip Fund balance is ₹8,000", f"₹{sum2['kitty_balance']:,}")

        # Contribution Rejection & Resubmission Workflow:
        # Nitish submits Month 2 with a faulty UTR
        sub_m2 = await submit_contribution_payment(
            group_code="EDITH-TRIP-01",
            contribution_id=m2_nitish["id"],
            payload=ContributionSubmit(utr_reference="FAULTY_REF_123", payment_date=date.today()),
            user=nitish_member,
        )
        runner.check(sub_m2["status"] == "submitted", "Nitish submits Month 2 with reference 'FAULTY_REF_123'")

        # Admin Prajwal rejects Nitish's Month 2 contribution with reason
        rej_res = await reject_contribution_payment(
            group_code="EDITH-TRIP-01",
            contribution_id=m2_nitish["id"],
            payload=ContributionReject(reason="Bank transfer reference not found in statement"),
            admin=prajwal_admin,
        )
        runner.check("rejected" in rej_res["message"].lower(), "Admin Prajwal rejects faulty contribution with reason", rej_res["reason"])

        # Check record status is rejected
        rejected_record = await db.contributions.find_one({"_id": ObjectId(m2_nitish["id"])})
        runner.check(rejected_record["status"] == "rejected", "Contribution status is now 'rejected'")
        runner.check(rejected_record["rejection_reason"] == "Bank transfer reference not found in statement", "Rejection reason recorded in DB")

        # Nitish corrects and resubmits Month 2
        resub_m2 = await submit_contribution_payment(
            group_code="EDITH-TRIP-01",
            contribution_id=m2_nitish["id"],
            payload=ContributionSubmit(utr_reference="CORRECTED_UPI_777", payment_date=date.today()),
            user=nitish_member,
        )
        runner.check(resub_m2["status"] == "submitted", "Nitish resubmits Month 2 with corrected UTR 'CORRECTED_UPI_777'")

        # Admin verifies corrected Month 2
        ver_m2 = await verify_contribution_payment(
            group_code="EDITH-TRIP-01",
            contribution_id=m2_nitish["id"],
            admin=prajwal_admin,
        )
        runner.check("verified" in ver_m2["message"].lower(), "Admin verifies corrected Month 2 payment")

        # Fund balance is now 8000 + 2000 = 10000
        sum2b = await get_kitty_summary("EDITH-TRIP-01", user=prajwal_admin)
        runner.check(sum2b["kitty_balance"] == 10000, "Trip Fund balance is ₹10,000", f"₹{sum2b['kitty_balance']:,}")

        # Fund Spending Disbursement (Advance hotel booking: ₹2,500)
        disb_res = await create_kitty_disbursement(
            group_code="EDITH-TRIP-01",
            payload=KittyDisbursementCreate(
                amount=2500,
                category="Accommodation",
                description="Advance booking for Manali Riverside Cottage",
                recipient="Manali Cottages Ltd",
                disbursement_date=date.today(),
            ),
            admin=prajwal_admin,
        )
        runner.check(disb_res["new_balance"] == 7500, "Disbursement of ₹2,500 recorded from Trip Fund", disb_res["message"])

        # Verify fund balance after disbursement: 10000 - 2500 = 7500
        sum3 = await get_kitty_summary("EDITH-TRIP-01", user=prajwal_admin)
        runner.check(sum3["fund_disbursed"] == 2500, "Total fund disbursed is ₹2,500", f"₹{sum3['fund_disbursed']:,}")
        runner.check(sum3["kitty_balance"] == 7500, "Trip Fund remaining balance is exactly ₹7,500", f"₹{sum3['kitty_balance']:,}")

        # Over-Disbursement Rejection (Attempting to disburse ₹50,000 when only ₹7,500 available)
        try:
            await create_kitty_disbursement(
                group_code="EDITH-TRIP-01",
                payload=KittyDisbursementCreate(
                    amount=50000,
                    category="Transport",
                    description="Private helicopter charter (over-budget)",
                    recipient="Heli Air Ltd",
                    disbursement_date=date.today(),
                ),
                admin=prajwal_admin,
            )
            runner.check(False, "Over-disbursement must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 400, "Over-disbursement rejected with 400 Bad Request (Insufficient funds)")

        # Physical Custodian Audit / Balance Reconciliation
        reconcile_res = await reconcile_kitty_balance(
            group_code="EDITH-TRIP-01",
            payload=KittyReconcileRequest(
                actual_bank_balance=7500,
                notes="Physical passbook audit matched exact system balance ₹7,500",
                apply_adjustment=False,
            ),
            admin=prajwal_admin,
        )
        runner.check(reconcile_res["status"] == "balanced", "Physical custodian audit successfully executed", f"System: ₹{reconcile_res['system_balance']:,}, Actual: ₹{reconcile_res['actual_balance']:,}")

        # =====================================================================
        # FEATURE 4: SPLIT EXPENSES (EQUAL, PERCENTAGE, CUSTOM & REVERSALS)
        # =====================================================================
        runner.section("4. Split Expenses: Equal, Percentage, Custom Splits, Edge Cases & Reversals")

        p_id = str(prajwal_admin["_id"])
        pa_id = str(parichay_member["_id"])
        s_id = str(srujan_member["_id"])
        n_id = str(nitish_member["_id"])
        all_ids = [p_id, pa_id, s_id, n_id]

        # Expense 1: Equal Split - Prajwal pays ₹4,000 for dinner split 4 ways (₹1,000 each)
        exp1 = await add_expense(
            group_code="EDITH-TRIP-01",
            payload=ExpenseCreate(
                title="Dinner at Johnson's Cafe Manali",
                amount=4000,
                expense_date=date.today(),
                paid_by_user_id=p_id,
                category="Food & Dining",
                split_type="equal",
                participant_user_ids=all_ids,
                notes="Day 2 dinner with trout & cider",
            ),
            user=prajwal_admin,
        )
        runner.check(exp1["expense"]["amount"] == 4000, "Equal Split: ₹4,000 Dinner paid by Prajwal split 4 ways")

        # Expense 2: Equal Split - Parichay pays ₹1,200 for SUV fuel split 2 ways (₹600 each: Prajwal & Parichay)
        exp2 = await add_expense(
            group_code="EDITH-TRIP-01",
            payload=ExpenseCreate(
                title="Diesel top-up at Kullu fuel station",
                amount=1200,
                expense_date=date.today(),
                paid_by_user_id=pa_id,
                category="Transportation",
                split_type="equal",
                participant_user_ids=[pa_id, p_id],
                notes="Full tank top up",
            ),
            user=parichay_member,
        )
        runner.check(exp2["expense"]["amount"] == 1200, "Equal Split: ₹1,200 Fuel paid by Parichay split 2 ways")

        # Expense 3: Percentage Split - Srujan pays ₹2,000 for gear, 60% Srujan (₹1,200), 40% Nitish (₹800)
        # First test invalid percentage split (sum != 100)
        try:
            await add_expense(
                group_code="EDITH-TRIP-01",
                payload=ExpenseCreate(
                    title="Invalid Percentage Split",
                    amount=2000,
                    expense_date=date.today(),
                    paid_by_user_id=s_id,
                    category="Activities",
                    split_type="percentage",
                    participant_user_ids=[s_id, n_id],
                    splits=[
                        ExpenseSplitInput(user_id=s_id, share_percentage=40.0),
                        ExpenseSplitInput(user_id=n_id, share_percentage=40.0), # sum = 80% != 100%
                    ],
                ),
                user=srujan_member,
            )
            runner.check(False, "Invalid percentage split (sum != 100) must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 422, "Invalid percentage split rejected with 422 (must sum to 100)")

        # Valid Percentage Split
        exp3 = await add_expense(
            group_code="EDITH-TRIP-01",
            payload=ExpenseCreate(
                title="Trekking gear rental at Solang",
                amount=2000,
                expense_date=date.today(),
                paid_by_user_id=s_id,
                category="Activities",
                split_type="percentage",
                participant_user_ids=[s_id, n_id],
                splits=[
                    ExpenseSplitInput(user_id=s_id, share_percentage=60.0),
                    ExpenseSplitInput(user_id=n_id, share_percentage=40.0),
                ],
                notes="Boots and crampons",
            ),
            user=srujan_member,
        )
        runner.check(exp3["expense"]["amount"] == 2000, "Percentage Split: ₹2,000 Gear rental (60% Srujan, 40% Nitish)")

        # Expense 4: Custom Split - Prajwal pays ₹3,000, Custom share: Prajwal ₹1,000, Parichay ₹2,000
        # First test invalid custom split (sum != amount)
        try:
            await add_expense(
                group_code="EDITH-TRIP-01",
                payload=ExpenseCreate(
                    title="Invalid Custom Split",
                    amount=3000,
                    expense_date=date.today(),
                    paid_by_user_id=p_id,
                    category="Activities",
                    split_type="custom",
                    participant_user_ids=[p_id, pa_id],
                    splits=[
                        ExpenseSplitInput(user_id=p_id, share_amount=1000),
                        ExpenseSplitInput(user_id=pa_id, share_amount=1500), # sum = 2500 != 3000
                    ],
                ),
                user=prajwal_admin,
            )
            runner.check(False, "Custom split not adding to full amount must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 422, "Invalid custom split rejected with 422 (must sum to amount)")

        # Valid Custom Split
        exp4 = await add_expense(
            group_code="EDITH-TRIP-01",
            payload=ExpenseCreate(
                title="Special local guide and permits",
                amount=3000,
                expense_date=date.today(),
                paid_by_user_id=p_id,
                category="Activities",
                split_type="custom",
                participant_user_ids=[p_id, pa_id],
                splits=[
                    ExpenseSplitInput(user_id=p_id, share_amount=1000),
                    ExpenseSplitInput(user_id=pa_id, share_amount=2000),
                ],
                notes="Custom split: Prajwal 1000, Parichay 2000",
            ),
            user=prajwal_admin,
        )
        runner.check(exp4["expense"]["amount"] == 3000, "Custom Split: ₹3,000 Permits (Prajwal ₹1,000, Parichay ₹2,000)")

        # Expense Reversal Workflow:
        # Create a temporary mistake expense of ₹500
        temp_exp = await add_expense(
            group_code="EDITH-TRIP-01",
            payload=ExpenseCreate(
                title="Mistake Coffee entry to be reversed",
                amount=500,
                expense_date=date.today(),
                paid_by_user_id=p_id,
                category="Food & Dining",
                split_type="equal",
                participant_user_ids=[p_id, pa_id],
            ),
            user=prajwal_admin,
        )
        temp_id = temp_exp["id"]
        runner.check(temp_id is not None, "Temporary expense of ₹500 created for reversal test")

        # Reverse the mistake expense
        rev_res = await reverse_expense(
            group_code="EDITH-TRIP-01",
            expense_id=temp_id,
            reason="Accidental duplicate coffee invoice",
            user=prajwal_admin,
        )
        runner.check("successfully" in rev_res["message"].lower(), "Expense reversed successfully with reason")

        # Verify reversed status in DB
        rev_doc = await db.expenses.find_one({"_id": ObjectId(temp_id)})
        runner.check(rev_doc["status"] == "reversed", "Expense status in DB is 'reversed'")
        runner.check(rev_doc["reversal_reason"] == "Accidental duplicate coffee invoice", "Reversal reason stored in DB")

        # Verify listing
        all_exp_data = await list_expenses("EDITH-TRIP-01", user=prajwal_admin)
        runner.check(len(all_exp_data["expenses"]) == 5, "Expense list includes active and reversed entries (5 total)")

        # Verify Net Balances calculation:
        # Exp 1 (₹4000 paid by P, equal 4 ways): P +3000, Pa -1000, S -1000, N -1000
        # Exp 2 (₹1200 paid by Pa, equal 2 ways): P -600, Pa +600
        # Exp 3 (₹2000 paid by S, 60/40 S/N): S +800, N -800
        # Exp 4 (₹3000 paid by P, custom P:1000, Pa:2000): P +2000, Pa -2000
        # Reversal (₹500): excluded from balances!
        # Totals:
        # Prajwal: +3000 - 600 + 2000 = +4400
        # Parichay: -1000 + 600 - 2000 = -2400
        # Srujan: -1000 + 800 = -200
        # Nitish: -1000 - 800 = -1800
        # Net sum = +4400 - 2400 - 200 - 1800 = 0.00
        bal_data = await get_balances("EDITH-TRIP-01", user=prajwal_admin)
        user_balances = {b["user_id"]: b["net_balance"] for b in bal_data["member_balances"]}

        runner.check(user_balances[p_id] == 4400, "Prajwal net balance is +₹4,400 (owed back)", f"₹{user_balances[p_id]}")
        runner.check(user_balances[pa_id] == -2400, "Parichay net balance is -₹2,400 (owes)", f"₹{user_balances[pa_id]}")
        runner.check(user_balances[s_id] == -200, "Srujan net balance is -₹200 (owes)", f"₹{user_balances[s_id]}")
        runner.check(user_balances[n_id] == -1800, "Nitish net balance is -₹1,800 (owes)", f"₹{user_balances[n_id]}")

        # Total sum of all net balances must be zero
        net_sum = sum(user_balances.values())
        runner.check(net_sum == 0, "Sum of all net balances across group is exactly ₹0.00", f"Sum = {net_sum}")

        # =====================================================================
        # FEATURE 5: DEBT SETTLEMENT WORKFLOW & AUTHORIZATION
        # =====================================================================
        runner.section("5. Debt Settlement Workflow & Authorization Security")

        # Validation: Self-settlement rejection
        try:
            await record_settlement(
                group_code="EDITH-TRIP-01",
                payload=SettlementCreate(
                    from_user_id=pa_id,
                    to_user_id=pa_id, # Self settlement
                    amount=500,
                    settlement_date=date.today(),
                ),
                user=parichay_member,
            )
            runner.check(False, "Self-settlement must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 422, "Self-settlement rejected with 422 (cannot settle with oneself)")

        # Parichay proposes settlement of ₹2,400 to Prajwal
        settle_res = await record_settlement(
            group_code="EDITH-TRIP-01",
            payload=SettlementCreate(
                from_user_id=pa_id,
                to_user_id=p_id,
                amount=2400,
                settlement_date=date.today(),
                note="Settling full balance via GPay",
            ),
            user=parichay_member,
        )
        settle_id = settle_res["id"]
        runner.check(settle_res["status"] == "proposed", "Settlement proposal of ₹2,400 created (status: proposed)")

        # Security: Srujan (unrelated member) attempts to confirm Parichay's settlement to Prajwal
        try:
            await confirm_settlement(
                group_code="EDITH-TRIP-01",
                settlement_id=settle_id,
                user=srujan_member, # Unauthorized!
            )
            runner.check(False, "Unauthorized member must not confirm settlement")
        except HTTPException as e:
            runner.check(e.status_code == 403, "Unauthorized settlement confirmation blocked with 403 Forbidden")

        # Prajwal (recipient) confirms settlement
        confirm_res = await confirm_settlement(
            group_code="EDITH-TRIP-01",
            settlement_id=settle_id,
            user=prajwal_admin,
        )
        runner.check("confirmed" in confirm_res["message"].lower(), "Prajwal confirms settlement receipt: status is 'confirmed'")

        # Verify DB status
        settle_doc = await db.settlements.find_one({"_id": ObjectId(settle_id)})
        runner.check(settle_doc["status"] == "confirmed", "Settlement record updated to confirmed in DB")
        runner.check(settle_doc["confirmed_by"] == p_id, "Confirmed by field tracks Prajwal's user ID")

        # =====================================================================
        # FEATURE 6: ITINERARY PLANNING & ROUTE STOPS VALIDATIONS
        # =====================================================================
        runner.section("6. Itinerary Planning & Route Stop Validations")

        # Validation: Trip end date before start date
        try:
            await update_trip_plan(
                group_code="EDITH-TRIP-01",
                payload=TripPlanUpdate(
                    trip_title="Invalid Dates Trip",
                    trip_start_date=date(2027, 5, 20),
                    trip_end_date=date(2027, 5, 10), # End before start!
                    planned_trip_budget=96000,
                    stops=[],
                ),
                admin=prajwal_admin,
            )
            runner.check(False, "Trip end date before start date must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 422, "Trip end date before start date rejected with 422")

        # Validation: Stop departure date before arrival date
        try:
            await update_trip_plan(
                group_code="EDITH-TRIP-01",
                payload=TripPlanUpdate(
                    trip_title="Invalid Stop Dates Trip",
                    trip_start_date=date(2027, 5, 1),
                    trip_end_date=date(2027, 5, 10),
                    planned_trip_budget=96000,
                    stops=[
                        TripStop(destination="Manali", arrival_date=date(2027, 5, 5), departure_date=date(2027, 5, 3)), # Dep before arr!
                    ],
                ),
                admin=prajwal_admin,
            )
            runner.check(False, "Stop departure before arrival must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 422, "Stop departure before arrival rejected with 422")

        # Valid 5-stop Itinerary Update
        updated_stops = [
            TripStop(destination="Delhi", arrival_date=date(2027, 4, 15), departure_date=date(2027, 4, 16), notes="Assemble & overnight", transport="Flight", accommodation="Aerocity"),
            TripStop(destination="Manali", arrival_date=date(2027, 4, 16), departure_date=date(2027, 4, 19), notes="Acclimatize & local trails", transport="Tempo Traveler", accommodation="Old Manali Cottage"),
            TripStop(destination="Kaza / Spiti", arrival_date=date(2027, 4, 19), departure_date=date(2027, 4, 23), notes="Key Monastery, Langza, Hikkim", transport="4x4 SUV", accommodation="Homestay"),
            TripStop(destination="Shimla", arrival_date=date(2027, 4, 23), departure_date=date(2027, 4, 25), notes="Colonial ridge walk", transport="SUV", accommodation="Heritage Hotel"),
            TripStop(destination="Chandigarh", arrival_date=date(2027, 4, 25), departure_date=date(2027, 4, 26), notes="Farewell dinner before departure", transport="SUV", accommodation="City Center Hotel"),
        ]

        upd_plan = await update_trip_plan(
            group_code="EDITH-TRIP-01",
            payload=TripPlanUpdate(
                trip_title="EDITH Northern Grand Expedition 2027",
                trip_start_date=date(2027, 4, 15),
                trip_end_date=date(2027, 4, 26),
                planned_trip_budget=96000,
                stops=updated_stops,
                notes="Complete 5-stage loop through Himachal, Spiti and Punjab.",
            ),
            admin=prajwal_admin,
        )
        runner.check(upd_plan["trip_title"] == "EDITH Northern Grand Expedition 2027", "Itinerary title updated successfully")
        runner.check(len(upd_plan["trip_stops"]) == 5, "Itinerary contains 5 confirmed stops including Chandigarh")

        # =====================================================================
        # FEATURE 7: ROLE-BASED ACCESS CONTROL (RBAC) SECURITY ENFORCEMENT
        # =====================================================================
        runner.section("7. Role-Based Access Control (RBAC) Security Enforcement")

        # Regular member blocked from Admin Direct Collection
        try:
            await admin_record_collection(
                group_code="EDITH-TRIP-01",
                payload=AdminCollectPayment(user_id=pa_id, month_index=2, amount=2000, payment_mode="Cash"),
                admin=parichay_member,
            )
            runner.check(False, "Regular member must not record admin collection")
        except HTTPException as e:
            runner.check(e.status_code == 403, "Admin-only direct collection blocked for regular member (403 Forbidden)")

        # Regular member blocked from Trip Fund Disbursement
        try:
            await create_kitty_disbursement(
                group_code="EDITH-TRIP-01",
                payload=KittyDisbursementCreate(amount=500, category="Stay", description="test", recipient="test", disbursement_date=date.today()),
                admin=parichay_member,
            )
            runner.check(False, "Regular member must not disburse funds")
        except HTTPException as e:
            runner.check(e.status_code == 403, "Trip fund disbursement blocked for regular member (403 Forbidden)")

        # Regular member blocked from Verifying Contribution
        try:
            await verify_contribution_payment(
                group_code="EDITH-TRIP-01",
                contribution_id=m1_nitish["id"],
                admin=parichay_member,
            )
            runner.check(False, "Regular member must not verify contributions")
        except HTTPException as e:
            runner.check(e.status_code == 403, "Contribution verification blocked for regular member (403 Forbidden)")

        # Regular member blocked from Rejecting Contribution
        try:
            await reject_contribution_payment(
                group_code="EDITH-TRIP-01",
                contribution_id=m1_nitish["id"],
                payload=ContributionReject(reason="Unauthorized rejection"),
                admin=parichay_member,
            )
            runner.check(False, "Regular member must not reject contributions")
        except HTTPException as e:
            runner.check(e.status_code == 403, "Contribution rejection blocked for regular member (403 Forbidden)")

        # Regular member blocked from Updating Itinerary
        try:
            await update_trip_plan(
                group_code="EDITH-TRIP-01",
                payload=TripPlanUpdate(
                    trip_title="Hacked Title",
                    trip_start_date=date(2027, 4, 15),
                    trip_end_date=date(2027, 4, 26),
                    planned_trip_budget=96000,
                    stops=[],
                ),
                admin=parichay_member,
            )
            runner.check(False, "Regular member must not update trip plan")
        except HTTPException as e:
            runner.check(e.status_code == 403, "Trip plan update blocked for regular member (403 Forbidden)")

        # Regular member blocked from Reconciling Fund
        try:
            await reconcile_kitty_balance(
                group_code="EDITH-TRIP-01",
                payload=KittyReconcileRequest(actual_bank_balance=1000),
                admin=parichay_member,
            )
            runner.check(False, "Regular member must not reconcile fund")
        except HTTPException as e:
            runner.check(e.status_code == 403, "Fund reconciliation blocked for regular member (403 Forbidden)")

        # Regular member blocked from Viewing Audit Logs
        try:
            await admin_list_audit_logs(admin=parichay_member)
            runner.check(False, "Regular member must not access audit logs")
        except HTTPException as e:
            runner.check(e.status_code == 403, "Audit log viewing blocked for regular member (403 Forbidden)")

        # Admin accesses audit logs successfully
        admin_logs = await admin_list_audit_logs(limit=100, admin=prajwal_admin)
        runner.check(admin_logs["count"] >= 10, "Admin accesses full audit logs", f"{admin_logs['count']} entries tracked")

        # =====================================================================
        # FEATURE 8: 24/7 KEEP-ALIVE & AUTOMATED SMS DISPATCH
        # =====================================================================
        runner.section("8. 24/7 Keep-Alive & Automated SMS Reminders")

        # 1. Health check queries database
        h_res = await health()
        runner.check(h_res["status"] == "healthy", "Health endpoint status is healthy", h_res["status"])
        runner.check(h_res["database_connected"] is True, "Health check actively queried database (Supabase keep-alive verified)")

        # 2. Member phone update
        ph_res = await update_phone(PhoneUpdateRequest(phone="9876543210"), user=parichay_member)
        runner.check(ph_res["phone"] == "+919876543210", "Parichay updates mobile number for SMS alerts", ph_res["phone"])

        # 3. Invalid phone number rejection (less than 10 digits)
        try:
            await update_phone(PhoneUpdateRequest(phone="12345abcde"), user=parichay_member)
            runner.check(False, "Invalid short phone must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 422, "Invalid mobile number rejected with 422 (must be 10 digits)")

        # 4. Admin updates member phone
        adm_ph = await admin_update_member_phone(str(srujan_member["_id"]), PhoneUpdateRequest(phone="9876511111"), admin=prajwal_admin)
        runner.check(adm_ph["phone"] == "+919876511111", "Admin sets Srujan's mobile number for SMS alerts", adm_ph["phone"])

        # 5. Regular member blocked from triggering group reminders
        try:
            await trigger_contribution_reminders("EDITH-TRIP-01", admin=parichay_member)
            runner.check(False, "Regular member must not trigger reminders")
        except HTTPException as e:
            runner.check(e.status_code == 403, "Reminder trigger blocked for regular member (403 Forbidden)")

        # 6. Admin triggers contribution reminders for Month 2 (where Parichay & Srujan are pending)
        rem_res = await trigger_contribution_reminders("EDITH-TRIP-01", month_index=2, admin=prajwal_admin)
        runner.check("dispatched" in rem_res["message"].lower(), "Admin triggers automated SMS reminders for Month 2", rem_res["message"])
        runner.check(rem_res["dispatched"] >= 1, "At least 1 reminder SMS dispatched to pending members", f"{rem_res['dispatched']} sent")

        # 7. Check notification log
        notifs = await db.notifications.find({}).to_list()
        runner.check(len(notifs) >= 1, "Automated SMS notification logged in notifications table", f"{len(notifs)} logged")

        # 8. Physical custodian reconciliation WITH compensating adjustment (tests adjustment_type column)
        rec_adj = await reconcile_kitty_balance(
            group_code="EDITH-TRIP-01",
            payload=KittyReconcileRequest(actual_bank_balance=8000, apply_adjustment=True, notes="Interest credit adjustment"),
            admin=prajwal_admin,
        )
        runner.check(rec_adj["adjustment_applied"] is True and rec_adj["status"] == "balanced", "Custodian reconciliation adjustment persisted cleanly", rec_adj["status"])

        # =====================================================================
        # FEATURE 9: SAFAR AI PLANNER, BILL PHOTO ITEMIZED SPLIT, REVERTS & LB
        # =====================================================================
        runner.section("9. Safar AI Planner, Itemized Bill Photo Split, Reverts & Load Balancing")

        # 1. Cluster Load Balancing, Slot Claim Coordination & Ephemeral DB Pruning
        slot_key = f"test_cluster_slot_{int(time.time())}"
        claim1 = await db.try_claim_slot(slot_key)
        claim2 = await db.try_claim_slot(slot_key)
        runner.check(claim1 is True and claim2 is False, "Cluster advisory slot claim executes once across replicas")

        old_ts = datetime.now(timezone.utc) - timedelta(hours=72)
        old_notif_ts = datetime.now(timezone.utc) - timedelta(days=120)
        await db.audit_logs.insert_one({"action": "worker_slot", "resource_type": "system", "resource_id": "expired_slot", "timestamp": old_ts})
        await db.notifications.insert_one({"recipient_user_id": pa_id, "channel": "sms", "message_text": "Expired test reminder", "status": "delivered", "created_at": old_notif_ts})
        pre_audit_count = await db.audit_logs.count_documents({"action": {"$ne": "worker_slot"}})
        pruned = await db.prune_ephemeral_records()
        post_audit_count = await db.audit_logs.count_documents({"action": {"$ne": "worker_slot"}})
        expired_left = await db.audit_logs.count_documents({"resource_id": "expired_slot"})
        runner.check(
            pruned["pruned_slots"] >= 1 and pruned["pruned_notifications"] >= 1 and expired_left == 0 and pre_audit_count == post_audit_count,
            "Ephemeral DB storage pruning removes expired worker_slot/notification logs without touching financial audits",
        )

        old_env_url = os.environ.get("SUPABASE_DB_URL", "")
        runner.check(resolve_worker_count() == 1, "SQLite mode safely uses 1 ASGI worker")
        os.environ["SUPABASE_DB_URL"] = "postgresql://postgres.demo:pass@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
        runner.check(resolve_worker_count() >= 2, "PostgreSQL mode launches multi-worker load-balanced ASGI", f"{resolve_worker_count()} workers")
        os.environ["SUPABASE_DB_URL"] = old_env_url

        # 2. Safar AI Trip & Budget Planner (Explicit & Reverse Budget)
        ai_goa = await ai_generate_trip_plan(
            "EDITH-TRIP-01",
            AITripPlanRequest(origin_city="Bengaluru", destination="Goa", days=5, travelers=4, total_budget=65000, style="balanced", season="regular"),
            user=prajwal_admin,
        )
        bd = ai_goa["breakdown"]
        bd_sum = sum(bd.values())
        runner.check(ai_goa["estimated_total"] == bd_sum and bd_sum > 0, "Safar AI Goa plan cost breakdown sums accurately", f"₹{bd_sum:,}")
        runner.check(len(ai_goa["stops"]) >= 2 and ai_goa["per_person_cost"] > 0, "Safar AI plan includes multi-stop itinerary & per-person cost")

        ai_reverse = await ai_generate_trip_plan(
            "EDITH-TRIP-01",
            AITripPlanRequest(origin_city="Delhi", destination="", days=4, travelers=4, total_budget=40000, style="budget", season="offseason"),
            user=parichay_member,
        )
        runner.check(len(ai_reverse["recommendations"]) >= 3 and bool(ai_reverse["destination"]), "Safar Reverse Budgeting ranks affordable Indian circuits", ai_reverse["destination"])

        # 3. Receipt Text Extraction & Itemized "Who Ate What" Auto-Splitter + Photo Attachment
        parsed_bill = await parse_bill_items(
            "EDITH-TRIP-01",
            BillParseRequest(raw_text="Butter Chicken 420\n4x Butter Naan 160\nMasala Chai 120\nGST 5% 35\nTotal 735"),
            user=parichay_member,
        )
        runner.check(len(parsed_bill["items"]) == 3 and parsed_bill["tax_amount"] == 35, "Smart bill text extractor separated 3 dishes + ₹35 GST")

        # Test mismatched total rejection
        try:
            await add_expense(
                "EDITH-TRIP-01",
                ExpenseCreate(
                    title="Invalid Itemized Total",
                    amount=999,
                    expense_date=date.today(),
                    paid_by_user_id=p_id,
                    split_type="itemized",
                    participant_user_ids=[p_id, pa_id],
                    receipt_items=[ReceiptItemInput(name="Pizza", amount=500, shared_by=[p_id, pa_id])],
                    tax_amount=0,
                ),
                user=prajwal_admin,
            )
            runner.check(False, "Itemized sum mismatch must be rejected")
        except HTTPException as e:
            runner.check(e.status_code == 422, "Itemized amount mismatch rejected cleanly with 422")

        fake_jpeg = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEASABIAAD/"
        itemized_exp = await add_expense(
            "EDITH-TRIP-01",
            ExpenseCreate(
                title="Cafe Bill with Photo",
                amount=735,
                expense_date=date.today(),
                paid_by_user_id=p_id,
                category="Food & Dining",
                split_type="itemized",
                participant_user_ids=[p_id, pa_id, s_id, n_id],
                receipt_items=[
                    ReceiptItemInput(name="Butter Chicken", amount=420, shared_by=[p_id, pa_id]),
                    ReceiptItemInput(name="Butter Naan", amount=160, shared_by=[p_id, pa_id, s_id, n_id]),
                    ReceiptItemInput(name="Masala Chai", amount=120, shared_by=[s_id, n_id]),
                ],
                tax_amount=35,
                receipt_image=fake_jpeg,
            ),
            user=prajwal_admin,
        )
        splits_sum = sum(s["share_amount"] for s in itemized_exp["expense"]["splits"])
        runner.check(splits_sum == 735 and itemized_exp["expense"]["receipt_image"] == fake_jpeg, "Itemized bill + photo saved with exact ₹735 split total")
        # Cleanly reverse this temporary itemized expense so downstream baseline balances stay exact
        await reverse_expense("EDITH-TRIP-01", itemized_exp["id"], reason="Cleanup pre-restart test item", user=prajwal_admin)

        # 4. Admin Payment Reverts (Verified Contribution, Fund Disbursement & Settlement)
        rec_temp = await admin_record_collection(
            "EDITH-TRIP-01",
            AdminCollectPayment(user_id=pa_id, month_index=2, amount=2000, payment_mode="Cash"),
            admin=prajwal_admin,
        )
        temp_cid = rec_temp["contribution_id"]

        # Member blocked from reverting payment
        try:
            await revert_contribution_payment("EDITH-TRIP-01", temp_cid, RevertReasonRequest(reason="Hack"), admin=parichay_member)
            runner.check(False, "Regular member must not revert payments")
        except HTTPException as e:
            runner.check(e.status_code == 403, "Contribution revert blocked for regular member (403 Forbidden)")

        rev_c_res = await revert_contribution_payment("EDITH-TRIP-01", temp_cid, RevertReasonRequest(reason="Wrong entry"), admin=prajwal_admin)
        after_rev_sum = await get_kitty_summary("EDITH-TRIP-01", user=prajwal_admin)
        reverted_c_row = await db.contributions.find_one({"_id": ObjectId(temp_cid)})
        runner.check(after_rev_sum["fund_collected"] == 10000 and reverted_c_row["status"] == "pending", "Admin revert restored contribution to pending and deducted ₹2,000", rev_c_res["message"])

        # Fund disbursement revert test
        disb_temp = await create_kitty_disbursement(
            "EDITH-TRIP-01",
            KittyDisbursementCreate(amount=1000, category="other", description="Temp error advance", recipient="Test", disbursement_date=date.today()),
            admin=prajwal_admin,
        )
        try:
            await revert_kitty_disbursement("EDITH-TRIP-01", disb_temp["id"], RevertReasonRequest(reason="No"), admin=parichay_member)
            runner.check(False, "Member must not revert disbursements")
        except HTTPException as e:
            runner.check(e.status_code == 403, "Disbursement revert blocked for regular member (403 Forbidden)")
        rev_d_res = await revert_kitty_disbursement("EDITH-TRIP-01", disb_temp["id"], RevertReasonRequest(reason="Cancelled booking"), admin=prajwal_admin)
        runner.check(rev_d_res["new_balance"] == 8000, "Admin disbursement revert restored ₹1,000 back to fund balance", f"₹{rev_d_res['new_balance']:,}")

        # Settlement revert test
        set_tmp = await record_settlement(
            "EDITH-TRIP-01",
            SettlementCreate(from_user_id=s_id, to_user_id=p_id, amount=200, settlement_date=date.today()),
            user=srujan_member,
        )
        await confirm_settlement("EDITH-TRIP-01", set_tmp["id"], user=prajwal_admin)
        rev_s_res = await revert_settlement("EDITH-TRIP-01", set_tmp["id"], RevertReasonRequest(reason="Duplicate settlement"), user=prajwal_admin)
        rev_s_doc = await db.settlements.find_one({"_id": ObjectId(set_tmp["id"])})
        runner.check(rev_s_doc["status"] == "reversed" and "200" in rev_s_res["message"], "Admin settlement revert marked settlement reversed")

        # 5. Unified Single-Call /bootstrap Verification & Sanitized DB Diagnostics
        boot = await bootstrap_group_workspace("EDITH-TRIP-01", user=prajwal_admin)
        runner.check(
            boot["group"]["group_code"] == "EDITH-TRIP-01"
            and len(boot["members"]) == 4
            and len(boot["my_contributions"]) == 12
            and len(boot["all_contributions"]) == 48
            and boot["fund_summary"]["fund_collected"] == 10000
            and "database_error" in boot["server_info"],
            "Single-call /bootstrap returns full synchronized state cleanly",
        )
        scrubbed = _sanitize_db_error(
            Exception('connection failed for postgresql://postgres:TopSecretPwd99@db.example.supabase.co:5432/postgres\n(Background on this error at https://sqlalche.me/e/20/e3q8)'),
            'postgresql://postgres:TopSecretPwd99@db.example.supabase.co:5432/postgres',
        )
        runner.check(
            "TopSecretPwd99" not in scrubbed and "***@" in scrubbed and "Background on this error" not in scrubbed,
            "DB error sanitizer strips credentials/passwords from diagnostics",
            scrubbed,
        )

        # 6. Free SMS Providers (TextBee Bulk API / send-bulk-sms, SMS Gate & Telegram Bot Dispatch)
        runner.check(format_indian_e164("98765-43210") == "+919876543210" and format_indian_e164("123") is None, "E.164 Indian mobile normalizer works cleanly")
        import requests as req_lib
        captured_calls = []
        orig_req = req_lib.request
        orig_urlopen = urllib.request.urlopen

        class _FakeResp:
            def __init__(self, body): self._b = body.encode()
            def read(self): return self._b
            def __enter__(self): return self
            def __exit__(self, *a): return False

        class _FakeRequestsResp:
            def __init__(self, status_code, data_dict):
                self.status_code = status_code
                self._data = data_dict
                self.text = json.dumps(data_dict)
                self.reason = "OK" if status_code < 400 else "Error"
            def json(self):
                return self._data

        def _mock_requests_req(method, url, json=None, headers=None, timeout=12, **kwargs):
            captured_calls.append({"method": method, "url": url, "headers": dict(headers or {}), "body": json})
            return _FakeRequestsResp(200, {"success": True, "id": "mock_ok", "data": {"smsBatchId": "batch_tb_99", "successCount": 1, "failureCount": 0}, "ok": True, "result": {"message_id": 99}})

        saved_cfg = (
            app_settings.sms_enabled,
            app_settings.sms_provider,
            app_settings.textbee_api_key,
            app_settings.textbee_device_id,
            app_settings.sms_gate_username,
            app_settings.sms_gate_password,
            app_settings.telegram_bot_token,
            app_settings.telegram_chat_id,
        )
        try:
            req_lib.request = _mock_requests_req
            app_settings.sms_enabled = True
            app_settings.sms_provider = "auto"
            app_settings.textbee_api_key = "tb_free_key"
            app_settings.textbee_device_id = "dev_123"
            runner.check(resolve_sms_provider() == "textbee", "Auto-provider prioritizes free TextBee key")
            await send_notification(db, pa_id, "9876543210", "EDT_REMINDER_01", {"member_name": "Parichay", "amount": 2000, "month_cycle": "Dec-2026", "due_date": "10-Dec", "custodian_vpa": "Prajwal"})

            # Test TextBee bulk reminders dispatch (2 members -> 1 send-bulk-sms API request)
            await send_bulk_notifications(db, [
                {"recipient_user_id": pa_id, "phone_number": "9876543210", "template_name": "EDT_REMINDER_01", "variables": {"member_name": "Parichay", "amount": 2000, "month_cycle": "Dec-2026", "due_date": "10-Dec", "custodian_vpa": "Prajwal"}},
                {"recipient_user_id": s_id, "phone_number": "9876511111", "template_name": "EDT_REMINDER_01", "variables": {"member_name": "Srujan", "amount": 2000, "month_cycle": "Dec-2026", "due_date": "10-Dec", "custodian_vpa": "Prajwal"}},
            ])

            app_settings.textbee_api_key = ""
            app_settings.textbee_device_id = ""
            app_settings.sms_gate_username = "sguser"
            app_settings.sms_gate_password = "sgpass"
            runner.check(resolve_sms_provider() == "smsgate", "Auto-provider switches to free Android SMS Gate")
            await send_notification(db, pa_id, "9876543210", "EDT_REMINDER_01", {"member_name": "Parichay", "amount": 2000, "month_cycle": "Dec-2026", "due_date": "10-Dec", "custodian_vpa": "Prajwal"})

            app_settings.sms_gate_username = ""
            app_settings.sms_gate_password = ""
            app_settings.telegram_bot_token = "bot_tok"
            app_settings.telegram_chat_id = "-100123"
            runner.check(resolve_sms_provider() == "telegram", "Auto-provider switches cleanly to free Telegram Bot")
            await send_notification(db, pa_id, "9876543210", "EDT_REMINDER_01", {"member_name": "Parichay", "amount": 2000, "month_cycle": "Dec-2026", "due_date": "10-Dec", "custodian_vpa": "Prajwal"})

            runner.check(
                len(captured_calls) == 4
                and captured_calls[0]["url"].endswith("/gateway/send-bulk-sms")
                and captured_calls[0]["body"]["deviceId"] == "dev_123"
                and captured_calls[0]["body"]["messages"][0]["recipients"] == ["+919876543210"]
                and captured_calls[1]["url"].endswith("/gateway/send-bulk-sms")
                and len(captured_calls[1]["body"]["messages"]) == 2
                and "api.sms-gate.app" in captured_calls[2]["url"]
                and captured_calls[2]["body"]["phoneNumbers"] == ["+919876543210"]
                and "api.telegram.org" in captured_calls[3]["url"]
                and captured_calls[3]["body"]["chat_id"] == "-100123",
                "Verified exact HTTP payloads for TextBee send-bulk-sms (single & batch), SMS Gate, and Telegram dispatchers",
            )

            # Verify gateway HTTP errors surface cleanly inside error_detail
            def _mock_http_error(method, url, json=None, headers=None, timeout=12, **kwargs):
                return _FakeRequestsResp(401, {"message": "Invalid API key"})

            req_lib.request = _mock_http_error
            app_settings.telegram_bot_token = ""
            app_settings.textbee_api_key = "bad_key"
            fail_doc = await send_notification(db, pa_id, "9876543210", "EDT_REMINDER_01", {"member_name": "Parichay", "amount": 2000, "month_cycle": "Dec-2026", "due_date": "10-Dec", "custodian_vpa": "Prajwal"})
            runner.check(fail_doc["status"] == "failed" and "Invalid API key" in (fail_doc.get("error_detail") or ""), "Gateway HTTP errors capture exact JSON error detail")

            # Verify Gemini AQ. key header + Express Mode fallback + fenced JSON cleanup
            from app.services.ai_planner import _call_gemini_json
            gemini_urls = []
            def _mock_gemini(req, timeout=18):
                gemini_urls.append((req.full_url, dict(req.headers)))
                if "generativelanguage.googleapis.com" in req.full_url:
                    import io
                    raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b'{}'))
                return _FakeResp(json.dumps({"candidates": [{"content": {"parts": [{"text": "```json\n{\"ok\": true}\n```"}]}}]}))
            saved_gem = app_settings.gemini_api_key
            try:
                urllib.request.urlopen = _mock_gemini
                app_settings.gemini_api_key = "AQ.test_key_123"
                gem_out = _call_gemini_json([{"text": "hi"}])
                runner.check(
                    gem_out == {"ok": True}
                    and len(gemini_urls) == 2
                    and "aiplatform.googleapis.com" in gemini_urls[1][0]
                    and gemini_urls[0][1].get("X-goog-api-key") == "AQ.test_key_123",
                    "Gemini client supports AQ. keys via header + Vertex Express fallback",
                )
            finally:
                app_settings.gemini_api_key = saved_gem
        finally:
            req_lib.request = orig_req
            urllib.request.urlopen = orig_urlopen
            (
                app_settings.sms_enabled,
                app_settings.sms_provider,
                app_settings.textbee_api_key,
                app_settings.textbee_device_id,
                app_settings.sms_gate_username,
                app_settings.sms_gate_password,
                app_settings.telegram_bot_token,
                app_settings.telegram_chat_id,
            ) = saved_cfg

    # =====================================================================
    # FEATURE 10: LIVE HTTP PERSISTENCE ACROSS SERVER RESTART & REFRESH
    # =====================================================================
    runner.section("10. Live HTTP Persistence, Bootstrap, GZip & New Features Across Restarts")

    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        free_port = s.getsockname()[1]

    sub_env = {**os.environ, "SUPABASE_DB_URL": "", "SMS_ENABLED": "false", "GEMINI_API_KEY": "", "PYTHONDONTWRITEBYTECODE": "1"}
    base_url = f"http://127.0.0.1:{free_port}"
    local_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def start_uvicorn():
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(free_port), "--workers", "1"],
            cwd=str(WORKSPACE_ROOT),
            env=sub_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(40):
            try:
                with local_opener.open(f"{base_url}/health", timeout=1) as r:
                    if r.status == 200:
                        return proc
            except Exception:
                time.sleep(0.25)
        proc.terminate()
        raise RuntimeError("Test uvicorn server did not become healthy in time")

    def http_req(path, method="GET", token=None, body=None, extra_headers=None):
        hdrs = {"Content-Type": "application/json", **(extra_headers or {})}
        if token:
            hdrs["Authorization"] = f"Bearer {token}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"{base_url}{path}", data=data, headers=hdrs, method=method)
        with local_opener.open(req, timeout=5) as resp:
            raw_bytes = resp.read()
            ce = resp.headers.get("Content-Encoding", "")
            if "gzip" in ce.lower():
                import gzip
                raw_bytes = gzip.decompress(raw_bytes)
            return resp.status, dict(resp.headers), json.loads(raw_bytes.decode())

    proc1 = start_uvicorn()
    try:
        # 0. Verify HTML routes (/, /guest, /demo), static assets, security headers, and CVE protections
        for ui_route in ("/", "/guest", "/demo"):
            with local_opener.open(f"{base_url}{ui_route}", timeout=5) as root_resp:
                root_cc = root_resp.headers.get("Cache-Control", "")
                csp_hdr = root_resp.headers.get("Content-Security-Policy", "")
                xfo_hdr = root_resp.headers.get("X-Frame-Options", "")
                xcto_hdr = root_resp.headers.get("X-Content-Type-Options", "")
                html_body = root_resp.read().decode("utf-8", "ignore")
                runner.check(
                    root_resp.status == 200
                    and "no-store" in root_cc.lower()
                    and "guest-screen" in html_body
                    and "boot.js" in html_body
                    and "reveal-up" in html_body
                    and "onclick=" not in html_body
                    and "script-src 'self'" in csp_hdr
                    and "'unsafe-inline'" not in csp_hdr.split("script-src")[1].split(";")[0]
                    and xfo_hdr.upper() == "DENY"
                    and xcto_hdr.lower() == "nosniff",
                    f"Route {ui_route} served with strict CSP (no unsafe-inline scripts), OWASP headers & Apple motion UI",
                    f"CSP={csp_hdr}",
                )

        # Verify boot script + monochrome visual static assets serve cleanly
        with local_opener.open(f"{base_url}/js/boot.js", timeout=5) as boot_resp:
            boot_js = boot_resp.read().decode("utf-8", "ignore")
            runner.check(boot_resp.status == 200 and "data-boot-route" in boot_js, "Synchronous anti-flash /js/boot.js served cleanly")

        for img_path in ("/img/hero-himalayas.jpg", "/img/showcase-studio.jpg", "/img/sample-receipt.jpg"):
            with local_opener.open(f"{base_url}{img_path}", timeout=5) as img_resp:
                img_bytes = img_resp.read()
                img_ct = img_resp.headers.get("Content-Type", "")
                runner.check(img_resp.status == 200 and len(img_bytes) > 5000 and "image/" in img_ct.lower(), f"Static visual {img_path} served cleanly ({len(img_bytes)} bytes)", img_ct)

        # Security Pen-Test Checks: Path traversal / UNC StaticFiles block & Host header firewall
        for bad_path in ("/img/..%5c..%5c.env", "/../../etc/passwd"):
            try:
                local_opener.open(f"{base_url}{bad_path}", timeout=5)
                runner.check(False, f"Traversal path {bad_path} must be rejected")
            except urllib.error.HTTPError as e:
                runner.check(e.code in (400, 404), f"Blocked path traversal probe {bad_path} (HTTP {e.code})")

        try:
            http_req("/api/v1/notifications/webhook", "POST", body={"message_id": "fake", "status": "delivered"})
            runner.check(False, "Unauthenticated notification webhook must be rejected")
        except urllib.error.HTTPError as e:
            runner.check(e.code == 403, "Unauthenticated /notifications/webhook rejected with 403 Forbidden")

        _, _, sc_resp = http_req("/api/v1/demo/showcase", "GET")
        sc_dump = json.dumps(sc_resp)
        runner.check(
            sc_resp.get("isolated_sandbox") is True
            and len(sc_resp.get("highlights", [])) == 4
            and "Prajwal" not in sc_dump and "Parichay" not in sc_dump and "Srujan" not in sc_dump and "Nitish" not in sc_dump,
            "GET /api/v1/demo/showcase returns portfolio highlights with zero crew PII",
        )
        st_dp, _, dp_resp = http_req("/api/v1/demo/plan-trip", "POST", body={"origin_city": "Bengaluru", "destination": "Goa", "days": 5, "travelers": 4, "total_budget": 60000})
        runner.check(st_dp == 200 and dp_resp.get("engine") == "safar-india-planner" and len(dp_resp.get("stops", [])) >= 2, "POST /api/v1/demo/plan-trip calculates stateless trip cost for public visitors")

        # 1. Login via HTTP and verify Cache-Control: no-store
        st, hdrs, login_resp = http_req("/api/v1/auth/login", "POST", body={"email": "Prajwal", "password": os.getenv("ADMIN_PASSWORD", "Prajwal784")})
        tok = login_resp["access_token"]
        runner.check(st == 200 and bool(tok), "HTTP Login succeeded on live ASGI server")
        cc = hdrs.get("Cache-Control", hdrs.get("cache-control", ""))
        runner.check("no-store" in cc.lower(), "API responses include Cache-Control: no-store against stale refresh", cc)

        # 2. Check /health, /api/v1/info & single-call /bootstrap with GZip compression
        _, _, health_resp = http_req("/health", "GET")
        runner.check("database_error" in health_resp and "database" in health_resp, "/health exposes database & sanitized database_error field")
        _, _, info_resp = http_req("/api/v1/info", "GET", token=tok)
        runner.check("is_supabase" in info_resp and "database_mode" in info_resp and "database_error" in info_resp, "/api/v1/info returns database_mode, is_supabase & database_error metadata")
        st_b, hdrs_b, boot_http = http_req("/api/v1/groups/EDITH-TRIP-01/bootstrap", "GET", token=tok, extra_headers={"Accept-Encoding": "gzip"})
        runner.check(st_b == 200 and len(boot_http["members"]) == 4 and "gzip" in hdrs_b.get("Content-Encoding", hdrs_b.get("content-encoding", "")).lower(), "Live HTTP /bootstrap serves full workspace compressed via GZip")

        # 2b. Live HTTP Safar AI Trip Planner & Destination Sync Check
        _, _, ai_http = http_req("/api/v1/groups/EDITH-TRIP-01/ai/plan-trip", "POST", token=tok, body={"origin_city": "Mumbai", "destination": "Goa", "days": 4, "travelers": 4, "total_budget": 50000})
        runner.check(ai_http["destination"] and len(ai_http["stops"]) >= 2, "Live HTTP /ai/plan-trip generated Goa plan")
        st_tp, _, tp_resp = http_req(
            "/api/v1/groups/EDITH-TRIP-01/trip-plan",
            "PATCH",
            token=tok,
            body={
                "trip_title": ai_http["trip_title"],
                "trip_start_date": ai_http["trip_start_date"],
                "trip_end_date": ai_http["trip_end_date"],
                "planned_trip_budget": ai_http["estimated_total"],
                "notes": ai_http["notes"],
                "stops": ai_http["stops"],
            },
        )
        runner.check(st_tp == 200 and tp_resp.get("trip_destination") != "Manali & Spiti Valley" and "Goa" in (tp_resp.get("trip_destination") or ""), "PATCH /trip-plan automatically updates trip_destination to Goa")
        # Restore default baseline trip plan for clean local fixture state
        http_req(
            "/api/v1/groups/EDITH-TRIP-01/trip-plan",
            "PATCH",
            token=tok,
            body={
                "trip_title": "EDITH Northern Expedition",
                "trip_destination": "Manali & Spiti Valley",
                "trip_start_date": "2027-04-15",
                "trip_end_date": "2027-04-25",
                "planned_trip_budget": 96000,
                "notes": "Official 4-member road trip through Himachal & Ladakh.",
                "stops": [],
            },
        )

        item_body = {
            "title": "Live HTTP Dinner Photo",
            "category": "Food & Dining",
            "amount": 500,
            "paid_by_user_id": next(m["id"] for m in boot_http["members"] if m["name"] == "Prajwal"),
            "split_type": "itemized",
            "participant_user_ids": [next(m["id"] for m in boot_http["members"] if m["name"] == "Prajwal"), next(m["id"] for m in boot_http["members"] if m["name"] == "Parichay")],
            "receipt_items": [{"name": "Pasta", "amount": 500, "shared_by": [next(m["id"] for m in boot_http["members"] if m["name"] == "Prajwal"), next(m["id"] for m in boot_http["members"] if m["name"] == "Parichay")]}],
            "tax_amount": 0,
            "receipt_image": "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEASABIAAD/",
            "expense_date": date.today().isoformat(),
        }
        st_it, _, _ = http_req("/api/v1/groups/EDITH-TRIP-01/expenses", "POST", token=tok, body=item_body)
        runner.check(st_it == 201, "Live HTTP itemized bill photo expense saved")

        # 3. Record Month 3 contribution for Prajwal via admin-collect HTTP endpoint
        _, _, members_resp = http_req("/api/v1/groups/EDITH-TRIP-01/members", "GET", token=tok)
        prajwal_id = next(m["id"] for m in members_resp["members"] if m["name"] == "Prajwal")
        st_col, _, col_resp = http_req(
            "/api/v1/groups/EDITH-TRIP-01/kitty/contributions/admin-collect",
            "POST",
            token=tok,
            body={"user_id": prajwal_id, "month_index": 3, "amount": 2000, "payment_mode": "Google Pay", "notes": "Live HTTP persistence test"},
        )
        runner.check(st_col == 200 and "2,000" in col_resp["message"], "HTTP admin-collect recorded Month 3 payment (₹2,000)")

        # 4. Duplicate collection for same verified month blocked with 409
        try:
            http_req(
                "/api/v1/groups/EDITH-TRIP-01/kitty/contributions/admin-collect",
                "POST",
                token=tok,
                body={"user_id": prajwal_id, "month_index": 3, "amount": 2000, "payment_mode": "Google Pay"},
            )
            runner.check(False, "Duplicate admin-collect for already verified month must return 409")
        except urllib.error.HTTPError as e:
            runner.check(e.code == 409, "Duplicate admin-collect blocked with 409 Conflict")

        # 5. Check contributions/my includes user_id & member_name (fixes Submit UTR button visibility)
        _, _, parichay_login = http_req("/api/v1/auth/login", "POST", body={"email": "Parichay", "password": "Parichay392"})
        _, _, p_my = http_req("/api/v1/groups/EDITH-TRIP-01/kitty/contributions/my", "GET", token=parichay_login["access_token"])
        first_c = p_my["contributions"][0]
        runner.check(bool(first_c.get("user_id")) and first_c.get("member_name") == "Parichay", "/contributions/my includes user_id & member_name for UI controls")

        # 6. Check balances includes both balances dict & member_balances, plus /settlements & /audit-logs
        _, _, bal_resp = http_req("/api/v1/groups/EDITH-TRIP-01/balances", "GET", token=tok)
        runner.check("balances" in bal_resp and "member_balances" in bal_resp, "/balances returns both balances map and member_balances array")
        _, _, set_resp = http_req("/api/v1/groups/EDITH-TRIP-01/settlements", "GET", token=tok)
        runner.check("settlements" in set_resp and set_resp["count"] >= 1, "GET /settlements returns recorded settlements")
        _, _, aud_resp = http_req("/api/v1/admin/audit-logs?limit=10", "GET", token=tok)
        runner.check("audit_logs" in aud_resp and aud_resp["count"] >= 1, "GET /admin/audit-logs returns audit_logs array")

        # 6c. Security checks: XSS/SVG receipt blocked, audit limit bounded & Host confusion blocked
        try:
            http_req(
                "/api/v1/groups/EDITH-TRIP-01/expenses",
                "POST",
                token=tok,
                body={
                    "title": "SVG XSS Probe",
                    "category": "Other",
                    "amount": 100,
                    "paid_by_user_id": prajwal_id,
                    "split_type": "equal",
                    "participant_user_ids": [prajwal_id],
                    "receipt_image": "data:image/svg+xml;base64,PHN2ZyBvbmxvYWQ9YWxlcnQoMSk+PC9zdmc+",
                    "expense_date": date.today().isoformat(),
                },
            )
            runner.check(False, "SVG receipt_image XSS payload must be rejected")
        except urllib.error.HTTPError as e:
            runner.check(e.code == 422, "Stored XSS/SVG receipt_image rejected with 422 Unprocessable Entity")

        try:
            http_req("/api/v1/admin/audit-logs?limit=99999", "GET", token=tok)
            runner.check(False, "Unbounded limit query must be rejected")
        except urllib.error.HTTPError as e:
            runner.check(e.code == 422, "Unbounded /audit-logs?limit=99999 rejected with 422")

        # 6b. Check Admin /notifications/status and /notifications/test (+ Member 403 RBAC)
        st_ns, _, ns_resp = http_req("/api/v1/notifications/status", "GET", token=tok)
        runner.check(st_ns == 200 and "provider" in ns_resp and "recent_logs" in ns_resp, "GET /notifications/status returns gateway status and recent logs")
        st_nt, _, nt_resp = http_req("/api/v1/notifications/test", "POST", token=tok, body={"phone": "9876543210"})
        runner.check(st_nt == 200 and nt_resp.get("simulated") is True, "POST /notifications/test works for Admin cleanly")
        try:
            http_req("/api/v1/notifications/test", "POST", token=parichay_login["access_token"], body={"phone": "9876543210"})
            runner.check(False, "Regular member must not trigger Admin test SMS")
        except urllib.error.HTTPError as e:
            runner.check(e.code == 403, "POST /notifications/test blocked for regular member (403 Forbidden)")

        # Capture totals before full server restart
        _, _, pre_sum = http_req("/api/v1/groups/EDITH-TRIP-01/kitty/summary", "GET", token=tok)
        expected_collected = pre_sum["fund_collected"]
        expected_balance = pre_sum["kitty_balance"]
        runner.check(expected_collected == 12000 and expected_balance == 10000, "Pre-restart Fund Collected ₹12,000 and Balance ₹10,000 confirmed", f"Collected: ₹{expected_collected}, Balance: ₹{expected_balance}")
    finally:
        proc1.terminate()
        proc1.wait(timeout=5)

    # Start a BRAND NEW uvicorn server instance (simulates full page refresh after server restart)
    proc2 = start_uvicorn()
    try:
        # Verify existing JWT token still authenticates after server restart and data did NOT reset to 0!
        st2, _, post_sum = http_req("/api/v1/groups/EDITH-TRIP-01/kitty/summary", "GET", token=tok)
        runner.check(st2 == 200 and post_sum["fund_collected"] == expected_collected and post_sum["kitty_balance"] == expected_balance,
                     "Post-restart refresh retains 100% of recorded payments (0 data reset)",
                     f"Collected: ₹{post_sum['fund_collected']}, Balance: ₹{post_sum['kitty_balance']}")

        _, _, post_bal = http_req("/api/v1/groups/EDITH-TRIP-01/balances", "GET", token=tok)
        runner.check(post_bal["total_expenses"] == 10700, "Post-restart shared expenses (incl. itemized bill photo) retained", f"Total: ₹{post_bal['total_expenses']}")

        _, _, post_boot = http_req("/api/v1/groups/EDITH-TRIP-01/bootstrap", "GET", token=tok)
        live_item_exp = next((e for e in post_boot["expenses"] if e["title"] == "Live HTTP Dinner Photo"), None)
        runner.check(live_item_exp is not None and bool(live_item_exp.get("receipt_image")), "Post-restart /bootstrap retains attached receipt photo & itemized items")

        _, _, post_my = http_req("/api/v1/groups/EDITH-TRIP-01/kitty/contributions/my", "GET", token=tok)
        m3_row = next(c for c in post_my["contributions"] if c["month_index"] == 3)
        runner.check(m3_row["status"] == "verified" and m3_row["amount_paid"] == 2000, "Month 3 direct collection persisted as verified across restart")

        # Verify invalid/tampered token fails cleanly with 401
        try:
            http_req("/api/v1/groups/mine", "GET", token="invalid.jwt.token")
            runner.check(False, "Invalid JWT must fail with 401")
        except urllib.error.HTTPError as e:
            runner.check(e.code == 401, "Invalid JWT returns 401 Unauthorized (triggers UI re-login instead of showing 0)")

        # Verify password change invalidates old JWTs via token_version rotation (and revert back cleanly)
        _, _, cp_res = http_req(
            "/api/v1/auth/change-password",
            "POST",
            token=tok,
            body={"current_password": os.getenv("ADMIN_PASSWORD", "Prajwal784"), "new_password": "PrajwalTmpSec9"},
        )
        rotated_tok = cp_res.get("access_token")
        runner.check(bool(rotated_tok) and rotated_tok != tok, "POST /auth/change-password returns fresh rotated JWT")
        try:
            http_req("/api/v1/groups/mine", "GET", token=tok)
            runner.check(False, "Pre-rotation JWT must be revoked after password change")
        except urllib.error.HTTPError as e:
            runner.check(e.code == 401, "Old JWT revoked immediately with 401 after password change (token_version check)")
        _, _, cp_rev = http_req(
            "/api/v1/auth/change-password",
            "POST",
            token=rotated_tok,
            body={"current_password": "PrajwalTmpSec9", "new_password": os.getenv("ADMIN_PASSWORD", "Prajwal784")},
        )
        runner.check("successfully" in cp_rev.get("message", "").lower(), "Restored admin password cleanly with rotated session token")
    finally:
        proc2.terminate()
        proc2.wait(timeout=5)

    print(f"\n{'='*75}")
    print(f"🎉 FINAL TEST RESULTS: {runner.passed} PASSED | {runner.failed} FAILED")
    print(f"{'='*75}\n")
    if runner.failed > 0:
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(run_all_feature_tests())
