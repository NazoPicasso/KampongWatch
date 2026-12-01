"""
Seed mock data across all KampongWatch tables via the live API for frontend/backend testing.

Usage (server must be running, e.g. `uvicorn server:app --port 8123`):
  ./agents-venv/bin/python seed_mock_data.py [--base-url http://localhost:8123]

Creates, in FK order: auth users (+ profiles) -> webpages -> votes -> claims -> scams -> appeals.
Prints a summary of created ids at the end.
"""

from __future__ import annotations

import argparse
import sys
import uuid

import requests

USERS = [
    {"email": "kampong_watcher@example.com", "password": "seedpass123", "user_name": "kampong_watcher", "credibility": 42},
    {"email": "auntie_lim@example.com", "password": "seedpass123", "user_name": "auntie_lim", "credibility": 18},
    {"email": "uncle_tan@example.com", "password": "seedpass123", "user_name": "uncle_tan", "credibility": 7},
]

WEBPAGES = [
    {
        "webpage_url": "https://verify-account-dbs.tk/login",
        "webpage_text": "URGENT: Your DBS account has been suspended. Verify your details within 24 hours to avoid permanent closure.",
        "webpage_site_name": "verify-account-dbs.tk",
        "webpage_photos": [],
    },
    {
        "webpage_url": "https://cpf-bonus-payout.gq/claim",
        "webpage_text": "BREAKING: CPF is giving out a $5000 bonus to all Singaporeans this month. Click to claim before the deadline.",
        "webpage_site_name": "cpf-bonus-payout.gq",
        "webpage_photos": [],
    },
    {
        "webpage_url": "https://singpost-redelivery.ml/track",
        "webpage_site_name": "singpost-redelivery.ml",
        "webpage_text": "Your parcel could not be delivered. Pay a small redelivery fee of $1.50 to reschedule.",
        "webpage_photos": [],
    },
]

# (webpage index, scam_type, description, confidence_score, reported_by index or None)
SCAMS = [
    (0, "phishing", "Look-alike DBS login portal harvesting online banking credentials via a free TLD domain.", 0.94, 0),
    (1, "impersonation_scam", "Fake CPF Board announcement promising a cash bonus to harvest personal/bank details.", 0.88, 1),
    (2, "delivery_scam", "SingPost redelivery-fee phishing page requesting card details for a token payment.", 0.81, None),
]

# (webpage index, user index, vote_type)
VOTES = [
    (0, 0, "up"),
    (0, 1, "up"),
    (0, 2, "down"),
    (1, 1, "escalate"),
    (1, 2, "up"),
    (2, 0, "up"),
]

# (webpage index, user index, claim_text, status)
CLAIMS = [
    (1, 0, "CPF is giving a $5000 bonus to all Singaporeans this month.", "verified_false"),
    (1, 1, "The linked page is an official CPF Board announcement.", "verified_false"),
    (2, 2, "SingPost charges a redelivery fee collected through this external link.", "unverified"),
]

# (webpage index, user index, reason, status)
APPEALS = [
    (0, 2, "This is our company's legitimate landing page, not a phishing site.", "pending"),
]


def post(base_url: str, path: str, json: dict, *, expect: int = 201) -> dict:
    resp = requests.post(f"{base_url}{path}", json=json, timeout=30)
    if resp.status_code != expect:
        print(f"  ! POST {path} -> {resp.status_code}: {resp.text[:300]}", file=sys.stderr)
        resp.raise_for_status()
    return resp.json()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8123")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    suffix = uuid.uuid4().hex[:6]

    print(f"Seeding against {base} (run id {suffix})\n")

    print("Creating users + profiles...")
    user_ids: list[str] = []
    for u in USERS:
        body = {**u, "email": u["email"].replace("@", f"+{suffix}@")}
        session = post(base, "/users", body)
        uid = session["user"]["user_id"]
        user_ids.append(uid)
        print(f"  user {body['user_name']} -> {uid}")

    print("\nCreating webpages...")
    webpage_ids: list[str] = []
    for w in WEBPAGES:
        body = {**w, "webpage_url": w["webpage_url"].replace("://", f"://{suffix}.")}
        row = post(base, "/webpages", body)
        webpage_ids.append(row["webpage_id"])
        print(f"  {body['webpage_site_name']} -> {row['webpage_id']}")

    print("\nCasting votes...")
    vote_ids: list[str] = []
    for wi, ui, vtype in VOTES:
        row = post(base, "/votes", {
            "webpage_id": webpage_ids[wi],
            "user_id": user_ids[ui],
            "vote_type": vtype,
        })
        vote_ids.append(row["vote_id"])
        print(f"  {USERS[ui]['user_name']} {vtype} -> webpage[{wi}] ({row['vote_id']})")

    print("\nSubmitting claims...")
    claim_ids: list[str] = []
    for wi, ui, text, status in CLAIMS:
        row = post(base, "/claims", {
            "webpage_id": webpage_ids[wi],
            "user_id": user_ids[ui],
            "claim_text": text,
            "status": status,
        })
        claim_ids.append(row["claim_id"])
        print(f"  [{status}] \"{text[:60]}...\" -> {row['claim_id']}")

    print("\nLogging scams...")
    scam_ids: list[str] = []
    for wi, scam_type, desc, conf, ui in SCAMS:
        row = post(base, "/scams", {
            "webpage_id": webpage_ids[wi],
            "reported_by": user_ids[ui] if ui is not None else None,
            "scam_type": scam_type,
            "description": desc,
            "confidence_score": conf,
        })
        scam_ids.append(row["scam_id"])
        print(f"  {scam_type} (conf {conf}) -> {row['scam_id']}")

    print("\nFiling appeals...")
    appeal_ids: list[str] = []
    for wi, ui, reason, status in APPEALS:
        row = post(base, "/appeals", {
            "webpage_id": webpage_ids[wi],
            "user_id": user_ids[ui],
            "reason": reason,
            "status": status,
        })
        appeal_ids.append(row["appeal_id"])
        print(f"  [{status}] -> {row['appeal_id']}")

    print("\nAppending profile log entries (My Logs)...")
    for ui, uid in enumerate(user_ids):
        wi = ui % len(webpage_ids)
        entries = [
            {
                "type": "visit",
                "url": WEBPAGES[wi]["webpage_url"].replace("://", f"://{suffix}."),
                "flag": "scam",
            },
            {
                "type": "check",
                "url": WEBPAGES[wi]["webpage_url"].replace("://", f"://{suffix}."),
                "input_type": "url",
                "verdict": "scam",
                "reasons": ["Look-alike domain on a free TLD", "Urgency / account-suspension phrasing"],
                "summary": "High-risk phishing pattern detected",
            },
            {
                "type": "vote",
                "target": WEBPAGES[wi]["webpage_site_name"],
                "vote": "up",
                "webpage_id": webpage_ids[wi],
            },
        ]
        post(base, f"/profiles/{uid}/log", {"entries": entries}, expect=201)
        print(f"  {USERS[ui]['user_name']}: +{len(entries)} log entries")

    print("\nDone. Summary:")
    print(f"  users:    {user_ids}")
    print(f"  webpages: {webpage_ids}")
    print(f"  votes:    {vote_ids}")
    print(f"  claims:   {claim_ids}")
    print(f"  scams:    {scam_ids}")
    print(f"  appeals:  {appeal_ids}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
