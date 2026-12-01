"""
KampongWatch API — wraps Veritas (and future Aegis/Phantom routes).

Run from backend/agents with the agents venv active:
  uvicorn server:app --reload --host 0.0.0.0 --port 8000

Swagger UI: http://localhost:8000/docs
ReDoc:      http://localhost:8000/redoc

Database (appeals, profiles & users): set SUPABASE_URL and DB_API_KEY in .env.
"""

from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated, Any, Dict, List, Literal, Optional, Union
from uuid import UUID, uuid4

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Path, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from enum import Enum

from aegis_agent import UPLOAD_DIR, scan_image, scan_text
from claim_extract import extract_claims
from page_fetch import fetch_page
from scan_policy import aegis_page_scan_context, is_challenge_or_thin_page
from claims_cache import is_showable_verdict, lookup_cached_claim
from veritas_agent import FactCheckResult, _get_supabase_client, run_factcheck
from optimus_agent import (
    ChatReply,
    DailyBriefing,
    TopicSet,
    QuizQuestion,
    chat_with_optimus,
    generate_quiz,
    generate_topics,
    run_daily_overview,
)

load_dotenv()
from hf_env import apply_hf_token

apply_hf_token()

log = logging.getLogger("kampongwatch.server")

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = (os.getenv("DB_API_KEY") or os.getenv("SUPABASE_SERVICE_KEY") or "").strip()
APPEALS_TABLE = "appeals"
PROFILES_TABLE = "profiles"
WEBPAGES_TABLE = "webpages"
VOTES_TABLE = "votes"
CLAIMS_TABLE = "claims"
SCAMS_TABLE = "scams"

OPENAPI_TAGS = [
    {
        "name": "health",
        "description": "Service liveness and dependency status.",
    },
    {
        "name": "veritas",
        "description": "Claim extraction and Singapore-focused fact-checking (Veritas agent).",
    },
    {
        "name": "aegis",
        "description": "Scam detection via Aegis — screenshot OCR or pasted URL/message text.",
    },
    {
        "name": "learn",
        "description": (
            "Learn Hut content powered by the Optimus agent — a daily scam "
            "overview, a grounded chat tutor, and one gentle 'spot the scam' question."
        ),
    },
    {
        "name": "aegis",
        "description": "Screenshot scam detection (Aegis agent): OCR → LLM → Pinecone.",
    },
    {
        "name": "appeals",
        "description": "CRUD for webpage flag appeals stored in Supabase (`public.appeals`).",
    },
    {
        "name": "profiles",
        "description": (
            "User profiles in Supabase (`public.profiles`). "
            "The `log` JSON column stores visits, scam checks, and board votes for My Logs."
        ),
    },
    {
        "name": "auth",
        "description": "Supabase Auth sign-up and sign-in (`auth.users` + auto profile).",
    },
]

SWAGGER_UI_PARAMETERS = {
    "docExpansion": "list",
    "defaultModelsExpandDepth": 2,
    "defaultModelExpandDepth": 2,
    "tryItOutEnabled": True,
    "filter": True,
    "displayRequestDuration": True,
}

COMMON_ERROR_RESPONSES: Dict[Union[int, str], Dict[str, Any]] = {
    400: {"description": "Bad request — invalid input, missing fields, or invalid foreign key."},
    404: {"description": "Resource not found."},
    409: {"description": "Conflict — duplicate record."},
    502: {"description": "Upstream agent returned no result."},
    503: {"description": "Database not configured or unavailable."},
}

DB_ERROR_RESPONSES: Dict[Union[int, str], Dict[str, Any]] = {
    **COMMON_ERROR_RESPONSES,
}


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    def _prewarm_runtime() -> None:
        from agent_runtime import prewarm_runtime

        prewarm_runtime()

    threading.Thread(target=_prewarm_runtime, daemon=True).start()
    yield


app = FastAPI(
    title="KampongWatch API",
    version="0.1.0",
    description=(
        "Backend for KampongWatch — scam detection, fact-checking, and community data.\n\n"
        "**Interactive docs:** [Swagger UI](/docs) · [ReDoc](/redoc) · [OpenAPI JSON](/openapi.json)\n\n"
        "| Tag | Purpose |\n"
        "|-----|--------|\n"
        "| `health` | Liveness and dependency checks |\n"
        "| `veritas` | Claim extraction and fact-checking |\n"
        "| `appeals` | Webpage flag appeals (Supabase) |\n"
        "| `profiles` | User profiles (auto-created on registration) |\n"
        "| `auth` | Supabase Auth user registration |\n\n"
        "Supabase routes require `SUPABASE_URL` and `DB_API_KEY` (service role) in `.env`."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    openapi_tags=OPENAPI_TAGS,
    swagger_ui_parameters=SWAGGER_UI_PARAMETERS,
    lifespan=_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class FactCheckRequest(BaseModel):
    claim: str = Field(default="", description="Explicit claim to verify. If empty, extracted from text/title.")
    text: str = Field(default="", description="Page or message body used for claim extraction.")
    title: str = Field(default="", description="Optional page title for claim extraction.")
    url: str = Field(default="", description="Source URL echoed back in the response.")
    page_flagged: bool = Field(
        default=False,
        description="True when the source page is flagged suspicious/scam (stored on claims rows).",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "claim": "CPF is giving $5000 to all Singaporeans this month",
                "text": "",
                "title": "",
                "url": "https://example.com/fake-cpf",
            }
        }
    )


_MAX_CLAIMS = 5


class FactCheckPageRequest(BaseModel):
    text: str = Field(default="", description="Full page text to summarise into claims.")
    title: str = Field(default="", description="Optional page title.")
    url: str = Field(default="", description="Source URL echoed back in the response.")
    max_extract: int = Field(default=_MAX_CLAIMS, ge=1, le=_MAX_CLAIMS, description="Max claims to extract (1–5).")
    max_check: int = Field(default=_MAX_CLAIMS, ge=1, le=_MAX_CLAIMS, description="Max claims to run through Veritas (1–5).")
    page_flagged: bool = Field(
        default=False,
        description="True when the source page is flagged suspicious/scam (stored on claims rows).",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "text": "Breaking: MRT Circle Line closed permanently. CPF bonus for all citizens.",
                "title": "Singapore news roundup",
                "url": "https://example.com/article",
                "max_extract": 5,
                "max_check": 5,
            }
        }
    )

    @field_validator("max_extract", "max_check", mode="before")
    @classmethod
    def _clamp_claim_limits(cls, v: Any) -> int:
        try:
            n = int(v)
        except (TypeError, ValueError):
            return _MAX_CLAIMS
        return max(1, min(n, _MAX_CLAIMS))


