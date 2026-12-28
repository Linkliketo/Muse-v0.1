"""M5 live API smoke against real backend 8000 (contract v0.3.0).

Verifies existing-account flows without needing the email stub code:
login -> pass application create/duplicate -> admin create pass batch -> admin approve account mode
-> account pass-grants plaintext -> redeem -> claimed/null plaintext -> admin email mode -> reject flow -> admin 403.

Credentials are read ONLY from environment variables:
  M5_USER_EMAIL / M5_USER_PASSWORD
  M5_ADMIN_EMAIL / M5_ADMIN_PASSWORD (fallback root .env BOOTSTRAP_ADMIN_EMAIL/PASSWORD)
Never prints passwords or tokens. Unique timestamped prefix avoids collisions.
"""
from __future__ import annotations

import os
import sys
import time
import uuid
from pathlib import Path

import requests

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

API = os.environ.get("M5_API_BASE", "http://127.0.0.1:8000/api/v1")
ROOT = Path(__file__).resolve().parents[2]


def load_root_env() -> dict[str, str]:
    env: dict[str, str] = {}
    path = ROOT / ".env"
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def check(cond: bool, message: str) -> None:
    if not cond:
        raise AssertionError(message)


def login(email: str, password: str) -> tuple[str, dict]:
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=15)
    check(r.status_code == 200, f"login failed: {r.status_code} {r.text[:160]}")
    data = r.json()["data"]
    return data["access_token"], data["user"]


def headers(token: str, idem: str | None = None) -> dict[str, str]:
    h = {"Authorization": f"Bearer {token}"}
    if idem:
        h["Idempotency-Key"] = idem
    return h


