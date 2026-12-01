"""
Canonical Learn Hut content — the curated scam lessons.

⚠️ This MIRRORS the LEARN_TOPICS / LEARN_TIP defined in
   frontend/src/pages.jsx. The frontend still renders from its own copy; this
   module exists so the same lessons can be embedded into Pinecone (namespace
   "learn_articles") and retrieved by the Sage tutor. If you edit the lessons in
   one place, update the other. (A future cleanup could serve these via a
   /learn-content endpoint so there's a single source of truth.)
"""

from __future__ import annotations

from typing import Dict, List

LEARN_TIP: Dict[str, str] = {
    "title": "Tip of the day",
    "body": "Real banks NEVER ask for your full PIN or OTP over SMS, email, or "
            "phone. If anyone does — it's a scam. Hang up and call the bank's "
            "official number.",
}

LEARN_TOPICS: List[Dict[str, str]] = [
    {
        "id": "bank", "icon": "🏦", "title": "Bank phishing & fake logins",
        "level": "Beginner",
        "body": "Scammers send SMS or WhatsApp pretending to be your bank, then "
                "trick you into entering credentials on a look-alike site. Red "
                "flags: urgency ('account suspended'), misspelt domains "
                "(paypa1.com), free TLDs (.tk, .gq). Always type the bank URL "
                "yourself or use the app — never click the link.",
    },
    {
        "id": "parcel", "icon": "📦", "title": "Parcel-fee tricks",
        "level": "Beginner",
        "body": "You get an SMS from 'SingPost' or 'DHL' saying a small fee "
                "($1.20) is needed to release your parcel. The site collects your "
                "card details and OTP. Real couriers never ask for fees over SMS. "
                "If unsure, track via the courier's official app.",
    },
    {
        "id": "crypto", "icon": "💰", "title": "Crypto-airdrop drainers",
        "level": "Intermediate",
        "body": "A 'free token claim' page asks you to connect your wallet and "
                "sign a transaction — which actually approves the scammer to drain "
                "it. Never sign blind transactions. Check what permissions you're "
                "granting. Free money on the internet is almost always bait.",
    },
    {
        "id": "govt", "icon": "🏛", "title": "Govt & tax refund scams",
        "level": "Beginner",
        "body": "Fake IRAS, CPF, or MOM messages offering a refund or bonus. Real "
                "Singapore agencies use SMS Sender ID 'gov.sg' and never link to "
                ".com / .life / .top domains. When in doubt: call the agency "
                "directly or use Singpass.",
    },
    {
        "id": "draw", "icon": "🎁", "title": "Lucky draw & voucher bait",
        "level": "Beginner",
        "body": "Shopee / Lazada / NTUC 'birthday voucher' pages ask you to log in "
                "to claim. The login is a phishing form. Real promotions live "
                "inside the official app, not on a random domain. Always check the "
                "URL bar carefully.",
    },
    {
        "id": "family", "icon": "👨‍👩‍👧", "title": "Family / friend impersonation",
        "level": "Intermediate",
        "body": "A WhatsApp from a 'new number' claims to be your child / parent "
                "who's lost their phone, then asks for money. Always voice-call the "
                "original number to verify. Set a family password word.",
    },
]