class ExtractClaimsRequest(FactCheckPageRequest):
    """Summarise page text into claims without running Veritas."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "text": "Breaking: MRT Circle Line closed permanently. CPF bonus for all citizens.",
                "title": "Singapore news roundup",
                "url": "https://example.com/article",
                "max_extract": 5,
                "max_check": 3,
            }
        }
    )


VerdictStatus = Literal["SUPPORTED", "CONTRADICTED", "PARTIALLY TRUE", "UNVERIFIABLE"]
ExtractStatus = Literal["OK", "NO_CLAIMS"]
FactCheckPageItemStatus = Literal["OK", "ERROR"]


class ExtractClaimsResponse(BaseModel):
    status: ExtractStatus = Field(description="`OK` when claims were found, `NO_CLAIMS` otherwise.")
    page_url: str = Field(default="", description="Source URL from the request.")
    claims_found: int = Field(description="Total claims extracted from the page text.")
    claims_extracted: List[str] = Field(description="All extracted claim strings.")
    to_check: List[str] = Field(default_factory=list, description="Subset that would be fact-checked.")
    extraction_method: Optional[str] = Field(default=None, description="How claims were extracted.")
    message: Optional[str] = Field(default=None, description="Present when no claims could be extracted.")

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "status": "OK",
                    "page_url": "https://example.com/article",
                    "claims_found": 2,
                    "claims_extracted": [
                        "The MRT Circle Line is closed permanently.",
                        "CPF is paying a bonus to all citizens.",
                    ],
                    "to_check": [
                        "The MRT Circle Line is closed permanently.",
                        "CPF is paying a bonus to all citizens.",
                    ],
                    "extraction_method": "llm",
                },
                {
                    "status": "NO_CLAIMS",
                    "page_url": "https://example.com/empty",
                    "claims_found": 0,
                    "claims_extracted": [],
                    "to_check": [],
                    "message": "Not enough readable text to extract fact-checkable claims.",
                },
            ]
        }
    )


class FactCheckResponse(FactCheckResult):
    page_url: str = Field(default="", description="Source URL from the request.")


class ClaimsCacheLookupRequest(BaseModel):
    claim: str = Field(description="Claim text to search in public.claims vector cache.")


class ClaimsCacheLookupResponse(FactCheckResponse):
    similarity: float = Field(default=1.0, description="Cosine similarity to the matched row.")
    claim_id: Optional[str] = Field(default=None, description="UUID of the matched claims row.")


class FactCheckPageItem(BaseModel):
    claim: str = Field(description="Claim that was checked.")
    index: int = Field(description="1-based position in the check batch.")
    verdict: Union[VerdictStatus, str] = Field(description="Veritas verdict for this claim.")
    truth_score: int = Field(ge=0, le=100, description="Truth score from 0–100.")
    confidence_index: float = Field(ge=0.0, le=1.0, description="Model confidence from 0.0–1.0.")
    reasoning: str = Field(description="Explanation of the verdict.")
    relevant_sources: List[str] = Field(default_factory=list, description="Supporting source URLs.")
    recommendation: str = Field(description="Plain-language guidance for the reader.")
    status: FactCheckPageItemStatus = Field(default="OK", description="`ERROR` when Veritas failed for this claim.")
    from_cache: bool = Field(default=False, description="True when served from the Supabase claims vector cache.")


class FactCheckPageResponse(BaseModel):
    status: ExtractStatus = Field(description="`OK` when claims were checked, `NO_CLAIMS` otherwise.")
    page_url: str = Field(default="", description="Source URL from the request.")
    claims_found: int = Field(description="Total claims extracted from the page text.")
    claims_extracted: List[str] = Field(description="All extracted claim strings.")
    claims_checked: int = Field(default=0, description="Number of claims sent to Veritas.")
    extraction_method: Optional[str] = Field(default=None, description="How claims were extracted.")
    results: List[FactCheckPageItem] = Field(default_factory=list, description="Per-claim Veritas results.")
    message: Optional[str] = Field(default=None, description="Present when no claims could be extracted.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "OK",
                "page_url": "https://example.com/article",
                "claims_found": 1,
                "claims_extracted": ["CPF is paying a bonus to all citizens."],
                "claims_checked": 1,
                "extraction_method": "llm",
                "results": [
                    {
                        "claim": "CPF is paying a bonus to all citizens.",
                        "index": 1,
                        "verdict": "CONTRADICTED",
                        "truth_score": 5,
                        "confidence_index": 0.92,
                        "reasoning": "No official CPF announcement supports this claim.",
                        "relevant_sources": ["https://www.gov.sg/"],
                        "recommendation": "Do not share or act on this claim.",
                        "status": "OK",
                    }
                ],
            }
        }
    )


AppealStatus = Literal["pending", "reviewing", "resolved"]
LogEntryType = Literal["visit", "check", "vote", "trivia"]
LogVerdict = Literal["scam", "warn", "safe"]
LogVote = Literal["up", "down"]
CheckInputType = Literal["url", "screenshot", "sms"]


class Appeal(BaseModel):
    appeal_id: UUID
    webpage_id: UUID
    user_id: UUID
    reason: Optional[str] = None
    status: AppealStatus
    created_at: Optional[datetime] = None

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "appeal_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
                "webpage_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
                "user_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
                "reason": "This site is our official company landing page.",
                "status": "pending",
                "created_at": "2026-06-07T10:30:00Z",
            }
        }
    )


class AppealCreate(BaseModel):
    webpage_id: UUID = Field(description="Flagged webpage to appeal.")
    user_id: UUID = Field(description="User submitting the appeal (`profiles.user_id`).")
    reason: Optional[str] = Field(default=None, description="Why the flag should be reviewed.")
    status: AppealStatus = Field(default="pending", description="Initial workflow status.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "webpage_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
                "user_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
                "reason": "False positive — legitimate business site.",
                "status": "pending",
            }
        }
    )


class AppealUpdate(BaseModel):
    reason: Optional[str] = Field(default=None, description="Updated appeal reason.")
    status: Optional[AppealStatus] = Field(default=None, description="Moderation workflow status.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "reviewing",
            }
        }
    )


class ProfileLogEntry(BaseModel):
    id: UUID = Field(description="Unique id for this log row.")
    type: LogEntryType = Field(description="`visit`, `check`, or `vote`.")
    at: datetime = Field(description="When the event happened (UTC).")
    url: Optional[str] = Field(default=None, description="Page URL (visit/check).")
    flag: Optional[LogVerdict] = Field(
        default=None,
        description="Community flag on a visited site (`visit` entries).",
    )
    input_type: Optional[CheckInputType] = Field(
        default=None,
        description="Watchtower input channel (`check` entries).",
    )
    verdict: Optional[LogVerdict] = Field(
        default=None,
        description="Scam-check result (`check` entries).",
    )
    reasons: List[str] = Field(
        default_factory=list,
        description="Matched scam patterns or notes (`check` entries).",
    )
    summary: Optional[str] = Field(
        default=None,
        description="Short human-readable check summary (`check` entries).",
    )
    target: Optional[str] = Field(
        default=None,
        description="Site name or URL voted on (`vote` entries).",
    )
    vote: Optional[LogVote] = Field(
        default=None,
        description="`up` confirms scam, `down` disputes it (`vote` entries).",
    )
    webpage_id: Optional[UUID] = Field(
        default=None,
        description="Optional link to `public.webpages` (`vote` entries).",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
                    "type": "visit",
                    "at": "2026-06-07T10:30:00Z",
                    "url": "https://verify-account-dbs.tk/login",
                    "flag": "scam",
                },
                {
                    "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
                    "type": "check",
                    "at": "2026-06-07T10:31:00Z",
                    "url": "https://verify-account-dbs.tk/login",
                    "input_type": "url",
                    "verdict": "scam",
                    "reasons": ["Impersonates a Singapore bank login portal"],
                    "summary": "High-risk phishing URL",
                },
                {
                    "id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
                    "type": "vote",
                    "at": "2026-06-07T10:32:00Z",
                    "target": "verify-account-dbs-secure.tk",
                    "vote": "up",
                },
            ]
        }
    )


class ProfileLogEntryCreate(BaseModel):
    type: LogEntryType
    at: Optional[datetime] = Field(
        default=None,
        description="Event time; defaults to server UTC now if omitted.",
    )
    url: Optional[str] = None
    flag: Optional[LogVerdict] = None
    input_type: Optional[CheckInputType] = None
    verdict: Optional[LogVerdict] = None
    reasons: List[str] = Field(default_factory=list)
    summary: Optional[str] = None
    target: Optional[str] = None
    vote: Optional[LogVote] = None
    webpage_id: Optional[UUID] = None

    @model_validator(mode="after")
    def _validate_entry(self) -> "ProfileLogEntryCreate":
        if self.type == "visit":
            if not (self.url or "").strip():
                raise ValueError("visit entries require url")
        elif self.type == "check":
            if not (self.url or "").strip():
                raise ValueError("check entries require url")
            if self.verdict is None:
                raise ValueError("check entries require verdict")
        elif self.type == "vote":
            if not (self.target or "").strip():
                raise ValueError("vote entries require target")
            if self.vote is None:
                raise ValueError("vote entries require vote")
        return self


class ProfileLogAppendRequest(BaseModel):
    entries: List[ProfileLogEntryCreate] = Field(
        min_length=1,
        description="One or more log events to append (newest stored last).",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "entries": [
                    {
                        "type": "check",
                        "url": "https://verify-account-dbs.tk/login",
                        "input_type": "url",
                        "verdict": "scam",
                        "reasons": ["Impersonates a Singapore bank login portal"],
                    }
                ]
            }
        }
    )


class ProfileLogResponse(BaseModel):
    user_id: UUID
    entries: List[ProfileLogEntry]
    total: int = Field(description="Total entries in the log.")


class Profile(BaseModel):
    user_id: UUID
    user_name: str
    credibility: int = 0
    log: List[ProfileLogEntry] = Field(
        default_factory=list,
        description="Chronological activity log for My Logs (visits, checks, votes).",
    )
    created_at: Optional[datetime] = None

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "user_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
                "user_name": "kampong_watcher",
                "credibility": 42,
                "log": [],
                "created_at": "2026-06-07T10:30:00Z",
            }
        }
    )


class ProfileUpdate(BaseModel):
    user_name: Optional[str] = Field(default=None, min_length=1, description="Updated display name.")
    credibility: Optional[int] = Field(default=None, description="Updated credibility score.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "user_name": "kampong_mod",
                "credibility": 100,
            }
        }
    )


class AuthUserCreate(BaseModel):
    email: str = Field(description="Login email for the new Supabase Auth user.")
    password: str = Field(min_length=6, description="Login password (min 6 characters).")
    user_name: Optional[str] = Field(
        default=None,
        min_length=1,
        description="Display name for `public.profiles`. Defaults to the email local-part.",
    )
    credibility: int = Field(default=0, description="Initial profile credibility score.")
    email_confirm: bool = Field(
        default=True,
        description="Mark the email as confirmed (skips confirmation email).",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "email": "watcher@example.com",
                "password": "securepass123",
                "user_name": "kampong_watcher",
                "credibility": 0,
                "email_confirm": True,
            }
        }
    )


class AuthUser(BaseModel):
    user_id: UUID = Field(description="Supabase Auth user id (`auth.users.id`).")
    email: Optional[str] = Field(default=None, description="Registered email address.")
    created_at: Optional[datetime] = Field(default=None, description="When the auth user was created.")
    email_confirmed_at: Optional[datetime] = Field(
        default=None,
        description="When the email was confirmed, if applicable.",
    )


class AuthSignInRequest(BaseModel):
    email: str = Field(description="Registered email address.")
    password: str = Field(min_length=6, description="Account password.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "email": "watcher@example.com",
                "password": "securepass123",
            }
        }
    )


class AuthSessionResponse(BaseModel):
    user: AuthUser = Field(description="Authenticated Supabase Auth user.")
    profile: Profile = Field(description="Matching row in `public.profiles`.")
    access_token: str = Field(description="JWT access token for Supabase Auth.")
    refresh_token: str = Field(description="Refresh token for renewing the session.")
    token_type: str = Field(default="bearer", description="Token type (always `bearer`).")
    expires_in: int = Field(description="Access token lifetime in seconds.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "user": {
                    "user_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
                    "email": "watcher@example.com",
                    "created_at": "2026-06-07T10:30:00Z",
                },
                "profile": {
                    "user_id": "6ba7b810-9dad-11d1-80b4-00c04fd430c8",
                    "user_name": "kampong_watcher",
                    "credibility": 0,
                    "created_at": "2026-06-07T10:30:00Z",
                },
                "access_token": "eyJhbGciOiJIUzI1NiIs...",
                "refresh_token": "abc123",
                "token_type": "bearer",
                "expires_in": 3600,
            }
        }
    )


class HealthResponse(BaseModel):
    status: str = Field(description="Overall API status.", examples=["ok"])
    veritas: str = Field(description="Veritas agent readiness.", examples=["ready"])
    aegis: str = Field(description="Aegis agent readiness.", examples=["ready"])
    database: str = Field(
        description="Supabase connectivity (`ready` or `not_configured`).",
        examples=["ready"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "ok",
                "veritas": "ready",
                "aegis": "ready",
                "database": "ready",
            }
        }
    )


WatchtowerTier = Literal["safe", "warn", "scam"]


class ScanImageResponse(BaseModel):
    tier: WatchtowerTier = Field(description="Watchtower verdict colour band.")
    title: str = Field(description="Human-readable verdict headline.")
    confidence: float = Field(ge=0.0, le=1.0, description="Model confidence from 0.0–1.0.")
    subject: str = Field(description="What was scanned (filename or 'Screenshot').")
    reasons: List[str] = Field(default_factory=list, description="Red-flag bullets for the UI.")
    scamType: Optional[str] = Field(default=None, description="Aegis scam classification when flagged.")
    scan_id: Optional[str] = Field(default=None, description="Aegis pipeline run id.")
    message_count: int = Field(default=0, description="Messages extracted from the screenshot.")
    errors: List[str] = Field(default_factory=list, description="Non-fatal pipeline warnings.")


ScanTextInputType = Literal["url", "message"]


class ScanTextRequest(BaseModel):
    text: str = Field(description="URL or message body to analyse.")
    input_type: ScanTextInputType = Field(
        default="message",
        description="`url` for pasted links, `message` for SMS/chat text.",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "text": "URGENT: Your DBS account is suspended. Verify at https://dbs-secure.tk/login",
                "input_type": "message",
            }
        }
    )


class CheckUrlRequest(BaseModel):
    url: str = Field(description="Public http(s) URL to fetch and fact-check.")
    max_check: int = Field(
        default=3,
        ge=1,
        le=_MAX_CLAIMS,
        description="Max claims to extract and run through Veritas (1–5).",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "url": "https://example.com/fake-cpf-bonus",
                "max_check": 3,
            }
        }
    )


class CheckUrlResponse(BaseModel):
    page_url: str = Field(description="Final URL after redirects.")
    page_title: str = Field(default="", description="HTML document title.")
    site_name: str = Field(default="", description="Hostname of the fetched page.")
    text_length: int = Field(default=0, description="Characters of visible text extracted.")
    fetch_error: Optional[str] = Field(default=None, description="Set when the page could not be fetched.")
    fact_check: FactCheckPageResponse = Field(description="Veritas claim extraction and per-claim results.")
    tier: WatchtowerTier = Field(description="Watchtower colour band derived from Veritas verdicts.")
    title: str = Field(description="Human-readable headline for the Watchtower UI.")
    confidence: float = Field(ge=0.0, le=1.0, description="Aggregate confidence for the summary verdict.")
    reasons: List[str] = Field(default_factory=list, description="Bullets for the Watchtower verdict card.")


class PageImage(BaseModel):
    src: str = ""
    alt: str = ""
    width: int = Field(default=0, description="Natural width in px (from DOM).")
    height: int = Field(default=0, description="Natural height in px (from DOM).")


class PageExtract(BaseModel):
    url: str = Field(description="Final page URL.")
    title: str = Field(default="", description="Document title.")
    text: str = Field(default="", description="Cleaned visible text.")
    html: str = Field(default="", description="Raw HTML excerpt for structural signals.")
    images: List[PageImage] = Field(default_factory=list, description="Image tags found on the page.")
    fetch_error: Optional[str] = Field(default=None, description="Non-fatal fetch warning.")


class ScanPageRequest(BaseModel):
    url: str = Field(description="Page URL to scan.")
    text: str = Field(default="", description="Pre-extracted visible text (extension path).")
    html: str = Field(default="", description="Pre-extracted HTML (extension path).")
    images: List[PageImage] = Field(default_factory=list, description="Pre-collected images.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "url": "https://verify-account-dbs.tk/login",
                "text": "",
                "html": "",
                "images": [],
            }
        }
    )


class ScanPageResponse(ScanImageResponse):
    page: PageExtract = Field(description="Fetched or supplied page extract for Veritas.")


class PhantomImageResult(BaseModel):
    src: str = Field(description="Image URL that was checked.")
    alt: str = Field(default="", description="Img alt text from the page.")
    status: str = Field(description="`success`, `skipped`, or `error`.")
    has_face: bool = Field(default=False, description="Whether a face was detected.")
    face_count: int = Field(default=0, description="Number of faces detected.")
    skip_reason: Optional[str] = Field(default=None, description="Why Phantom was skipped.")
    is_deepfake: Optional[bool] = Field(default=None, description="Deepfake detector verdict.")
    is_ai_generated: Optional[bool] = Field(default=None, description="AI-art detector verdict.")
    is_suspicious: Optional[bool] = Field(default=None, description="Combined suspicious flag.")
    confidence_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    risk_level: Optional[str] = Field(default=None, description="LOW | MEDIUM | HIGH")
    detection_signals: List[str] = Field(default_factory=list)
    model_reasoning: Optional[str] = Field(default=None)
    error: Optional[str] = Field(default=None)


class PhantomPageScanRequest(BaseModel):
    images: List[PageImage] = Field(default_factory=list, description="Page images from the extension scrape.")
    max_images: int = Field(default=6, ge=1, le=12, description="Max photos to check per page.")


class PhantomPageScanResponse(BaseModel):
    status: Literal["OK", "NO_IMAGES"] = Field(description="Whether any images were submitted.")
    images_found: int = Field(description="Images received from the client.")
    faces_checked: int = Field(description="Images that passed face detection and ran Phantom.")
    results: List[PhantomImageResult] = Field(default_factory=list)


class FetchPageRequest(BaseModel):
    url: str = Field(description="Public http(s) URL to fetch.")

    model_config = ConfigDict(
        json_schema_extra={"example": {"url": "https://www.gov.sg/"}}
    )


class FetchPageResponse(BaseModel):
    url: str = Field(description="Final URL after redirects.")
    title: str = Field(default="", description="HTML document title.")
    text: str = Field(default="", description="Cleaned visible text.")
    site_name: str = Field(default="", description="Hostname.")
    fetch_error: Optional[str] = Field(default=None, description="Set when fetch failed.")


class ScanUrlRequest(BaseModel):
    url: str = Field(description="Suspicious link to classify with Aegis.")

    model_config = ConfigDict(
        json_schema_extra={"example": {"url": "https://verify-account-dbs.tk/login"}}
    )


def _db_configured() -> bool:
    return bool(SUPABASE_URL and SUPABASE_KEY)


def _require_db() -> None:
    if not _db_configured():
        raise HTTPException(
            status_code=503,
            detail="Database not configured. Set SUPABASE_URL and DB_API_KEY in .env.",
        )


def _db_headers(*, prefer: str = "return=representation") -> Dict[str, str]:
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": prefer,
    }


def _table_url(table: str) -> str:
    return f"{SUPABASE_URL}/rest/v1/{table}"


def _auth_token_url() -> str:
    return f"{SUPABASE_URL}/auth/v1/token?grant_type=password"


def _auth_admin_url(path: str = "") -> str:
    base = f"{SUPABASE_URL}/auth/v1/admin"
    return f"{base}/{path.lstrip('/')}" if path else base


def _auth_headers() -> Dict[str, str]:
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }


def _postgres_error_detail(detail: Any) -> Optional[str]:
    if not isinstance(detail, dict):
        return None
    return detail.get("code")


def _handle_db_response(
    resp: requests.Response,
    *,
    conflict_detail: Optional[str] = None,
) -> Any:
    if resp.status_code >= 400:
        detail: Any = resp.text
        try:
            detail = resp.json()
        except ValueError:
            pass

        pg_code = _postgres_error_detail(detail)
        if pg_code == "23503":
            raise HTTPException(
                status_code=400,
                detail=detail if isinstance(detail, dict) else "Foreign key constraint failed.",
            )
        if resp.status_code == 409 and pg_code == "23505":
            raise HTTPException(
                status_code=409,
                detail=conflict_detail or "Resource already exists.",
            )
        if resp.status_code == 409:
            raise HTTPException(status_code=409, detail=detail)

        raise HTTPException(status_code=resp.status_code, detail=detail)

    if resp.status_code == 204 or not resp.content:
        return None
    return resp.json()


def _handle_auth_response(resp: requests.Response) -> Dict[str, Any]:
    if resp.status_code >= 400:
        detail: Any = resp.text
        try:
            detail = resp.json()
        except ValueError:
            pass
        status = resp.status_code
        if isinstance(detail, dict) and detail.get("error_code") == "email_exists":
            status = 409
        raise HTTPException(status_code=status, detail=detail)
    data = resp.json()
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail="Supabase Auth returned an unexpected response.")
    return data


def _default_user_name(email: str) -> str:
    local = email.split("@", 1)[0].strip()
    return local or "user"


def _parse_auth_user(data: Dict[str, Any]) -> AuthUser:
    return AuthUser(
        user_id=UUID(str(data["id"])),
        email=data.get("email"),
        created_at=data.get("created_at"),
        email_confirmed_at=data.get("email_confirmed_at") or data.get("confirmed_at"),
    )


def _fetch_profile_row(user_id: UUID) -> Profile:
    resp = requests.get(
        _table_url(PROFILES_TABLE),
        headers=_db_headers(prefer=""),
        params={"user_id": f"eq.{user_id}", "select": "*"},
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp),
        not_found_detail="Profile not found for this user.",
    )
    return Profile.model_validate(row)


def _sign_in_with_password(email: str, password: str) -> AuthSessionResponse:
    resp = requests.post(
        _auth_token_url(),
        headers=_auth_headers(),
        json={"email": email.strip(), "password": password},
        timeout=30,
    )
    data = _handle_auth_response(resp)
    user = _parse_auth_user(data["user"])
    profile = _fetch_profile_row(user.user_id)
    return AuthSessionResponse(
        user=user,
        profile=profile,
        access_token=data["access_token"],
        refresh_token=data.get("refresh_token", ""),
        token_type=data.get("token_type", "bearer"),
        expires_in=int(data.get("expires_in", 3600)),
    )


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_log(raw: Any) -> List[Dict[str, Any]]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return raw
    return []


def _entry_from_create(body: ProfileLogEntryCreate) -> Dict[str, Any]:
    at = body.at or _utc_now()
    payload = body.model_dump(mode="json", exclude={"at"})
    payload["id"] = str(uuid4())
    payload["at"] = at.isoformat().replace("+00:00", "Z")
    return payload


def _patch_profile_fields(user_id: UUID, fields: Dict[str, Any]) -> Profile:
    resp = requests.patch(
        _table_url(PROFILES_TABLE),
        headers=_db_headers(),
        params={"user_id": f"eq.{user_id}"},
        json=fields,
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp),
        not_found_detail="Profile not found.",
    )
    return Profile.model_validate(row)


# Karma awarded per logged activity. Scam-catching activity (a `check` that comes
# back `scam`/`warn`, or an `up`/`escalate` vote confirming a flag) is weighted
# higher than passive browsing, since that's the behaviour the kampong wants more of.
KARMA_VISIT = 1
KARMA_CHECK_BASE = 5
KARMA_CHECK_SCAM_BONUS = 10
KARMA_CHECK_WARN_BONUS = 5
KARMA_VOTE = {"up": 3, "down": 3, "escalate": 5}
KARMA_TRIVIA = 1   # one point per correct Learn-Hut trivia answer


def _karma_for_entry(entry: ProfileLogEntryCreate) -> int:
    if entry.type == "visit":
        return KARMA_VISIT
    if entry.type == "check":
        points = KARMA_CHECK_BASE
        if entry.verdict == "scam":
            points += KARMA_CHECK_SCAM_BONUS
        elif entry.verdict == "warn":
            points += KARMA_CHECK_WARN_BONUS
        return points
    if entry.type == "vote":
        return KARMA_VOTE.get(entry.vote, 0)
    if entry.type == "trivia":
        return KARMA_TRIVIA
    return 0


# Karma swing when a submitted claim is later verified. This is the "trust" half
# of the score: getting a misinformation flag confirmed proves good judgement and
# is rewarded; flagging something that turns out to be true is a false alarm and
# costs karma, so the score reflects how reliable a user's posts actually are —
# not just how active they are. Net credibility is clamped at 0.
KARMA_CLAIM_CONFIRMED_FALSE = 20   # claim verified as misinformation — the user called it correctly
KARMA_CLAIM_REJECTED_TRUE = -15    # claim turned out to be true — false alarm, costs trust


def _adjust_credibility(user_id: UUID, delta: int) -> None:
    if delta == 0:
        return
    resp = requests.get(
        _table_url(PROFILES_TABLE),
        headers=_db_headers(prefer=""),
        params={"user_id": f"eq.{user_id}", "select": "credibility"},
        timeout=30,
    )
    data = _handle_db_response(resp)
    if not isinstance(data, list) or not data:
        return
    current = int(data[0].get("credibility") or 0)
    _patch_profile_fields(user_id, {"credibility": max(0, current + delta)})


def _karma_delta_for_claim_status(old_status: Optional[str], new_status: Optional[str]) -> int:
    if new_status == old_status:
        return 0
    delta = 0
    if new_status == "verified_false":
        delta += KARMA_CLAIM_CONFIRMED_FALSE
    elif old_status == "verified_false":
        delta -= KARMA_CLAIM_CONFIRMED_FALSE
    if new_status == "verified_true":
        delta += KARMA_CLAIM_REJECTED_TRUE
    elif old_status == "verified_true":
        delta -= KARMA_CLAIM_REJECTED_TRUE
    return delta


def _append_profile_log(user_id: UUID, new_entries: List[ProfileLogEntryCreate]) -> Profile:
    resp = requests.get(
        _table_url(PROFILES_TABLE),
        headers=_db_headers(prefer=""),
        params={"user_id": f"eq.{user_id}", "select": "log,credibility"},
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp),
        not_found_detail="Profile not found.",
    )
    log = _normalize_log(row.get("log"))
    earned = 0
    for entry in new_entries:
        log.append(_entry_from_create(entry))
        earned += _karma_for_entry(entry)
    new_credibility = int(row.get("credibility") or 0) + earned
    return _patch_profile_fields(user_id, {"log": log, "credibility": new_credibility})


def _insert_profile_row(user_id: UUID, user_name: str, credibility: int) -> Profile:
    resp = requests.post(
        _table_url(PROFILES_TABLE),
        headers=_db_headers(),
        json={
            "user_id": str(user_id),
            "user_name": user_name,
            "credibility": credibility,
            "log": [],
        },
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(
            resp,
            conflict_detail="A profile already exists for this user.",
        ),
        not_found_detail="Profile was not created.",
    )
    return Profile.model_validate(row)


def _delete_auth_user(user_id: UUID) -> None:
    requests.delete(
        _auth_admin_url(f"users/{user_id}"),
        headers=_auth_headers(),
        timeout=30,
    )


def _single_row(data: Any, *, not_found_detail: str) -> Dict[str, Any]:
    if not isinstance(data, list) or not data:
        raise HTTPException(status_code=404, detail=not_found_detail)
    return data[0]


@app.post(
    "/extract-claims",
    tags=["veritas"],
    summary="Extract checkable claims from page text",
    response_model=ExtractClaimsResponse,
    response_description="Extracted claims and which subset would be checked.",
    operation_id="extractClaims",
)
def extract_claims_route(body: ExtractClaimsRequest) -> ExtractClaimsResponse:
    """Summarise page text into at most five claims without running Veritas."""
    bundle = extract_claims(
        body.text,
        body.title,
        max_extract=body.max_extract,
        max_check=body.max_check,
    )
    claims: List[str] = bundle["claims"]
    to_check: List[str] = bundle["to_check"]

    if not claims:
        return ExtractClaimsResponse(
            status="NO_CLAIMS",
            page_url=body.url,
            claims_found=0,
            claims_extracted=[],
            to_check=[],
            message="Not enough readable text to extract fact-checkable claims.",
        )

    return ExtractClaimsResponse(
        status="OK",
        page_url=body.url,
        claims_found=len(claims),
        claims_extracted=claims,
        to_check=to_check,
        extraction_method=bundle.get("method", "unknown"),
    )

@app.get(
    "/health",
    tags=["health"],
    summary="Health check",
    response_model=HealthResponse,
    response_description="API and dependency readiness.",
    operation_id="healthCheck",
)
def health() -> HealthResponse:
    """Return API liveness plus Veritas and Supabase configuration status."""
    aegis_ready = "ready" if os.getenv("GROQ_API_KEY") else "not_configured"
    return HealthResponse(
        status="ok",
        veritas="ready",
        aegis=aegis_ready,
        database="ready" if _db_configured() else "not_configured",
    )


def _ocr_failure_reason(errors: Optional[List[str]] = None) -> str:
    """Honest user-facing message when Aegis could not read a screenshot."""
    for err in errors or []:
        low = err.lower()
        if "hf_hub_offline" in low or "outgoing traffic has been disabled" in low:
            return (
                "OCR models are not cached yet and the server is in offline mode. "
                "Restart the API after running: python prefetch_models.py"
            )
        if "docling_ocr" in low or "ocr" in low:
            return (
                "The watchman could not read text from this screenshot. "
                "Try a PNG/JPG crop of the message area, or run: python prefetch_models.py"
            )
    return "Could not analyse the screenshot — the watchman could not extract any text."


def _aegis_analysis_to_verdict(
    analysis: Optional[Dict[str, Any]],
    *,
    subject: str,
    errors: Optional[List[str]] = None,
) -> ScanImageResponse:
    """Map Aegis ScamAnalysis JSON to the shared Watchtower verdict contract."""
    if not analysis:
        return ScanImageResponse(
            tier="warn",
            title="INCONCLUSIVE",
            confidence=0.5,
            subject=subject,
            reasons=[_ocr_failure_reason(errors)],
            errors=list(errors or []),
        )

    is_scam = bool(analysis.get("is_scam"))
    confidence = float(analysis.get("confidence") or 0.5)
    scam_type = analysis.get("scam_type") or "UNKNOWN"

    if is_scam:
        if confidence >= 0.65:
            tier: WatchtowerTier = "scam"
            title = "LIKELY SCAM"
        else:
            tier = "warn"
            title = "SUSPICIOUS"
    elif confidence >= 0.55:
        tier = "safe"
        title = "LOOKS SAFE"
    else:
        tier = "warn"
        title = "INCONCLUSIVE"

    reasons: List[str] = list(analysis.get("red_flags") or [])
    summary = (analysis.get("summary_reasoning") or "").strip()
    if summary and summary not in reasons:
        reasons.insert(0, summary)
    if analysis.get("urgency_tactics") and not any("urgency" in r.lower() for r in reasons):
        reasons.append("Uses urgency pressure tactics")
    if analysis.get("impersonation") and not any("impersonat" in r.lower() for r in reasons):
        reasons.append("Impersonates a known entity or brand")

    indicators = analysis.get("indicators") or {}
    for label, items in (
        ("Suspicious URL", indicators.get("urls") or []),
        ("Phone number", indicators.get("phone_numbers") or []),
        ("Bank account", indicators.get("bank_accounts") or []),
    ):
        for item in items[:2]:
            reasons.append(f"{label}: {item}")

    if not reasons:
        reasons = (
            ["No major scam indicators detected"]
            if tier == "safe"
            else ["Aegis flagged this content as suspicious"]
        )

    return ScanImageResponse(
        tier=tier,
        title=title,
        confidence=confidence,
        subject=subject,
        reasons=reasons,
        scamType=scam_type if is_scam else None,
    )


def _aegis_result_to_scan_response(result: Dict[str, Any], *, subject: str) -> ScanImageResponse:
    analysis = result.get("scam_analysis")
    if isinstance(analysis, dict):
        analysis_dict: Optional[Dict[str, Any]] = analysis
    elif analysis is not None and hasattr(analysis, "model_dump"):
        analysis_dict = analysis.model_dump()
    else:
        analysis_dict = None

    pipeline_errors = list(result.get("errors") or [])
    verdict = _aegis_analysis_to_verdict(
        analysis_dict,
        subject=subject,
        errors=pipeline_errors,
    )
    return verdict.model_copy(update={
        "scan_id": result.get("scan_id"),
        "message_count": int(result.get("message_count") or 0),
        "errors": pipeline_errors,
    })


def _build_page_scan_conversation(
    *,
    url: str,
    title: str,
    text: str,
    html: str,
    fetch_error: Optional[str] = None,
) -> str:
    parts = [f"URL submitted for analysis: {url}"]
    if title:
        parts.append(f"Page title: {title}")
    if text.strip():
        parts.append(f"Visible page text:\n{text[:8000]}")
    elif html.strip():
        parts.append(f"Page HTML excerpt:\n{html[:3000]}")
    if fetch_error:
        parts.append(f"Fetch note: {fetch_error}")
    return "\n\n".join(parts)


@app.post(
    "/scan-image",
    tags=["aegis"],
    summary="Scan a screenshot for scams",
    response_model=ScanImageResponse,
    response_description="Watchtower verdict from the Aegis OCR + LLM pipeline.",
    operation_id="scanImage",
    responses={
        400: {"description": "Missing or invalid image upload."},
        502: {"description": "Aegis pipeline failed."},
        **COMMON_ERROR_RESPONSES,
    },
)
async def scan_image_route(
    file: UploadFile = File(..., description="Screenshot image (PNG, JPG, WEBP, etc.)."),
) -> ScanImageResponse:
    """
    Run the **Aegis** agent on an uploaded screenshot.

    OCR extracts the conversation, an LLM classifies scam type and red flags,
    and the image is deleted from disk after processing.
    """
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Expected an image file upload.")

    suffix = os.path.splitext(file.filename or "upload.png")[1].lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".gif"}:
        suffix = ".png"

    dest = UPLOAD_DIR / f"api-{uuid4().hex}{suffix}"
    try:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        dest.write_bytes(content)

        result = scan_image(str(dest))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Aegis scan failed: {exc}") from exc
    finally:
        if dest.exists():
            dest.unlink(missing_ok=True)

    analysis = result.get("scam_analysis")
    if isinstance(analysis, dict):
        analysis_dict: Optional[Dict[str, Any]] = analysis
    elif analysis is not None and hasattr(analysis, "model_dump"):
        analysis_dict = analysis.model_dump()
    else:
        analysis_dict = None

    return _aegis_result_to_scan_response(result, subject=file.filename or "Screenshot")


@app.post(
    "/scan-page",
    tags=["aegis"],
    summary="Fetch and scam-scan a webpage",
    response_model=ScanPageResponse,
    response_description="Aegis scam verdict plus page extract for Veritas.",
    operation_id="scanPage",
    responses={
        400: {"description": "Missing URL."},
        502: {"description": "Aegis pipeline failed."},
        **COMMON_ERROR_RESPONSES,
    },
)
def scan_page_route(body: ScanPageRequest) -> ScanPageResponse:
    """
    Mirror of the Chrome extension passive page scan.

    Fetches the URL when `text` / `html` are omitted, runs **Aegis** on the URL
    plus extracted signals, and returns the page body for a follow-up Veritas pass.
    """
    url = (body.url or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="url is required.")

    page_text = (body.text or "").strip()
    page_html = (body.html or "").strip()
    page_title = ""
    page_url = url
    fetch_error: Optional[str] = None
    images = list(body.images or [])

    if not page_text and not page_html:
        fetched = fetch_page(url)
        page_url = fetched.get("url") or url
        page_title = fetched.get("title") or ""
        page_text = fetched.get("text") or ""
        page_html = (fetched.get("html") or "")[:20_000]
        fetch_error = fetched.get("error")
        images = [
            PageImage(
                src=img.get("src", ""),
                alt=img.get("alt", ""),
                width=int(img.get("width") or 0),
                height=int(img.get("height") or 0),
            )
            for img in (fetched.get("images") or [])
            if img.get("src")
        ]

    conversation = "\n\n".join([
        aegis_page_scan_context(page_url),
        _build_page_scan_conversation(
            url=page_url,
            title=page_title,
            text=page_text,
            html=page_html,
            fetch_error=fetch_error,
        ),
    ])

    try:
        result = scan_text(conversation, input_type="url")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Aegis scan failed: {exc}") from exc

    verdict = _aegis_result_to_scan_response(result, subject=page_url)
    return ScanPageResponse(
        **verdict.model_dump(),
        page=PageExtract(
            url=page_url,
            title=page_title,
            text=page_text,
            html=page_html[:5000],
            images=images,
            fetch_error=fetch_error,
        ),
    )


def _phantom_raw_to_item(src: str, alt: str, raw: Dict[str, Any]) -> PhantomImageResult:
    result = raw.get("result") if isinstance(raw.get("result"), dict) else {}
    return PhantomImageResult(
        src=src,
        alt=alt,
        status=str(raw.get("status") or "error"),
        has_face=bool(raw.get("has_face")),
        face_count=int(raw.get("face_count") or 0),
        skip_reason=raw.get("skip_reason"),
        is_deepfake=result.get("is_deepfake"),
        is_ai_generated=result.get("is_ai_generated"),
        is_suspicious=result.get("is_suspicious"),
        confidence_score=result.get("confidence_score"),
        risk_level=result.get("risk_level"),
        detection_signals=list(result.get("detection_signals") or []),
        model_reasoning=result.get("model_reasoning"),
        error=raw.get("error"),
    )


@app.post(
    "/phantom/scan-images",
    tags=["phantom"],
    summary="Face-gate and deepfake-check page photos",
    response_model=PhantomPageScanResponse,
    operation_id="phantomScanPageImages",
)
def phantom_scan_images(body: PhantomPageScanRequest) -> PhantomPageScanResponse:
    """
    For each scraped page image: detect a face, then run Phantom ensemble.
    Images without a detectable face are skipped (not deepfake-checked).
    """
    from phantom_agent import run_phantom_scan

    images = [img for img in (body.images or []) if (img.src or "").strip()][: body.max_images]
    if not images:
        return PhantomPageScanResponse(status="NO_IMAGES", images_found=0, faces_checked=0, results=[])

    results: List[PhantomImageResult] = []
    faces_checked = 0

    for img in images:
        src = (img.src or "").strip()
        if not src.startswith(("http://", "https://")):
            results.append(PhantomImageResult(
                src=src,
                alt=img.alt or "",
                status="skipped",
                skip_reason="unsupported_url_scheme",
            ))
            continue
        try:
            raw = run_phantom_scan(src)
        except Exception as exc:
            results.append(PhantomImageResult(
                src=src,
                alt=img.alt or "",
                status="error",
                error=str(exc),
            ))
            continue
        item = _phantom_raw_to_item(src, img.alt or "", raw)
        results.append(item)
        if item.status == "success" and item.has_face:
            faces_checked += 1

    return PhantomPageScanResponse(
        status="OK",
        images_found=len(images),
        faces_checked=faces_checked,
        results=results,
    )


@app.post(
    "/check-deepfake",
    tags=["phantom"],
    summary="Deepfake-check one uploaded image (face-gated)",
    operation_id="checkDeepfake",
)
async def check_deepfake_route(
    file: UploadFile = File(..., description="Image containing a face to analyse."),
) -> Dict[str, Any]:
    """Upload a photo; Phantom detects a face first, then runs the ensemble."""
    from pathlib import Path as FilePath

    from phantom_agent import run_phantom_scan

    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Expected an image file upload.")

    suffix = FilePath(file.filename or "upload.png").suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".gif"}:
        suffix = ".png"

    dest = UPLOAD_DIR / f"phantom-{uuid4().hex}{suffix}"
    try:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        dest.write_bytes(content)
        return run_phantom_scan(str(dest))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Phantom scan failed: {exc}") from exc
    finally:
        if dest.exists():
            dest.unlink(missing_ok=True)


@app.post(
    "/detect-face",
    tags=["phantom"],
    summary="Detect whether an uploaded image contains a face",
    operation_id="detectFace",
)
async def detect_face_route(
    file: UploadFile = File(..., description="Image to check for faces."),
) -> Dict[str, Any]:
    from pathlib import Path as FilePath

    from phantom_agent import detect_faces_from_source

    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Expected an image file upload.")

    suffix = FilePath(file.filename or "upload.png").suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".gif"}:
        suffix = ".png"

    dest = UPLOAD_DIR / f"face-{uuid4().hex}{suffix}"
    try:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        dest.write_bytes(content)
        return detect_faces_from_source(str(dest))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Face detection failed: {exc}") from exc
    finally:
        if dest.exists():
            dest.unlink(missing_ok=True)


@app.post(
    "/fetch-page",
    tags=["veritas"],
    summary="Fetch a URL and return page text",
    response_model=FetchPageResponse,
    response_description="Page title and visible text for Veritas (no Aegis scan).",
    operation_id="fetchPage",
    responses={
        400: {"description": "Missing URL."},
        **COMMON_ERROR_RESPONSES,
    },
)
def fetch_page_route(body: FetchPageRequest) -> FetchPageResponse:
    """Fetch a public webpage for the Watchtower URL tab (Veritas-only path)."""
    url = (body.url or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="url is required.")

    page = fetch_page(url)
    return FetchPageResponse(
        url=page.get("url") or url,
        title=page.get("title") or "",
        text=page.get("text") or "",
        site_name=page.get("site_name") or "",
        fetch_error=page.get("error"),
    )


@app.post(
    "/scan-url",
    tags=["aegis"],
    summary="Scam-scan a URL string only",
    response_model=ScanImageResponse,
    response_description="Aegis verdict from the link alone (no page fetch).",
    operation_id="scanUrl",
    responses={
        400: {"description": "Missing URL."},
        502: {"description": "Aegis pipeline failed."},
        **COMMON_ERROR_RESPONSES,
    },
)
def scan_url_route(body: ScanUrlRequest) -> ScanImageResponse:
    """Classify a suspicious link without fetching the page (extension context-menu path)."""
    url = (body.url or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="url is required.")

    try:
        result = scan_text(f"Suspicious link submitted for analysis:\n{url}", input_type="url")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Aegis scan failed: {exc}") from exc

    return _aegis_result_to_scan_response(result, subject=url)


@app.post(
    "/scan-text",
    tags=["aegis"],
    summary="Scan a URL or message for scams",
    response_model=ScanImageResponse,
    response_description="Watchtower verdict from the Aegis LLM pipeline.",
    operation_id="scanText",
    responses={
        400: {"description": "Missing or empty text."},
        502: {"description": "Aegis pipeline failed."},
        **COMMON_ERROR_RESPONSES,
    },
)
def scan_text_route(body: ScanTextRequest) -> ScanImageResponse:
    """
    Run **Aegis** on pasted URL or message text (no OCR).

    The same LLM classifier used for screenshots analyses urgency, impersonation,
    and scam type, and confirmed scams are embedded into Pinecone.
    """
    text = (body.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="text is required.")

    subject = text[:120] + ("…" if len(text) > 120 else "")

    try:
        result = scan_text(text, input_type=body.input_type)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Aegis scan failed: {exc}") from exc

    analysis = result.get("scam_analysis")
    if isinstance(analysis, dict):
        analysis_dict: Optional[Dict[str, Any]] = analysis
    elif analysis is not None and hasattr(analysis, "model_dump"):
        analysis_dict = analysis.model_dump()
    else:
        analysis_dict = None

    return _aegis_result_to_scan_response(result, subject=subject)


@app.post(
    "/users",
    tags=["auth"],
    summary="Register Supabase Auth user",
    status_code=201,
    response_model=AuthSessionResponse,
    response_description="New auth user, linked profile, and session tokens.",
    operation_id="createAuthUser",
    responses={
        201: {"description": "User registered.", "model": AuthSessionResponse},
        **DB_ERROR_RESPONSES,
    },
)
def create_auth_user(body: AuthUserCreate) -> AuthSessionResponse:
    """
    Create a Supabase Auth user via the admin API and a matching `public.profiles` row.

    Rolls back the auth user if profile creation fails, then returns a signed-in session.
    """
    _require_db()
    auth_payload = {
        "email": body.email.strip(),
        "password": body.password,
        "email_confirm": body.email_confirm,
    }
    resp = requests.post(
        _auth_admin_url("users"),
        headers=_auth_headers(),
        json=auth_payload,
        timeout=30,
    )
    auth_data = _handle_auth_response(resp)
    user = _parse_auth_user(auth_data)

    user_name = (body.user_name or _default_user_name(body.email)).strip()
    try:
        _insert_profile_row(user.user_id, user_name, body.credibility)
    except HTTPException:
        _delete_auth_user(user.user_id)
        raise

    return _sign_in_with_password(body.email, body.password)


@app.post(
    "/auth/signin",
    tags=["auth"],
    summary="Sign in",
    response_model=AuthSessionResponse,
    response_description="Authenticated user, profile, and session tokens.",
    operation_id="signIn",
    responses={
        400: {"description": "Invalid email or password."},
        404: {"description": "Auth user exists but profile row is missing."},
        **DB_ERROR_RESPONSES,
    },
)
def sign_in(body: AuthSignInRequest) -> AuthSessionResponse:
    """Sign in with email and password via Supabase Auth."""
    _require_db()
    return _sign_in_with_password(body.email, body.password)


@app.post(
    "/appeals",
    tags=["appeals"],
    summary="Create appeal",
    status_code=201,
    response_model=Appeal,
    response_description="Newly created appeal row.",
    operation_id="createAppeal",
    responses={
        201: {"description": "Appeal created.", "model": Appeal},
        **DB_ERROR_RESPONSES,
    },
)
def create_appeal(body: AppealCreate) -> Appeal:
    """Create an appeal for a flagged webpage. Each user may appeal a webpage once."""
    _require_db()
    payload = body.model_dump(mode="json")
    resp = requests.post(
        _table_url(APPEALS_TABLE),
        headers=_db_headers(),
        json=payload,
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(
            resp,
            conflict_detail="An appeal already exists for this webpage and user.",
        ),
        not_found_detail="Appeal was not created.",
    )
    return Appeal.model_validate(row)


@app.get(
    "/appeals",
    tags=["appeals"],
    summary="List appeals",
    response_model=List[Appeal],
    response_description="Matching appeals ordered by newest first.",
    operation_id="listAppeals",
    responses=DB_ERROR_RESPONSES,
)
def list_appeals(
    user_id: Optional[UUID] = Query(default=None, description="Filter by submitting user."),
    webpage_id: Optional[UUID] = Query(default=None, description="Filter by flagged webpage."),
    status: Optional[AppealStatus] = Query(default=None, description="Filter by workflow status."),
    limit: int = Query(default=50, ge=1, le=200, description="Page size (max 200)."),
    offset: int = Query(default=0, ge=0, description="Rows to skip for pagination."),
) -> List[Appeal]:
    """List appeals with optional filters, newest first."""
    _require_db()
    params: Dict[str, str] = {
        "select": "*",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if user_id is not None:
        params["user_id"] = f"eq.{user_id}"
    if webpage_id is not None:
        params["webpage_id"] = f"eq.{webpage_id}"
    if status is not None:
        params["status"] = f"eq.{status}"

    resp = requests.get(
        _table_url(APPEALS_TABLE),
        headers=_db_headers(prefer=""),
        params=params,
        timeout=30,
    )
    data = _handle_db_response(resp)
    rows = data if isinstance(data, list) else []
    return [Appeal.model_validate(row) for row in rows]


@app.get(
    "/profiles",
    tags=["profiles"],
    summary="List profiles",
    response_model=List[Profile],
    response_description="Matching profiles ordered by newest first.",
    operation_id="listProfiles",
    responses=DB_ERROR_RESPONSES,
)
def list_profiles(
    user_name: Optional[str] = Query(default=None, description="Exact username match."),
    min_credibility: Optional[int] = Query(default=None, ge=0, description="Minimum credibility score."),
    limit: int = Query(default=50, ge=1, le=200, description="Page size (max 200)."),
    offset: int = Query(default=0, ge=0, description="Rows to skip for pagination."),
) -> List[Profile]:
    """List profiles with optional filters, newest first."""
    _require_db()
    params: Dict[str, str] = {
        "select": "*",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if user_name is not None:
        params["user_name"] = f"eq.{user_name}"
    if min_credibility is not None:
        params["credibility"] = f"gte.{min_credibility}"

    resp = requests.get(
        _table_url(PROFILES_TABLE),
        headers=_db_headers(prefer=""),
        params=params,
        timeout=30,
    )
    data = _handle_db_response(resp)
    rows = data if isinstance(data, list) else []
    return [Profile.model_validate(row) for row in rows]


@app.get(
    "/profiles/{user_id}",
    tags=["profiles"],
    summary="Get profile",
    response_model=Profile,
    response_description="Single profile row.",
    operation_id="getProfile",
    responses=DB_ERROR_RESPONSES,
)
def get_profile(
    user_id: Annotated[UUID, Path(description="Profile primary key (`user_id`).")],
) -> Profile:
    """Fetch a single profile by user id."""
    _require_db()
    resp = requests.get(
        _table_url(PROFILES_TABLE),
        headers=_db_headers(prefer=""),
        params={"user_id": f"eq.{user_id}", "select": "*"},
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Profile not found.")
    return Profile.model_validate(row)


@app.get(
    "/profiles/{user_id}/log",
    tags=["profiles"],
    summary="Get profile activity log",
    response_model=ProfileLogResponse,
    response_description="Chronological visit, check, and vote entries for My Logs.",
    operation_id="getProfileLog",
    responses=DB_ERROR_RESPONSES,
)
def get_profile_log(
    user_id: Annotated[UUID, Path(description="Profile primary key (`user_id`).")],
    entry_type: Optional[LogEntryType] = Query(default=None, description="Filter by entry type."),
    limit: int = Query(default=100, ge=1, le=500, description="Max entries to return."),
    offset: int = Query(default=0, ge=0, description="Skip newest N entries after sorting."),
) -> ProfileLogResponse:
    """Return the user's activity log, newest first."""
    _require_db()
    profile = _fetch_profile_row(user_id)
    entries = list(profile.log)
    if entry_type is not None:
        entries = [entry for entry in entries if entry.type == entry_type]
    entries.sort(key=lambda entry: entry.at, reverse=True)
    total = len(entries)
    page = entries[offset : offset + limit]
    return ProfileLogResponse(user_id=user_id, entries=page, total=total)