def main() -> None:
    root_env = load_root_env()
    user_email = os.environ.get("M5_USER_EMAIL", "")
    user_password = os.environ.get("M5_USER_PASSWORD", "")
    admin_email = os.environ.get("M5_ADMIN_EMAIL") or root_env.get("BOOTSTRAP_ADMIN_EMAIL", "")
    admin_password = os.environ.get("M5_ADMIN_PASSWORD") or root_env.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    check(bool(user_email and user_password), "set M5_USER_EMAIL / M5_USER_PASSWORD")
    check(bool(admin_email and admin_password), "set M5_ADMIN_EMAIL / M5_ADMIN_PASSWORD or BOOTSTRAP_ADMIN_* in root .env")

    ts = str(int(time.time()))
    contact_email = f"m5live{ts}@example.com"

    print("[1] Health + user/admin login + M5 endpoints exist", flush=True)
    health = requests.get(f"{API}/health", timeout=10)
    check(health.status_code == 200 and health.json()["data"]["status"] == "ok", "backend health ok")
    user_token, user = login(user_email, user_password)
    admin_token, admin = login(admin_email, admin_password)
    check(admin.get("role") == "admin", "admin role")
    print("  user login 200; admin login 200", flush=True)

    # Create a unique pass batch (2 tide passes) for approval tests.
    batch_resp = requests.post(
        f"{API}/admin/passes",
        headers=headers(admin_token),
        json={
            "batch_name": f"M5联调批次{ts}",
            "note": "M5 live smoke",
            "ticket_type": "tide_pass",
            "scope_type": "restricted",
            "allowed_targets": ["series:muse"],
            "quantity": 2,
            "max_activations": 1,
            "duration_hours": 168,
            "redeem_deadline_at": None,
            "is_unlimited_quota": True,
            "max_concurrency": 3,
            "quota_config": None,
            "is_canary_allowed": False,
        },
        timeout=20,
    )
    check(batch_resp.status_code == 201, f"admin create pass batch -> {batch_resp.status_code} {batch_resp.text[:200]}")
    generated = batch_resp.json()["data"]["passes"]
    check(len(generated) == 2, "two passes generated")
    print("  admin POST /admin/passes -> 201 (2 passes)", flush=True)

    print("[2] User pass application: create -> duplicate pending 409 -> me", flush=True)
    payload = {
        "contact_email": contact_email,
        "real_name": "M5 联调同学",
        "organization": "中国地质大学",
        "department": "计算机学院",
        "identity_type": "student",
        "education_info": "学号 2026LIVE；研究方向：多模态情感计算。",
        "reason": "M5 真实后端联调申请。",
        "requested_series": ["muse", "mind"],
    }
    app_resp = requests.post(f"{API}/pass-applications", headers=headers(user_token), json=payload, timeout=15)
    check(app_resp.status_code == 201, f"create application -> {app_resp.status_code} {app_resp.text[:200]}")
    app = app_resp.json()["data"]
    check(app["status"] == "pending" and app["review_note"] is None, "new application pending")
    check(app["requested_series"] == ["muse", "mind"], "requested_series echoed")
    dup = requests.post(f"{API}/pass-applications", headers=headers(user_token), json=payload, timeout=15)
    check(dup.status_code == 409 and dup.json()["code"] == "PASS_APPLICATION_PENDING", f"duplicate pending -> {dup.status_code}")
    mine = requests.get(f"{API}/pass-applications/me", headers=headers(user_token), timeout=15)
    check(mine.status_code == 200 and any(i["id"] == app["id"] for i in mine.json()["data"]["items"]), "own application listed")
    print(f"  POST /pass-applications -> 201 ({app['id'][:8]}...), duplicate -> 409 PASS_APPLICATION_PENDING, GET /me 200", flush=True)

    print("[3] Admin review list + approve account mode + user grant plaintext + redeem", flush=True)
    pending = requests.get(f"{API}/admin/pass-applications", headers=headers(admin_token), params={"status": "pending"}, timeout=15)
    check(pending.status_code == 200, f"admin list -> {pending.status_code}")
    listed = next((i for i in pending.json()["data"]["items"] if i["id"] == app["id"]), None)
    check(listed is not None and listed.get("user_email") == user["email"], "admin list shows applicant account email")
    approve_payload = {
        "pass_id": generated[0]["id"],
        "delivery_mode": "account",
        "note": "M5 live smoke approved",
    }
    approve = requests.post(
        f"{API}/admin/pass-applications/{app['id']}/approve",
        headers=headers(admin_token),
        json=approve_payload,
        timeout=20,
    )
    check(approve.status_code == 200, f"approve account -> {approve.status_code} {approve.text[:240]}")
    grant = approve.json()["data"]
    check(grant["delivery_mode"] == "account" and grant["status"] == "unclaimed", "grant unclaimed account")
    check("pass_plain" not in grant, "approve response never returns plaintext")
    print("  admin approve (account) -> 200 PassGrant (no plaintext)", flush=True)

    grants_resp = requests.get(f"{API}/account/pass-grants", headers=headers(user_token), timeout=15)
    check(grants_resp.status_code == 200, f"get grants -> {grants_resp.status_code}")
    account_grant = next((g for g in grants_resp.json()["data"]["items"] if g["id"] == grant["id"]), None)
    check(account_grant is not None and account_grant["pass_plain"] == generated[0]["pass_plain"], "account plaintext visible to owner")
    summary = requests.get(f"{API}/account/summary", headers=headers(user_token), timeout=15)
    check(summary.status_code == 200, "account summary 200")
    summary_grant = next((g for g in summary.json()["data"]["granted_passes"] if g["id"] == grant["id"]), None)
    check(summary_grant is not None and summary_grant["pass_plain"] == generated[0]["pass_plain"], "summary granted_passes includes plaintext")
    mine2 = requests.get(f"{API}/pass-applications/me", headers=headers(user_token), timeout=15).json()["data"]["items"]
    mine_app = next(i for i in mine2 if i["id"] == app["id"])
    check(mine_app["status"] == "approved" and mine_app["review_note"] == "M5 live smoke approved", "application approved + note")

    redeem = requests.post(
        f"{API}/passes/redeem",
        headers=headers(user_token, str(uuid.uuid4())),
        json={"pass_plain": generated[0]["pass_plain"]},
        timeout=20,
    )
    check(redeem.status_code == 200, f"redeem grant plaintext -> {redeem.status_code} {redeem.text[:200]}")
    grants_after = requests.get(f"{API}/account/pass-grants", headers=headers(user_token), timeout=15).json()["data"]["items"]
    claimed = next(g for g in grants_after if g["id"] == grant["id"])
    check(claimed["status"] == "claimed" and claimed["pass_plain"] is None and claimed.get("claimed_at"), "claimed grant hides plaintext")
    print("  /account/pass-grants plaintext visible -> /passes/redeem 200 -> claimed & pass_plain null", flush=True)

    print("[4] Admin email mode + reject flow + non-admin 403", flush=True)
    app2_resp = requests.post(f"{API}/pass-applications", headers=headers(user_token), json=payload, timeout=15)
    check(app2_resp.status_code == 201, f"second application -> {app2_resp.status_code}")
    app2 = app2_resp.json()["data"]
    approve_email = requests.post(
        f"{API}/admin/pass-applications/{app2['id']}/approve",
        headers=headers(admin_token),
        json={"pass_id": generated[1]["id"], "delivery_mode": "email", "note": "emailed"},
        timeout=20,
    )
    check(approve_email.status_code == 200, f"approve email -> {approve_email.status_code} {approve_email.text[:200]}")
    email_grant = approve_email.json()["data"]
    check(email_grant["delivery_mode"] == "email" and email_grant.get("emailed_at"), "email grant has emailed_at")
    check("pass_plain" not in email_grant, "email approve response has no plaintext")
    grants2 = requests.get(f"{API}/account/pass-grants", headers=headers(user_token), timeout=15).json()["data"]["items"]
    eg = next(g for g in grants2 if g["id"] == email_grant["id"])
    check(eg["pass_plain"] is None and eg["status"] == "unclaimed", "email grant plaintext hidden in account")
    # Third application -> reject.
    app3_resp = requests.post(f"{API}/pass-applications", headers=headers(user_token), json=payload, timeout=15)
    check(app3_resp.status_code == 201, f"third application -> {app3_resp.status_code}")
    app3 = app3_resp.json()["data"]
    reject = requests.post(
        f"{API}/admin/pass-applications/{app3['id']}/reject",
        headers=headers(admin_token),
        json={"reason": "M5 live smoke 拒绝原因"},
        timeout=15,
    )
    check(reject.status_code == 200, f"reject -> {reject.status_code} {reject.text[:200]}")
    rejected = reject.json()["data"]
    check(rejected["status"] == "rejected" and rejected["review_note"] == "M5 live smoke 拒绝原因", "rejected + review_note")
    forbidden = requests.get(f"{API}/admin/pass-applications", headers=headers(user_token), timeout=15)
    check(forbidden.status_code == 403, f"non-admin admin list -> {forbidden.status_code}")
    print("  email mode approve 200 (emailed_at set, no plaintext), reject 200, non-admin 403", flush=True)

    print("M5 LIVE SMOKE PASSED", flush=True)


if __name__ == "__main__":
    main()