@app.post(
    "/profiles/{user_id}/log",
    tags=["profiles"],
    summary="Append profile log entries",
    status_code=201,
    response_model=ProfileLogResponse,
    response_description="Updated log after append.",
    operation_id="appendProfileLog",
    responses=DB_ERROR_RESPONSES,
)
def append_profile_log(
    body: ProfileLogAppendRequest,
    user_id: Annotated[UUID, Path(description="Profile primary key (`user_id`).")],
) -> ProfileLogResponse:
    """
    Append one or more events to the user's My Logs history.

    Entry types:
    - **visit** — website visited + community flag (`scam` / `warn` / `safe`)
    - **check** — Watchtower scam scan + verdict
    - **vote** — board upvote/downvote on a flagged site
    """
    _require_db()
    profile = _append_profile_log(user_id, body.entries)
    entries = list(profile.log)
    entries.sort(key=lambda entry: entry.at, reverse=True)
    return ProfileLogResponse(user_id=user_id, entries=entries, total=len(entries))


@app.patch(
    "/profiles/{user_id}",
    tags=["profiles"],
    summary="Update profile",
    response_model=Profile,
    response_description="Updated profile row.",
    operation_id="updateProfile",
    responses=DB_ERROR_RESPONSES,
)
def update_profile(
    body: ProfileUpdate,
    user_id: Annotated[UUID, Path(description="Profile primary key (`user_id`).")],
) -> Profile:
    """Update profile username and/or credibility."""
    _require_db()
    payload = body.model_dump(mode="json", exclude_unset=True)
    if not payload:
        raise HTTPException(status_code=400, detail="No fields to update.")

    resp = requests.patch(
        _table_url(PROFILES_TABLE),
        headers=_db_headers(),
        params={"user_id": f"eq.{user_id}"},
        json=payload,
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp),
        not_found_detail="Profile not found.",
    )
    return Profile.model_validate(row)


@app.delete(
    "/profiles/{user_id}",
    tags=["profiles"],
    summary="Delete profile",
    response_model=Profile,
    response_description="Deleted profile row.",
    operation_id="deleteProfile",
    responses=DB_ERROR_RESPONSES,
)
def delete_profile(
    user_id: Annotated[UUID, Path(description="Profile primary key (`user_id`).")],
) -> Profile:
    """Delete a profile."""
    _require_db()
    resp = requests.delete(
        _table_url(PROFILES_TABLE),
        headers=_db_headers(),
        params={"user_id": f"eq.{user_id}"},
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp),
        not_found_detail="Profile not found.",
    )
    return Profile.model_validate(row)


@app.get(
    "/appeals/{appeal_id}",
    tags=["appeals"],
    summary="Get appeal",
    response_model=Appeal,
    response_description="Single appeal row.",
    operation_id="getAppeal",
    responses=DB_ERROR_RESPONSES,
)
def get_appeal(
    appeal_id: Annotated[UUID, Path(description="Appeal primary key (`appeal_id`).")],
) -> Appeal:
    """Fetch a single appeal by id."""
    _require_db()
    resp = requests.get(
        _table_url(APPEALS_TABLE),
        headers=_db_headers(prefer=""),
        params={"appeal_id": f"eq.{appeal_id}", "select": "*"},
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Appeal not found.")
    return Appeal.model_validate(row)


@app.patch(
    "/appeals/{appeal_id}",
    tags=["appeals"],
    summary="Update appeal",
    response_model=Appeal,
    response_description="Updated appeal row.",
    operation_id="updateAppeal",
    responses=DB_ERROR_RESPONSES,
)
def update_appeal(
    body: AppealUpdate,
    appeal_id: Annotated[UUID, Path(description="Appeal primary key (`appeal_id`).")],
) -> Appeal:
    """Update appeal reason and/or status."""
    _require_db()
    payload = body.model_dump(mode="json", exclude_unset=True)
    if not payload:
        raise HTTPException(status_code=400, detail="No fields to update.")

    resp = requests.patch(
        _table_url(APPEALS_TABLE),
        headers=_db_headers(),
        params={"appeal_id": f"eq.{appeal_id}"},
        json=payload,
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp),
        not_found_detail="Appeal not found.",
    )
    return Appeal.model_validate(row)


@app.delete(
    "/appeals/{appeal_id}",
    tags=["appeals"],
    summary="Delete appeal",
    response_model=Appeal,
    response_description="Deleted appeal row.",
    operation_id="deleteAppeal",
    responses=DB_ERROR_RESPONSES,
)
def delete_appeal(
    appeal_id: Annotated[UUID, Path(description="Appeal primary key (`appeal_id`).")],
) -> Appeal:
    """Delete an appeal."""
    _require_db()
    resp = requests.delete(
        _table_url(APPEALS_TABLE),
        headers=_db_headers(),
        params={"appeal_id": f"eq.{appeal_id}"},
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp),
        not_found_detail="Appeal not found.",
    )
    return Appeal.model_validate(row)


@app.post(
    "/claims-cache/lookup",
    tags=["veritas"],
    summary="Look up a claim in the Supabase vector cache",
    response_model=ClaimsCacheLookupResponse,
    response_description="Pre-computed Veritas analysis from public.claims, or 404 if no hit.",
    operation_id="lookupClaimsCache",
    responses={
        **COMMON_ERROR_RESPONSES,
        404: {"description": "No showable cached verdict above similarity threshold."},
    },
)
def claims_cache_lookup(body: ClaimsCacheLookupRequest) -> ClaimsCacheLookupResponse:
    """
  Search `public.claims` by vector similarity (and exact claim_text).
  Returns stored verdict/reasoning/sources without running Groq/Tavily.
    """
    claim = (body.claim or "").strip()
    if len(claim) < 15:
        raise HTTPException(status_code=400, detail="Claim too short for cache lookup.")

    if not _db_configured():
        raise HTTPException(status_code=503, detail="Database not configured.")

    try:
        hit = lookup_cached_claim(claim, db=_get_supabase_client())
    except Exception as exc:
        log.warning("claims cache lookup failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"Cache lookup failed: {exc}") from exc

    if not hit:
        raise HTTPException(status_code=404, detail="No cached verdict for this claim.")

    payload = {
        "claim": hit.get("claim_text") or claim,
        "interpreted_claim": hit.get("interpreted_claim") or claim,
        "verdict": hit["verdict"],
        "truth_score": hit["truth_score"],
        "confidence_index": hit["confidence_index"],
        "reasoning": hit["reasoning"],
        "relevant_sources": hit.get("relevant_sources") or [],
        "recommendation": hit["recommendation"],
        "status": "OK",
        "from_cache": True,
        "similarity": hit.get("similarity", 1.0),
        "claim_id": str(hit["claim_id"]) if hit.get("claim_id") else None,
    }
    return ClaimsCacheLookupResponse.model_validate(payload)


@app.post(
    "/fact-check",
    tags=["veritas"],
    summary="Fact-check a single claim",
    response_model=FactCheckResponse,
    response_description="Veritas verdict, score, sources, and recommendation.",
    operation_id="factCheckClaim",
    responses=COMMON_ERROR_RESPONSES,
)
def fact_check(body: FactCheckRequest) -> FactCheckResponse:
    """Run Veritas on one claim. Uses `claim` if provided, otherwise extracts from text/title."""
    extracted = extract_claims(body.text, body.title, max_extract=1, max_check=1)
    claim = (body.claim or "").strip() or (extracted["to_check"][0] if extracted["to_check"] else "")
    if len(claim) < 15:
        raise HTTPException(status_code=400, detail="No checkable claim found.")

    result = run_factcheck(
        claim,
        page_url=(body.url or "").strip(),
        flagged=body.page_flagged,
    )
    if not result or not (result.get("verdict") if isinstance(result, dict) else getattr(result, "verdict", None)):
        raise HTTPException(
            status_code=422,
            detail="Veritas could not produce a verdict for this claim.",
        )

    if isinstance(result, dict):
        result.setdefault("claim", claim)
        result.setdefault("page_url", body.url)
        return FactCheckResponse.model_validate(result)
    payload = result.model_dump()  # type: ignore[union-attr]
    payload.setdefault("claim", claim)
    payload.setdefault("page_url", body.url)
    return FactCheckResponse.model_validate(payload)


def _url_fallback_claims(url: str, title: str = "", text: str = "") -> List[str]:
    """When scraping fails, still give Veritas enough context to verify the page."""
    host = urlparse(url).netloc or url
    claims: List[str] = []
    snippet = (text or "").strip()
    clean_title = (title or "").strip()

    if clean_title and len(clean_title) >= 18 and not is_challenge_or_thin_page(clean_title, snippet):
        claims.append(
            f'The webpage at {url} is titled "{clean_title}" and presents this as factual information.'
        )

    if snippet and len(snippet) >= 40:
        excerpt = snippet[:400].replace("\n", " ")
        claims.append(
            f'The page at {url} states: "{excerpt}"'
        )

    if not claims:
        claims.append(
            f"Verify whether the information, offers, and claims presented on {url} ({host}) "
            "are accurate and from a legitimate source."
        )
    return claims[:1]


def _run_fact_check_page(
    *,
    text: str,
    title: str,
    url: str,
    max_extract: int,
    max_check: int,
    page_flagged: bool = False,
    webpage_id: Optional[UUID] = None,
) -> FactCheckPageResponse:
    """Extract claims from page text and run Veritas on each."""
    bundle = extract_claims(
        text,
        title,
        max_extract=max_extract,
        max_check=max_check,
    )
    claims: List[str] = bundle["claims"]
    to_check: List[str] = bundle["to_check"]
    extraction_method = bundle.get("method", "unknown")

    if not claims and url:
        claims = _url_fallback_claims(url, title, text)
        to_check = claims[:max_check]
        extraction_method = "url_fallback"

    if not claims:
        return FactCheckPageResponse(
            status="NO_CLAIMS",
            page_url=url,
            claims_found=0,
            claims_extracted=[],
            claims_checked=0,
            results=[],
            message="Not enough readable text to extract fact-checkable claims.",
        )

    results: List[FactCheckPageItem] = []
    result_index = 0
    for claim in to_check:
        try:
            out = run_factcheck(
                claim,
                page_url=url,
                webpage_id=webpage_id,
                flagged=page_flagged,
            )
            if not out:
                continue
            row = out if isinstance(out, dict) else out.model_dump()
            if not is_showable_verdict(str(row.get("verdict", ""))):
                continue
            result_index += 1
            row.setdefault("claim", claim)
            row.setdefault("index", result_index)
            results.append(FactCheckPageItem.model_validate(row))
        except Exception as e:
            results.append(FactCheckPageItem(
                claim=claim,
                index=result_index + 1,
                verdict="UNVERIFIABLE",
                truth_score=0,
                confidence_index=0.0,
                reasoning=f"Veritas error: {e}",
                relevant_sources=[],
                recommendation="Could not complete this check.",
                status="ERROR",
            ))
            result_index += 1

    return FactCheckPageResponse(
        status="OK",
        page_url=url,
        claims_found=len(claims),
        claims_extracted=claims,
        claims_checked=len(to_check),
        extraction_method=extraction_method,
        results=results,
    )


def _veritas_page_to_watchtower(
    fact_check: FactCheckPageResponse,
    *,
    fetch_error: Optional[str] = None,
) -> Dict[str, Any]:
    """Map Veritas page results to the Watchtower tier / reasons contract."""
    if fetch_error:
        return {
            "tier": "warn",
            "title": "INCONCLUSIVE",
            "confidence": 0.5,
            "reasons": [fetch_error],
        }

    if fact_check.status == "NO_CLAIMS":
        msg = fact_check.message or "No fact-checkable claims found on this page."
        return {
            "tier": "warn",
            "title": "INCONCLUSIVE",
            "confidence": 0.5,
            "reasons": [msg],
        }

    results = [r for r in fact_check.results if is_showable_verdict(str(r.verdict))]
    contradicted = [r for r in results if str(r.verdict).upper() == "CONTRADICTED"]
    partial = [r for r in results if str(r.verdict).upper() == "PARTIALLY TRUE"]
    supported = [r for r in results if str(r.verdict).upper() == "SUPPORTED"]

    if contradicted:
        tier: WatchtowerTier = "scam"
        headline = "LIKELY SCAM"
    elif partial:
        tier = "warn"
        headline = "SUSPICIOUS"
    elif not results:
        tier = "warn"
        headline = "INCONCLUSIVE"
    else:
        tier = "safe"
        headline = "LOOKS SAFE"

    reasons: List[str] = []
    for row in results:
        claim_snip = row.claim[:100] + ("…" if len(row.claim) > 100 else "")
        reasons.append(f"{row.verdict}: \"{claim_snip}\"")
        if row.reasoning:
            reasons.append(row.reasoning.strip())

    if not reasons:
        if supported:
            reasons = ["Veritas found no false or misleading claims on this page."]
        else:
            reasons = ["Veritas could not verify the claims on this page."]

    conf_values = [float(r.confidence_index or 0.5) for r in results if r.status == "OK"]
    confidence = max(conf_values) if conf_values else 0.5
    if tier == "safe":
        confidence = max(confidence, 0.7)
    elif tier == "scam":
        confidence = max(confidence, 0.75)

    return {
        "tier": tier,
        "title": headline,
        "confidence": confidence,
        "reasons": reasons[:8],
    }


@app.post(
    "/fact-check-page",
    tags=["veritas"],
    summary="Extract and fact-check page claims",
    response_model=FactCheckPageResponse,
    response_description="Up to five extracted claims with per-claim Veritas results.",
    operation_id="factCheckPage",
    responses=COMMON_ERROR_RESPONSES,
)
def fact_check_page(body: FactCheckPageRequest) -> FactCheckPageResponse:
    """Summarise page text into at most five claims, then run Veritas on each."""
    return _run_fact_check_page(
        text=body.text,
        title=body.title,
        url=body.url,
        max_extract=body.max_extract,
        max_check=body.max_check,
        page_flagged=body.page_flagged,
    )


@app.post(
    "/check-url",
    tags=["veritas"],
    summary="Fetch a URL and fact-check its claims",
    response_model=CheckUrlResponse,
    response_description="Fetched page metadata, Veritas results, and a Watchtower summary.",
    operation_id="checkUrl",
    responses={
        400: {"description": "Missing or invalid URL."},
        502: {"description": "Veritas pipeline failed."},
        **COMMON_ERROR_RESPONSES,
    },
)
def check_url(body: CheckUrlRequest) -> CheckUrlResponse:
    """
    Fetch a public webpage, extract visible text, then hand off to **Veritas**.

    Claims are extracted from the page body and checked against Singapore official
  sources (gov.sg, CNA, etc.). Returns per-claim verdicts plus a Watchtower summary.
    """
    url = (body.url or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="url is required.")

    page = fetch_page(url)
    fetch_error = page.get("error")
    page_text = page.get("text") or ""
    page_title = page.get("title") or ""
    page_url = page.get("url") or url
    site_name = page.get("site_name") or ""

    fact_check = _run_fact_check_page(
        text=page_text,
        title=page_title,
        url=page_url,
        max_extract=body.max_check,
        max_check=body.max_check,
        page_flagged=False,
    )
    summary = _veritas_page_to_watchtower(fact_check)
    return CheckUrlResponse(
        page_url=page_url,
        page_title=page_title,
        site_name=site_name,
        text_length=len(page_text),
        fetch_error=fetch_error,
        fact_check=fact_check,
        tier=summary["tier"],
        title=summary["title"],
        confidence=summary["confidence"],
        reasons=summary["reasons"],
    )

# ─────────────────────────────────────────────────────────────────────────────
# ENUMS
# ─────────────────────────────────────────────────────────────────────────────

class VoteType(str, Enum):
    up       = "up"
    down     = "down"
    escalate = "escalate"


class ClaimStatus(str, Enum):
    unverified     = "unverified"
    verified_true  = "verified_true"
    verified_false = "verified_false"


# ─────────────────────────────────────────────────────────────────────────────
# PYDANTIC MODELS
# ─────────────────────────────────────────────────────────────────────────────

# ── Webpages ─────────────────────────────────────────────────────────────────

class WebpageCreate(BaseModel):
    webpage_url: str = Field(
        ..., description="Fully-qualified URL of the page being flagged."
    )
    webpage_text: Optional[str] = Field(
        None, description="Full visible text extracted from the page."
    )
    webpage_site_name: Optional[str] = Field(
        None, description="Human-readable site / domain label."
    )
    webpage_photos: Optional[list[str]] = Field(
        default=[], description="Array of Supabase Storage paths to extracted images."
    )


class WebpageUpdate(BaseModel):
    webpage_text: Optional[str] = Field(None, description="Replacement page text after a re-scrape.")
    webpage_site_name: Optional[str] = Field(None, description="Updated site label.")
    webpage_photos: Optional[list[str]] = Field(None, description="Replacement image-path array.")


class Webpage(BaseModel):
    webpage_id: UUID      = Field(..., description="Primary key.")
    webpage_url: str      = Field(..., description="URL of the webpage.")
    webpage_text: Optional[str]        = Field(None, description="Extracted page text.")
    webpage_site_name: Optional[str]   = Field(None, description="Site label.")
    webpage_photos: list[str]          = Field(default=[], description="Storage paths to images.")
    created_at: datetime  = Field(..., description="Row creation timestamp.")


# ── Votes ─────────────────────────────────────────────────────────────────────

class VoteCreate(BaseModel):
    webpage_id: UUID = Field(..., description="FK — the webpage being voted on.")
    user_id:    UUID = Field(..., description="FK — the user casting the vote.")
    vote_type: VoteType = Field(..., description="Vote direction: `up`, `down`, or `escalate`.")


class VoteUpdate(BaseModel):
    vote_type: VoteType = Field(..., description="New vote type to replace the existing one.")


class Vote(BaseModel):
    vote_id:    UUID      = Field(..., description="Primary key.")
    webpage_id: UUID      = Field(..., description="FK — voted webpage.")
    user_id:    UUID      = Field(..., description="FK — voting user.")
    vote_type:  VoteType  = Field(..., description="Current vote type.")
    created_at: datetime  = Field(..., description="Row creation timestamp.")


# ── Claims ────────────────────────────────────────────────────────────────────

class ClaimCreate(BaseModel):
    webpage_id:  UUID   = Field(..., description="FK — source webpage for this claim.")
    user_id:     UUID   = Field(..., description="FK — user submitting the claim.")
    claim_text:  str    = Field(..., description="The factual claim extracted from the page.")
    status: Optional[ClaimStatus] = Field(
        ClaimStatus.unverified,
        description="Initial verification status. Defaults to `unverified`.",
    )


class ClaimUpdate(BaseModel):
    claim_text: Optional[str]         = Field(None, description="Revised claim text after agent re-run.")
    status:     Optional[ClaimStatus] = Field(None, description="Updated verification status.")


class Claim(BaseModel):
    claim_id:   UUID         = Field(..., description="Primary key.")
    webpage_id: Optional[UUID] = Field(None, description="FK — source webpage (null for agent-extracted claims).")
    user_id:    Optional[UUID] = Field(None, description="FK — submitting user (null for agent-extracted claims).")
    claim_text: str          = Field(..., description="The misinformation claim.")
    status:     ClaimStatus  = Field(..., description="Current verification status.")
    flagged:    Optional[bool] = Field(None, description="Whether the source page was flagged suspicious/scam.")
    verdict:    Optional[str] = Field(None, description="Veritas verdict when agent-checked.")
    truth_score: Optional[int] = Field(None, description="Veritas truth score 0–100.")
    page_url:   Optional[str] = Field(None, description="Source page URL when checked via Watchtower.")
    created_at: datetime     = Field(..., description="Row creation timestamp.")


# ── Scams ─────────────────────────────────────────────────────────────────────

class ScamCreate(BaseModel):
    webpage_id:       Optional[UUID]  = Field(None, description="FK — associated webpage (nullable for bot-submitted scams).")
    reported_by:      Optional[UUID]  = Field(None, description="FK — user or bot that reported the scam.")
    scam_type:        Optional[str]   = Field(None, description="Scam category, e.g. `cpf_impersonation`, `love_scam`.")
    description:      Optional[str]   = Field(None, description="Aegis agent summary and reasoning.")
    confidence_score: Optional[float] = Field(None, ge=0.0, le=1.0, description="Agent confidence (0.0 – 1.0).")


class ScamUpdate(BaseModel):
    scam_type:        Optional[str]   = Field(None, description="Revised scam category.")
    description:      Optional[str]   = Field(None, description="Revised description after re-processing.")
    confidence_score: Optional[float] = Field(None, ge=0.0, le=1.0, description="Revised confidence score.")


class Scam(BaseModel):
    scam_id:          UUID           = Field(..., description="Primary key.")
    webpage_id:       Optional[UUID] = Field(None, description="FK — associated webpage.")
    reported_by:      Optional[UUID] = Field(None, description="FK — reporting user.")
    scam_type:        Optional[str]  = Field(None, description="Scam category.")
    description:      Optional[str]  = Field(None, description="Agent summary.")
    confidence_score: Optional[float]= Field(None, description="Agent confidence (0.0 – 1.0).")
    created_at:       datetime       = Field(..., description="Row creation timestamp.")


# ═════════════════════════════════════════════════════════════════════════════
# WEBPAGES
# ═════════════════════════════════════════════════════════════════════════════

@app.post(
    "/webpages",
    tags=["webpages"],
    summary="Create webpage",
    status_code=201,
    response_model=Webpage,
    response_description="Newly created webpage row.",
    operation_id="createWebpage",
    responses={
        201: {"description": "Webpage created.", "model": Webpage},
        **DB_ERROR_RESPONSES,
    },
)
def create_webpage(body: WebpageCreate) -> Webpage:
    """
    Add a new webpage to the database.

    Typically called by the **Veritas agent** or the Chrome extension backend
    immediately after a page is scraped. Rejects duplicate URLs via the
    `UNIQUE` constraint on `webpage_url`.
    """
    _require_db()
    payload = body.model_dump(mode="json")
    resp = requests.post(
        _table_url(WEBPAGES_TABLE),
        headers=_db_headers(),
        json=payload,
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp, conflict_detail="A record for this URL already exists."),
        not_found_detail="Webpage was not created.",
    )
    return Webpage.model_validate(row)


@app.get(
    "/webpages",
    tags=["webpages"],
    summary="List webpages",
    response_model=list[Webpage],
    response_description="All webpage rows, optionally filtered by URL.",
    operation_id="listWebpages",
    responses=DB_ERROR_RESPONSES,
)
def list_webpages(
    url: Annotated[
        Optional[str],
        Query(description="Filter by exact `webpage_url`. Used by the extension for dedup checks."),
    ] = None,
) -> list[Webpage]:
    """
    Return all stored webpages.

    Pass `?url=<exact-url>` to look up a specific page — useful for the
    Chrome extension dedup check before triggering a fresh scrape.
    """
    _require_db()
    params: dict = {"select": "*"}
    if url:
        params["webpage_url"] = f"eq.{url}"
    resp = requests.get(
        _table_url(WEBPAGES_TABLE),
        headers=_db_headers(prefer=""),
        params=params,
        timeout=30,
    )
    return [Webpage.model_validate(r) for r in _handle_db_response(resp)]


@app.get(
    "/webpages/{webpage_id}",
    tags=["webpages"],
    summary="Get webpage",
    response_model=Webpage,
    response_description="Single webpage row.",
    operation_id="getWebpage",
    responses=DB_ERROR_RESPONSES,
)
def get_webpage(
    webpage_id: Annotated[UUID, Path(description="Webpage primary key (`webpage_id`).")],
) -> Webpage:
    """Fetch a single webpage record by its UUID."""
    _require_db()
    resp = requests.get(
        _table_url(WEBPAGES_TABLE),
        headers=_db_headers(prefer=""),
        params={"webpage_id": f"eq.{webpage_id}", "select": "*"},
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Webpage not found.")
    return Webpage.model_validate(row)


@app.put(
    "/webpages/{webpage_id}",
    tags=["webpages"],
    summary="Update webpage",
    response_model=Webpage,
    response_description="Updated webpage row.",
    operation_id="updateWebpage",
    responses=DB_ERROR_RESPONSES,
)
def update_webpage(
    body: WebpageUpdate,
    webpage_id: Annotated[UUID, Path(description="Webpage primary key (`webpage_id`).")],
) -> Webpage:
    """
    Replace one or more fields on a webpage record.

    Typically called after a **re-scrape** to refresh `webpage_text` and
    `webpage_photos`. Only fields present in the request body are updated.
    """
    _require_db()
    payload = body.model_dump(mode="json", exclude_unset=True)
    if not payload:
        raise HTTPException(status_code=400, detail="No fields to update.")
    resp = requests.patch(
        _table_url(WEBPAGES_TABLE),
        headers=_db_headers(),
        params={"webpage_id": f"eq.{webpage_id}"},
        json=payload,
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Webpage not found.")
    return Webpage.model_validate(row)


@app.delete(
    "/webpages/{webpage_id}",
    tags=["webpages"],
    summary="Delete webpage",
    response_model=Webpage,
    response_description="Deleted webpage row.",
    operation_id="deleteWebpage",
    responses=DB_ERROR_RESPONSES,
)
def delete_webpage(
    webpage_id: Annotated[UUID, Path(description="Webpage primary key (`webpage_id`).")],
) -> Webpage:
    """
    Hard-delete a webpage record.

    FK constraints cascade the deletion to associated **votes**, **appeals**,
    and **claims** rows automatically.
    """
    _require_db()
    resp = requests.delete(
        _table_url(WEBPAGES_TABLE),
        headers=_db_headers(),
        params={"webpage_id": f"eq.{webpage_id}"},
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Webpage not found.")
    return Webpage.model_validate(row)


# ═════════════════════════════════════════════════════════════════════════════
# COMPOUND ACTIONS — find-or-create webpage then perform an action
# These keep all DB orchestration on the server so the frontend makes one call.
# ═════════════════════════════════════════════════════════════════════════════

def _ensure_webpage(webpage_url: str, webpage_site_name: Optional[str] = None) -> Webpage:
    """Return the existing webpage row for this URL, creating it if absent."""
    resp = requests.get(
        _table_url(WEBPAGES_TABLE),
        headers=_db_headers(prefer=""),
        params={"webpage_url": f"eq.{webpage_url}", "select": "*"},
        timeout=30,
    )
    rows = _handle_db_response(resp)
    if isinstance(rows, list) and rows:
        return Webpage.model_validate(rows[0])
    # Not found — create it.
    create_resp = requests.post(
        _table_url(WEBPAGES_TABLE),
        headers=_db_headers(),
        json={"webpage_url": webpage_url, "webpage_site_name": webpage_site_name or webpage_url},
        timeout=30,
    )
    # Handle a concurrent creation race (409 unique constraint).
    if create_resp.status_code == 409:
        retry = requests.get(
            _table_url(WEBPAGES_TABLE),
            headers=_db_headers(prefer=""),
            params={"webpage_url": f"eq.{webpage_url}", "select": "*"},
            timeout=30,
        )
        rows = _handle_db_response(retry)
        if isinstance(rows, list) and rows:
            return Webpage.model_validate(rows[0])
    row = _single_row(
        _handle_db_response(create_resp),
        not_found_detail="Webpage was not created.",
    )
    return Webpage.model_validate(row)


class FlagRequest(BaseModel):
    webpage_url: str = Field(..., description="URL of the page being flagged.")
    webpage_site_name: Optional[str] = Field(None, description="Human-readable site label.")
    user_id: UUID = Field(..., description="User submitting the flag.")
    scam_type: Optional[str] = Field(None, description="Scam category, e.g. `phishing`, `delivery_scam`.")
    description: Optional[str] = Field(None, description="Short description of why this is a scam.")
    confidence_score: Optional[float] = Field(None, ge=0.0, le=1.0, description="Reporter confidence (0–1).")


class FlagResponse(BaseModel):
    webpage: Webpage
    scam: Scam


@app.post(
    "/flag",
    tags=["webpages"],
    summary="Flag a URL as a scam (find-or-create webpage + log scam)",
    response_model=FlagResponse,
    status_code=201,
    operation_id="flagWebpage",
)
def flag_webpage(body: FlagRequest) -> FlagResponse:
    """
    Single call to flag a URL from the Community Board or Report Page.
    Resolves (or creates) the `webpages` row for the URL, then logs a
    `scams` row linked to it. All DB orchestration stays server-side.
    """
    _require_db()
    page = _ensure_webpage(body.webpage_url, body.webpage_site_name)
    scam_payload = {
        "webpage_id": str(page.webpage_id),
        "reported_by": str(body.user_id),
        "scam_type": body.scam_type,
        "description": body.description,
        "confidence_score": body.confidence_score,
    }
    resp = requests.post(
        _table_url(SCAMS_TABLE),
        headers=_db_headers(),
        json=scam_payload,
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp, conflict_detail="A conflicting scam record already exists."),
        not_found_detail="Scam record was not created.",
    )
    return FlagResponse(webpage=page, scam=Scam.model_validate(row))


class CastVoteRequest(BaseModel):
    webpage_url: str = Field(..., description="URL of the page being voted on.")
    webpage_site_name: Optional[str] = Field(None, description="Human-readable site label.")
    user_id: UUID = Field(..., description="User casting the vote.")
    vote_type: VoteType = Field(..., description="Vote direction: `up`, `down`, or `escalate`.")


class CastVoteResponse(BaseModel):
    webpage: Webpage
    vote: Vote


@app.post(
    "/cast-vote",
    tags=["votes"],
    summary="Vote on a URL (find-or-create webpage + cast vote)",
    response_model=CastVoteResponse,
    status_code=201,
    operation_id="castVote",
)
def cast_vote(body: CastVoteRequest) -> CastVoteResponse:
    """
    Single call to vote on a URL from the Community Board.
    Resolves (or creates) the `webpages` row, then records the vote.

    Enforces **one vote per (webpage, user)**: if the user has already voted on
    this page, their existing vote is updated to the new direction instead of
    inserting a duplicate row.
    """
    _require_db()
    page = _ensure_webpage(body.webpage_url, body.webpage_site_name)

    # Has this user already voted on this page?
    existing = requests.get(
        _table_url(VOTES_TABLE),
        headers=_db_headers(prefer=""),
        params={
            "webpage_id": f"eq.{page.webpage_id}",
            "user_id": f"eq.{body.user_id}",
            "select": "vote_id",
            "limit": "1",
        },
        timeout=30,
    )
    existing_rows = _handle_db_response(existing)

    if existing_rows:
        # Update the single existing vote rather than creating another row.
        vote_id = existing_rows[0]["vote_id"]
        resp = requests.patch(
            _table_url(VOTES_TABLE),
            headers=_db_headers(),
            params={"vote_id": f"eq.{vote_id}"},
            json={"vote_type": body.vote_type.value},
            timeout=30,
        )
        not_found = "Vote could not be updated."
    else:
        resp = requests.post(
            _table_url(VOTES_TABLE),
            headers=_db_headers(),
            json={
                "webpage_id": str(page.webpage_id),
                "user_id": str(body.user_id),
                "vote_type": body.vote_type.value,
            },
            timeout=30,
        )
        not_found = "Vote was not created."

    row = _single_row(_handle_db_response(resp), not_found_detail=not_found)
    return CastVoteResponse(webpage=page, vote=Vote.model_validate(row))


class SubmitAppealRequest(BaseModel):
    webpage_url: str = Field(..., description="URL of the flagged page being appealed.")
    webpage_site_name: Optional[str] = Field(None, description="Human-readable site label.")
    user_id: UUID = Field(..., description="User submitting the appeal.")
    reason: Optional[str] = Field(None, description="Why this flag should be reviewed.")


class SubmitAppealResponse(BaseModel):
    webpage: Webpage
    appeal: Appeal


@app.post(
    "/submit-appeal",
    tags=["appeals"],
    summary="Appeal a flagged URL (find-or-create webpage + create appeal)",
    response_model=SubmitAppealResponse,
    status_code=201,
    operation_id="submitAppeal",
)
def submit_appeal(body: SubmitAppealRequest) -> SubmitAppealResponse:
    """
    Single call to appeal a flagged URL from the Community Board.
    Resolves (or creates) the `webpages` row, then creates the appeal.
    Each user may only appeal a given webpage once (409 on duplicate).
    """
    _require_db()
    page = _ensure_webpage(body.webpage_url, body.webpage_site_name)
    appeal_payload = {
        "webpage_id": str(page.webpage_id),
        "user_id": str(body.user_id),
        "reason": body.reason,
        "status": "pending",
    }
    resp = requests.post(
        _table_url(APPEALS_TABLE),
        headers=_db_headers(),
        json=appeal_payload,
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp, conflict_detail="An appeal already exists for this webpage and user."),
        not_found_detail="Appeal was not created.",
    )
    return SubmitAppealResponse(webpage=page, appeal=Appeal.model_validate(row))


# ═════════════════════════════════════════════════════════════════════════════
# VOTES
# ═════════════════════════════════════════════════════════════════════════════

@app.post(
    "/votes",
    tags=["votes"],
    summary="Create vote",
    status_code=201,
    response_model=Vote,
    response_description="Newly created vote row.",
    operation_id="createVote",
    responses={
        201: {"description": "Vote cast.", "model": Vote},
        **DB_ERROR_RESPONSES,
    },
)
def create_vote(body: VoteCreate) -> Vote:
    """
    Cast a vote (`up` / `down` / `escalate`) on a webpage.

    The `UNIQUE(webpage_id, user_id)` constraint prevents a user from voting
    more than once on the same page — a 409 is returned on a duplicate attempt.
    """
    _require_db()
    payload = body.model_dump(mode="json")
    resp = requests.post(
        _table_url(VOTES_TABLE),
        headers=_db_headers(),
        json=payload,
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp, conflict_detail="User has already voted on this webpage."),
        not_found_detail="Vote was not created.",
    )
    return Vote.model_validate(row)


@app.get(
    "/votes",
    tags=["votes"],
    summary="List votes",
    response_model=list[Vote],
    response_description="All vote rows for a given webpage.",
    operation_id="listVotes",
    responses=DB_ERROR_RESPONSES,
)
def list_votes(
    webpage_id: Annotated[
        UUID,
        Query(description="Return all votes cast on this webpage."),
    ],
) -> list[Vote]:
    """
    Return every vote associated with a specific webpage.

    The frontend uses this to compute the live tally displayed in the popup
    panel (`up` count, `down` count, `escalate` count).
    """
    _require_db()
    resp = requests.get(
        _table_url(VOTES_TABLE),
        headers=_db_headers(prefer=""),
        params={"webpage_id": f"eq.{webpage_id}", "select": "*"},
        timeout=30,
    )
    return [Vote.model_validate(r) for r in _handle_db_response(resp)]


@app.get(
    "/votes/{vote_id}",
    tags=["votes"],
    summary="Get vote",
    response_model=Vote,
    response_description="Single vote row.",
    operation_id="getVote",
    responses=DB_ERROR_RESPONSES,
)
def get_vote(
    vote_id: Annotated[UUID, Path(description="Vote primary key (`vote_id`).")],
) -> Vote:
    """Fetch a single vote record by its UUID."""
    _require_db()
    resp = requests.get(
        _table_url(VOTES_TABLE),
        headers=_db_headers(prefer=""),
        params={"vote_id": f"eq.{vote_id}", "select": "*"},
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Vote not found.")
    return Vote.model_validate(row)


@app.patch(
    "/votes/{vote_id}",
    tags=["votes"],
    summary="Update vote",
    response_model=Vote,
    response_description="Updated vote row.",
    operation_id="updateVote",
    responses=DB_ERROR_RESPONSES,
)
def update_vote(
    body: VoteUpdate,
    vote_id: Annotated[UUID, Path(description="Vote primary key (`vote_id`).")],
) -> Vote:
    """
    Change the `vote_type` on an existing vote.

    Used when a Guardian switches their signal — e.g. from `up` (confirm) to
    `escalate` after reading the Veritas reasoning chain. `webpage_id` and
    `user_id` are immutable after creation.
    """
    _require_db()
    payload = body.model_dump(mode="json", exclude_unset=True)
    if not payload:
        raise HTTPException(status_code=400, detail="No fields to update.")
    resp = requests.patch(
        _table_url(VOTES_TABLE),
        headers=_db_headers(),
        params={"vote_id": f"eq.{vote_id}"},
        json=payload,
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Vote not found.")
    return Vote.model_validate(row)


@app.delete(
    "/votes/{vote_id}",
    tags=["votes"],
    summary="Delete vote",
    response_model=Vote,
    response_description="Deleted vote row.",
    operation_id="deleteVote",
    responses=DB_ERROR_RESPONSES,
)
def delete_vote(
    vote_id: Annotated[UUID, Path(description="Vote primary key (`vote_id`).")],
) -> Vote:
    """
    Retract a vote.

    Available during the 48-hour appeal window. After a verdict is locked,
    vote deletion should be blocked at the application layer.
    """
    _require_db()
    resp = requests.delete(
        _table_url(VOTES_TABLE),
        headers=_db_headers(),
        params={"vote_id": f"eq.{vote_id}"},
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Vote not found.")
    return Vote.model_validate(row)


# ═════════════════════════════════════════════════════════════════════════════
# CLAIMS
# ═════════════════════════════════════════════════════════════════════════════

@app.post(
    "/claims",
    tags=["claims"],
    summary="Create claim",
    status_code=201,
    response_model=Claim,
    response_description="Newly created claim row.",
    operation_id="createClaim",
    responses={
        201: {"description": "Claim submitted.", "model": Claim},
        **DB_ERROR_RESPONSES,
    },
)
def create_claim(body: ClaimCreate) -> Claim:
    """
    Submit a misinformation claim extracted from a webpage.

    Called by the **Veritas agent** after fact-checking, or manually by a
    Guardian. The `UNIQUE(webpage_id, user_id)` constraint allows one claim
    submission per user per page — a 409 is returned on duplicates.
    """
    _require_db()
    payload = body.model_dump(mode="json")
    resp = requests.post(
        _table_url(CLAIMS_TABLE),
        headers=_db_headers(),
        json=payload,
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp, conflict_detail="A claim already exists for this user and webpage."),
        not_found_detail="Claim was not created.",
    )
    return Claim.model_validate(row)


@app.get(
    "/claims",
    tags=["claims"],
    summary="List claims",
    response_model=list[Claim],
    response_description="All claim rows for a given webpage.",
    operation_id="listClaims",
    responses=DB_ERROR_RESPONSES,
)
def list_claims(
    webpage_id: Annotated[
        Optional[UUID],
        Query(description="Filter to claims for one webpage. Omit to list all (newest first)."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="Page size (max 200).")] = 50,
) -> list[Claim]:
    """
    Return claims. Pass `webpage_id` to scope to one page (used by the popup
    fact-check badges), or omit it to get the newest claims across the village
    — the Community Board's **Top Trending Misinformation** feed.
    """
    _require_db()
    params: dict = {"select": "*", "order": "created_at.desc", "limit": str(limit)}
    if webpage_id is not None:
        params["webpage_id"] = f"eq.{webpage_id}"
    resp = requests.get(
        _table_url(CLAIMS_TABLE),
        headers=_db_headers(prefer=""),
        params=params,
        timeout=30,
    )
    return [Claim.model_validate(r) for r in _handle_db_response(resp)]


@app.get(
    "/claims/{claim_id}",
    tags=["claims"],
    summary="Get claim",
    response_model=Claim,
    response_description="Single claim row.",
    operation_id="getClaim",
    responses=DB_ERROR_RESPONSES,
)
def get_claim(
    claim_id: Annotated[UUID, Path(description="Claim primary key (`claim_id`).")],
) -> Claim:
    """Fetch a single claim by its UUID."""
    _require_db()
    resp = requests.get(
        _table_url(CLAIMS_TABLE),
        headers=_db_headers(prefer=""),
        params={"claim_id": f"eq.{claim_id}", "select": "*"},
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Claim not found.")
    return Claim.model_validate(row)


@app.put(
    "/claims/{claim_id}",
    tags=["claims"],
    summary="Update claim",
    response_model=Claim,
    response_description="Updated claim row.",
    operation_id="updateClaim",
    responses=DB_ERROR_RESPONSES,
)
def update_claim(
    body: ClaimUpdate,
    claim_id: Annotated[UUID, Path(description="Claim primary key (`claim_id`).")],
) -> Claim:
    """
    Update `claim_text` and/or `status` on an existing claim.

    Called by the **Veritas agent** after a re-run with new community context,
    or by a moderator after manual review. Only fields present in the request
    body are written.

    When `status` changes to/from `verified_false` or `verified_true`, the
    submitting user's karma is adjusted — confirming a flag as misinformation
    rewards good judgement, while a flag that turns out to be true (a false
    alarm) costs trust.
    """
    _require_db()
    payload = body.model_dump(mode="json", exclude_unset=True)
    if not payload:
        raise HTTPException(status_code=400, detail="No fields to update.")

    existing = _single_row(
        _handle_db_response(requests.get(
            _table_url(CLAIMS_TABLE),
            headers=_db_headers(prefer=""),
            params={"claim_id": f"eq.{claim_id}", "select": "user_id,status"},
            timeout=30,
        )),
        not_found_detail="Claim not found.",
    )

    resp = requests.patch(
        _table_url(CLAIMS_TABLE),
        headers=_db_headers(),
        params={"claim_id": f"eq.{claim_id}"},
        json=payload,
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Claim not found.")

    if "status" in payload:
        delta = _karma_delta_for_claim_status(existing.get("status"), payload["status"])
        if delta:
            _adjust_credibility(UUID(str(existing["user_id"])), delta)

    return Claim.model_validate(row)


@app.delete(
    "/claims/{claim_id}",
    tags=["claims"],
    summary="Delete claim",
    response_model=Claim,
    response_description="Deleted claim row.",
    operation_id="deleteClaim",
    responses=DB_ERROR_RESPONSES,
)
def delete_claim(
    claim_id: Annotated[UUID, Path(description="Claim primary key (`claim_id`).")],
) -> Claim:
    """
    Remove a claim record.

    Used when a moderator determines a claim was submitted in bad faith
    or is a confirmed false positive.
    """
    _require_db()
    resp = requests.delete(
        _table_url(CLAIMS_TABLE),
        headers=_db_headers(),
        params={"claim_id": f"eq.{claim_id}"},
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Claim not found.")
    return Claim.model_validate(row)


# ═════════════════════════════════════════════════════════════════════════════
# SCAMS
# ═════════════════════════════════════════════════════════════════════════════

@app.post(
    "/scams",
    tags=["scams"],
    summary="Create scam",
    status_code=201,
    response_model=Scam,
    response_description="Newly created scam row.",
    operation_id="createScam",
    responses={
        201: {"description": "Scam record logged.", "model": Scam},
        **DB_ERROR_RESPONSES,
    },
)
def create_scam(body: ScamCreate) -> Scam:
    """
    Log a new scam detection result from the **Aegis agent**.

    Multiple scam records can exist for the same webpage (e.g. a page
    contains both a CPF impersonation and a phishing link). Both
    `webpage_id` and `reported_by` are nullable to support Telegram
    bot submissions that have no associated web URL.
    """
    _require_db()
    payload = body.model_dump(mode="json")
    resp = requests.post(
        _table_url(SCAMS_TABLE),
        headers=_db_headers(),
        json=payload,
        timeout=30,
    )
    row = _single_row(
        _handle_db_response(resp, conflict_detail="A conflicting scam record already exists."),
        not_found_detail="Scam record was not created.",
    )
    return Scam.model_validate(row)


@app.get(
    "/scams",
    tags=["scams"],
    summary="List scams",
    response_model=list[Scam],
    response_description="All scam rows, optionally filtered.",
    operation_id="listScams",
    responses=DB_ERROR_RESPONSES,
)
def list_scams(
    webpage_id: Annotated[
        Optional[UUID],
        Query(description="Filter by associated `webpage_id`."),
    ] = None,
    scam_type: Annotated[
        Optional[str],
        Query(description="Filter by scam category, e.g. `cpf_impersonation`, `love_scam`."),
    ] = None,
    reported_by: Annotated[
        Optional[UUID],
        Query(description="Filter to scams reported by one user (`profiles.user_id`)."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="Page size (max 200).")] = 50,
) -> list[Scam]:
    """
    Return scam records, newest first.

    Supports optional filtering by `webpage_id`, `scam_type`, and/or
    `reported_by`. The Community Board's **Top Trending Scams** feed calls
    this unfiltered; the Report page passes `reported_by` for "your reports".
    """
    _require_db()
    params: dict = {"select": "*", "order": "created_at.desc", "limit": str(limit)}
    if webpage_id:
        params["webpage_id"] = f"eq.{webpage_id}"
    if scam_type:
        params["scam_type"] = f"eq.{scam_type}"
    if reported_by:
        params["reported_by"] = f"eq.{reported_by}"
    resp = requests.get(
        _table_url(SCAMS_TABLE),
        headers=_db_headers(prefer=""),
        params=params,
        timeout=30,
    )
    return [Scam.model_validate(r) for r in _handle_db_response(resp)]


@app.get(
    "/scams/{scam_id}",
    tags=["scams"],
    summary="Get scam",
    response_model=Scam,
    response_description="Single scam row.",
    operation_id="getScam",
    responses=DB_ERROR_RESPONSES,
)
def get_scam(
    scam_id: Annotated[UUID, Path(description="Scam primary key (`scam_id`).")],
) -> Scam:
    """Fetch a single scam record by its UUID."""
    _require_db()
    resp = requests.get(
        _table_url(SCAMS_TABLE),
        headers=_db_headers(prefer=""),
        params={"scam_id": f"eq.{scam_id}", "select": "*"},
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Scam record not found.")
    return Scam.model_validate(row)


@app.put(
    "/scams/{scam_id}",
    tags=["scams"],
    summary="Update scam",
    response_model=Scam,
    response_description="Updated scam row.",
    operation_id="updateScam",
    responses=DB_ERROR_RESPONSES,
)
def update_scam(
    body: ScamUpdate,
    scam_id: Annotated[UUID, Path(description="Scam primary key (`scam_id`).")],
) -> Scam:
    """
    Update `scam_type`, `description`, and/or `confidence_score` on an existing scam.

    Called when the **Aegis agent** re-processes a submission with additional
    context (e.g. after a Guardian escalates with new evidence). Only fields
    present in the request body are written.
    """
    _require_db()
    payload = body.model_dump(mode="json", exclude_unset=True)
    if not payload:
        raise HTTPException(status_code=400, detail="No fields to update.")
    resp = requests.patch(
        _table_url(SCAMS_TABLE),
        headers=_db_headers(),
        params={"scam_id": f"eq.{scam_id}"},
        json=payload,
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Scam record not found.")
    return Scam.model_validate(row)


@app.delete(
    "/scams/{scam_id}",
    tags=["scams"],
    summary="Delete scam",
    response_model=Scam,
    response_description="Deleted scam row.",
    operation_id="deleteScam",
    responses=DB_ERROR_RESPONSES,
)
def delete_scam(
    scam_id: Annotated[UUID, Path(description="Scam primary key (`scam_id`).")],
) -> Scam:
    """
    Remove a scam record.

    Also called as the cleanup step at the end of the Aegis pipeline after
    the uploaded screenshot has been deleted from local storage via
    `DELETE /remove-img`.
    """
    _require_db()
    resp = requests.delete(
        _table_url(SCAMS_TABLE),
        headers=_db_headers(),
        params={"scam_id": f"eq.{scam_id}"},
        timeout=30,
    )
    row = _single_row(_handle_db_response(resp), not_found_detail="Scam record not found.")
    return Scam.model_validate(row)


# ═════════════════════════════════════════════════════════════════════════════
# AEGIS — screenshot scam scan
# ═════════════════════════════════════════════════════════════════════════════

class AegisScanResponse(BaseModel):
    """Result of running the Aegis pipeline on an uploaded screenshot."""
    scan_id: Optional[str]          = Field(None, description="Per-scan id assigned by Aegis.")
    image_hash: Optional[str]       = Field(None, description="SHA-256 of the uploaded image (dedup).")
    message_count: int              = Field(0, description="Messages OCR'd out of the screenshot.")
    image_deleted: Optional[bool]   = Field(None, description="Whether the upload was deleted post-scan.")
    pinecone_upserted: Optional[bool] = Field(None, description="Whether vectors were written to Pinecone.")
    scam_analysis: Optional[Dict[str, Any]] = Field(None, description="Full ScamAnalysis (null if none produced).")
    scam_id: Optional[UUID]         = Field(None, description="`scams` row id if the result was logged to the DB.")
    errors: List[str]               = Field(default_factory=list, description="Non-fatal pipeline errors.")


def _persist_aegis_scam(
    analysis: Dict[str, Any],
    *,
    reported_by: Optional[UUID],
    webpage_id: Optional[UUID],
) -> Optional[UUID]:
    """Best-effort: log a confirmed scam to the `scams` table. Returns the new id."""
    if not _db_configured():
        return None
    payload = {
        "webpage_id": str(webpage_id) if webpage_id else None,
        "reported_by": str(reported_by) if reported_by else None,
        "scam_type": (analysis.get("scam_type") or "UNKNOWN").lower(),
        "description": analysis.get("summary_reasoning"),
        "confidence_score": analysis.get("confidence"),
    }
    try:
        resp = requests.post(
            _table_url(SCAMS_TABLE),
            headers=_db_headers(),
            json=payload,
            timeout=30,
        )
        rows = _handle_db_response(resp)
        if isinstance(rows, list) and rows:
            return UUID(str(rows[0]["scam_id"]))
    except Exception as exc:  # logging a scam must never fail the scan
        log.warning("[Aegis] could not persist scam row: %s", exc)
    return None


@app.post(
    "/scan-scam",
    tags=["aegis"],
    summary="Scan a screenshot for scams (Aegis agent)",
    response_model=AegisScanResponse,
    response_description="Aegis scam-analysis result.",
    operation_id="scanScam",
    responses={
        200: {"description": "Scan completed.", "model": AegisScanResponse},
        400: {"description": "Missing or unreadable image."},
        502: {"description": "Aegis pipeline failed."},
    },
)
async def scan_scam(
    image: UploadFile = File(..., description="Screenshot of the suspicious chat / SMS / site."),
    reported_by: Optional[UUID] = Form(None, description="User submitting the scan (`profiles.user_id`)."),
    webpage_id: Optional[UUID] = Form(None, description="Associated flagged webpage, if any."),
) -> AegisScanResponse:
    """
    Run the **Aegis** scam-detection pipeline on an uploaded screenshot:
    OCR → data processing → LLM classification → (scam-only) Pinecone write →
    image deletion. When the verdict is a scam and the database is configured,
    the result is also logged to the `scams` table.
    """
    import tempfile

    # Aegis pulls in torch / docling — import lazily so the API still boots
    # on machines that only need the Veritas / Optimus routes.
    try:
        from aegis_agent import scan_image
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Aegis is unavailable: {exc}")

    suffix = os.path.splitext(image.filename or "")[1] or ".png"
    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(await image.read())
            tmp_path = tmp.name

        try:
            result = scan_image(tmp_path)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=f"Aegis scan failed: {exc}")
    finally:
        # Aegis deletes the file itself, but clean up if it bailed early.
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    analysis = result.get("scam_analysis")
    scam_id: Optional[UUID] = None
    if analysis and analysis.get("is_scam"):
        scam_id = _persist_aegis_scam(
            analysis, reported_by=reported_by, webpage_id=webpage_id
        )

    return AegisScanResponse(
        scan_id=result.get("scan_id"),
        image_hash=result.get("image_hash"),
        message_count=int(result.get("message_count") or 0),
        image_deleted=result.get("image_deleted"),
        pinecone_upserted=result.get("pinecone_upserted"),
        scam_analysis=analysis,
        scam_id=scam_id,
        errors=result.get("errors") or [],
    )


# ──────────────────────────────────────────────────────────────────────────────
# Learn Hut — Optimus agent routes
# ──────────────────────────────────────────────────────────────────────────────

import json as _json
from pathlib import Path as _Path

_OPTIMUS_CACHE = _Path(__file__).with_name("briefing_cache.json")
_TOPICS_CACHE = _Path(__file__).with_name("topics_cache.json")


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"] = Field(..., description="Who said it.")
    content: str = Field(..., description="The message text.")


class LearnChatRequest(BaseModel):
    message: str = Field(..., min_length=1, description="The villager's question.")
    history: List[ChatTurn] = Field(
        default_factory=list,
        description="Prior turns so the chat keeps context.",
    )
    topic: str = Field("", description="Optional Learn-Hut topic the villager came from.")


def _load_briefing_cache() -> Optional[Dict[str, Any]]:
    """Return today's cached briefing if present, else None."""
    if not _OPTIMUS_CACHE.exists():
        return None
    try:
        cached = _json.loads(_OPTIMUS_CACHE.read_text())
    except Exception:
        return None
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return cached if cached.get("date") == today else None


def _load_topics_cache() -> Optional[Dict[str, Any]]:
    """Return today's cached topic library if present, else None."""
    if not _TOPICS_CACHE.exists():
        return None
    try:
        cached = _json.loads(_TOPICS_CACHE.read_text())
    except Exception:
        return None
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return cached if cached.get("date") == today else None


@app.get(
    "/learn/briefing",
    tags=["learn"],
    summary="Daily scam overview",
    response_model=DailyBriefing,
    response_description="Optimus's grounded daily village scam overview.",
    operation_id="learnBriefing",
    responses=COMMON_ERROR_RESPONSES,
)
def learn_briefing(refresh: bool = Query(False, description="Bypass the daily cache and regenerate.")) -> DailyBriefing:
    """
    Return today's Learn-Hut overview. Cached once per day on disk so repeated
    page opens are instant and don't re-hit the LLM; pass `refresh=true` to force
    a fresh run.
    """
    if not refresh:
        cached = _load_briefing_cache()
        if cached:
            return DailyBriefing.model_validate(cached)

    result = run_daily_overview()
    if not result or result.get("status") == "NO_BRIEFING":
        raise HTTPException(status_code=502, detail="Optimus returned no briefing.")

    try:
        _OPTIMUS_CACHE.write_text(_json.dumps(result, indent=2))
    except Exception:
        pass  # caching is best-effort
    return DailyBriefing.model_validate(result)


@app.post(
    "/learn/chat",
    tags=["learn"],
    summary="Chat with Optimus about current scams",
    response_model=ChatReply,
    response_description="A grounded conversational reply.",
    operation_id="learnChat",
    responses=COMMON_ERROR_RESPONSES,
)
def learn_chat(body: LearnChatRequest) -> ChatReply:
    """Ask Optimus about scams circulating now. Pass `history` to keep context."""
    history = [t.model_dump() for t in body.history]
    result = chat_with_optimus(body.message, history, body.topic)
    if not result or result.get("status") == "NO_REPLY":
        raise HTTPException(status_code=502, detail="Optimus returned no reply.")
    return ChatReply.model_validate(result)


@app.get(
    "/learn/quiz",
    tags=["learn"],
    summary="One spot-the-scam question",
    response_model=QuizQuestion,
    response_description="A single, low-pressure multiple-choice question.",
    operation_id="learnQuiz",
    responses=COMMON_ERROR_RESPONSES,
)
def learn_quiz() -> QuizQuestion:
    """Return one gentle 'spot the scam' question to keep the Learn Hut engaging."""
    result = generate_quiz()
    if not result or result.get("status") == "NO_QUIZ":
        raise HTTPException(status_code=502, detail="Optimus returned no quiz.")
    return QuizQuestion.model_validate(result)


@app.get(
    "/learn/topics",
    tags=["learn"],
    summary="Topic library grounded in live scam data",
    response_model=TopicSet,
    response_description="Today's Learn-Hut lesson topics, based on what's circulating now.",
    operation_id="learnTopics",
    responses=COMMON_ERROR_RESPONSES,
)
def learn_topics(refresh: bool = Query(False, description="Bypass the daily cache and regenerate.")) -> TopicSet:
    """
    Return today's Learn-Hut topic library — lessons grounded in live scam data
    (logged cases, news, advisories) rather than static mock content. Cached
    once per day; pass `refresh=true` to force a fresh run.
    """
    if not refresh:
        cached = _load_topics_cache()
        if cached:
            return TopicSet.model_validate(cached)

    result = generate_topics()
    if not result or not result.get("topics"):
        raise HTTPException(status_code=502, detail="Optimus returned no topics.")

    try:
        _TOPICS_CACHE.write_text(_json.dumps(result, indent=2))
    except Exception:
        pass  # caching is best-effort
    return TopicSet.model_validate(result)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
