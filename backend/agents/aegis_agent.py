"""
Aegis Scam Detection Agent — LangGraph Pipeline
================================================
Scans screenshots of messages for potential scams.

Graph topology
──────────────
  api_gateway → docling_ocr → data_processor → llm_node
                                                    │
                                             output_parser
                                                    │
                                          vector_conversion
                                                    │
                                           pinecone_writer
                                                    │
                                          image_deletion → END

Nodes
─────
  api_gateway        : receive image path, generate SHA-256 hash, validate file
  docling_ocr        : DocLing OCR — raw text extraction + structural block grouping
  data_processor     : structure OCR blocks into JSON list of messages
  llm_node           : llama-3.3-70b — detect scam type, extract indicators,
                       output is_scam + scam_type + indicators + summary_reasoning
  output_parser      : Pydantic schema validation on scam analysis JSON
  vector_conversion  : SentenceTransformers — embed scam indicators (scams only)
  pinecone_writer    : upsert scam context + embeddings into Pinecone (scams only)
  image_deletion     : delete the uploaded image file after processing
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
import textwrap
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from groq import Groq
from pydantic import BaseModel, Field, ValidationError
from embeddings import EMBEDDING_DIM, EMBEDDING_MODEL, embed_texts

# LangGraph
from langgraph.graph import END, START, StateGraph

load_dotenv()
from hf_env import apply_hf_token

apply_hf_token()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("aegis")

# ══════════════════════════════════════════════════════════════════════════════
# Configuration
# ══════════════════════════════════════════════════════════════════════════════

GROQ_MODEL         = "llama-3.3-70b-versatile"
PINECONE_INDEX     = os.environ.get("PINECONE_INDEX_NAME", "aegis-scam-index")
PINECONE_NAMESPACE = "scam_cases"
PINECONE_CLOUD     = os.environ.get("PINECONE_CLOUD", "aws")
PINECONE_REGION    = os.environ.get("PINECONE_REGION", "us-east-1")
UPLOAD_DIR         = Path(os.environ.get("UPLOAD_DIR", "./uploads"))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Lazy singletons — loaded once on first use
_pinecone_index = None


def _ensure_pinecone_index(pc: Any) -> None:
    """Create the scam index on first use if it does not exist yet."""
    if pc.has_index(PINECONE_INDEX):
        return

    from pinecone import ServerlessSpec

    log.info(
        "[Init] Pinecone index '%s' not found — creating (dim=%d, cosine, %s/%s)…",
        PINECONE_INDEX,
        EMBEDDING_DIM,
        PINECONE_CLOUD,
        PINECONE_REGION,
    )
    pc.create_index(
        name=PINECONE_INDEX,
        dimension=EMBEDDING_DIM,
        metric="cosine",
        spec=ServerlessSpec(cloud=PINECONE_CLOUD, region=PINECONE_REGION),
    )
    log.info("[Init] Pinecone index '%s' created.", PINECONE_INDEX)


def get_pinecone_index():
    global _pinecone_index
    if _pinecone_index is None:
        try:
            from pinecone import Pinecone
        except ModuleNotFoundError as e:
            raise RuntimeError(
                "pinecone is not installed for this Python interpreter "
                f"({sys.executable}). Install it with:\n"
                f"  {sys.executable} -m pip install 'pinecone>=9.0.1'"
            ) from e
        api_key = os.environ.get("PINECONE_API_KEY", "")
        if not api_key:
            raise RuntimeError("PINECONE_API_KEY not set")
        pc = Pinecone(api_key=api_key)
        _ensure_pinecone_index(pc)
        _pinecone_index = pc.Index(PINECONE_INDEX)
        log.info("[Init] Pinecone index '%s' connected.", PINECONE_INDEX)
    return _pinecone_index


# ══════════════════════════════════════════════════════════════════════════════
# Pydantic Schemas
# ══════════════════════════════════════════════════════════════════════════════

class ScamIndicators(BaseModel):
    """Extracted scam indicators from the message content."""
    urls:             List[str] = Field(default_factory=list, description="Suspicious URLs found")
    phone_numbers:    List[str] = Field(default_factory=list, description="Phone numbers found")
    bank_accounts:    List[str] = Field(default_factory=list, description="Bank account numbers found")
    email_addresses:  List[str] = Field(default_factory=list, description="Email addresses found")
    crypto_addresses: List[str] = Field(default_factory=list, description="Cryptocurrency wallet addresses")
    monetary_amounts: List[str] = Field(default_factory=list, description="Monetary amounts mentioned")
    keywords:         List[str] = Field(default_factory=list, description="High-risk scam keywords")


class ScamAnalysis(BaseModel):
    """Full scam analysis result from the LLM, validated by output_parser."""
    is_scam:            bool
    confidence:         float          = Field(..., ge=0.0, le=1.0)
    scam_type:          str            = Field(
        ...,
        description=(
            "One of: PHISHING | JOB_SCAM | INVESTMENT_SCAM | LOVE_SCAM | "
            "IMPERSONATION_SCAM | LOTTERY_SCAM | LOAN_SCAM | "
            "DELIVERY_SCAM | MALWARE | NOT_SCAM | UNKNOWN"
        )
    )
    indicators:         ScamIndicators
    summary_reasoning:  str            = Field(..., description="Plain-English explanation of verdict")
    urgency_tactics:    bool           = Field(default=False, description="Does message use urgency/pressure tactics?")
    impersonation:      bool           = Field(default=False, description="Is someone impersonating a known entity?")
    red_flags:          List[str]      = Field(default_factory=list, description="Bullet-point red flags identified")


class MessageBlock(BaseModel):
    """A single parsed message block from the OCR output."""
    block_index: int
    block_type:  str   = "message"    # message | header | timestamp | ui_element
    speaker:     str   = "unknown"    # sender label if detectable
    text:        str


class RelevantImage(BaseModel):
    """
    An embedded picture pulled out of the screenshot and classified by the
    image-relevance node. `label` says what kind of image it is; `relevant`
    is the gate downstream code uses to decide whether to 'call' / display it.
    """
    index:        int
    label:        str   = "OTHER"   # BRAND_LOGO | PROFILE_PICTURE | QR_CODE | SCREENSHOT_CONTENT | OTHER
    relevant:     bool  = False
    reason:       str   = ""        # why it was kept / dropped
    caption:      str   = ""        # OCR caption text, if any
    bbox:         List[float] = Field(default_factory=list)   # [l, t, r, b] in page px
    area_frac:    float = 0.0       # fraction of the page this picture covers
    image_data_uri: str = ""        # base64 PNG crop, when DocLing exposes one


class AegisState(BaseModel):
    """Typed state passed between every node in the Aegis graph."""

    # ── Input ──────────────────────────────────────────────────────────────
    image_path:   str  = ""
    image_hash:   str  = ""
    scan_id:      str  = ""

    # ── OCR output ─────────────────────────────────────────────────────────
    raw_ocr_text:     str             = ""
    ocr_blocks:       List[Dict[str, Any]] = Field(default_factory=list)
    ocr_error:        str             = ""

    # ── Embedded pictures (logos / avatars / QR) ─────────────────────────────
    picture_regions:  List[Dict[str, Any]] = Field(default_factory=list)  # raw, pre-classification
    relevant_images:  List[RelevantImage]  = Field(default_factory=list)  # classified, relevant only

    # ── Data processor output ──────────────────────────────────────────────
    message_list:     List[Dict[str, Any]] = Field(default_factory=list)
    full_conversation: str            = ""

    # ── LLM raw response ───────────────────────────────────────────────────
    llm_raw_response: str             = ""

    # ── Parsed scam analysis ───────────────────────────────────────────────
    scam_analysis:    Optional[ScamAnalysis] = None

    # ── Vector embeddings ──────────────────────────────────────────────────
    embeddings:       List[List[float]] = Field(default_factory=list)
    embed_texts:      List[str]          = Field(default_factory=list)

    # ── Pinecone write result ──────────────────────────────────────────────
    pinecone_upserted: int            = 0

    # ── Final result ───────────────────────────────────────────────────────
    image_deleted:    bool            = False
    errors:           List[str]       = Field(default_factory=list)
    completed_at:     str             = ""

    class Config:
        arbitrary_types_allowed = True


# ══════════════════════════════════════════════════════════════════════════════
# Node 1 — API Gateway
# ══════════════════════════════════════════════════════════════════════════════

def api_gateway_node(state: AegisState) -> AegisState:
    """
    Validates the image file, generates a SHA-256 hash for deduplication,
    and assigns a unique scan_id for this processing run.
    """
    log.info("[APIGateway] Processing image: %s", state.image_path)

    image_path = Path(state.image_path)

    if not image_path.exists():
        state.errors.append(f"API_GATEWAY: File not found — {state.image_path}")
        log.error("[APIGateway] File not found: %s", state.image_path)
        return state

    # Validate file type
    valid_extensions = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".gif"}
    if image_path.suffix.lower() not in valid_extensions:
        state.errors.append(f"API_GATEWAY: Unsupported file type '{image_path.suffix}'")
        return state

    # Generate SHA-256 hash for deduplication
    sha256 = hashlib.sha256()
    with open(image_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha256.update(chunk)
    file_hash = sha256.hexdigest()

    state.image_hash = file_hash
    state.scan_id    = f"aegis-{uuid.uuid4().hex[:12]}"
    state.image_path = str(image_path.resolve())

    log.info("[APIGateway] ✓ scan_id=%s | hash=%s…", state.scan_id, file_hash[:16])
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 2 — DocLing OCR
# ══════════════════════════════════════════════════════════════════════════════

_docling_converter = None
_docling_assets_ready = False


def _aegis_ocr_mode() -> str:
    """
    OCR backend for screenshot scans.

    • vision  — macOS Vision (fast, default on Darwin)
    • docling — full DocLing PDF pipeline (slow; layout + table models)
    • auto    — vision on macOS, DocLing elsewhere
    """
    mode = os.environ.get("AEGIS_OCR", "auto").strip().lower()
    if mode == "auto" and sys.platform == "darwin":
        return "vision"
    return mode


def _ensure_hf_hub_online() -> None:
    """DocLing layout/OCR assets download from HuggingFace unless already cached."""
    os.environ.pop("HF_HUB_OFFLINE", None)
    os.environ.pop("TRANSFORMERS_OFFLINE", None)


def _prefetch_docling_assets() -> None:
    """Download DocLing pipeline weights once (no-op when already cached)."""
    global _docling_assets_ready
    if _docling_assets_ready:
        return

    _ensure_hf_hub_online()
    try:
        from docling.utils.model_downloader import download_models

        download_models(
            with_layout=True,
            with_tableformer=False,
            with_code_formula=False,
            with_picture_classifier=False,
            with_rapidocr=False,
            with_easyocr=False,
            progress=False,
        )
        _docling_assets_ready = True
        log.info("[DocLing] Pipeline models cached")
    except Exception as exc:
        log.warning("[DocLing] Model prefetch skipped (%s) — will retry on convert", exc)


def _vision_ocr(image_path: str) -> tuple[str, List[Dict[str, Any]]]:
    """Fast macOS Vision OCR — ~1s, no HuggingFace models."""
    from ocrmac.ocrmac import OCR

    results = OCR(image_path).recognize()
    lines: List[str] = []
    for text, _conf, _bbox in results:
        line = str(text).strip()
        if line and line != "---":
            lines.append(line)

    if not lines:
        raise RuntimeError("Vision OCR returned no text")

    blocks = [
        {
            "block_index": idx,
            "block_type": "message",
            "text": line,
            "level": 0,
            "item_type": "VisionOCR",
        }
        for idx, line in enumerate(lines)
    ]
    return "\n".join(lines), blocks


def _apply_vision_ocr(state: AegisState) -> bool:
    """Populate OCR fields from Vision; return True on success."""
    raw, blocks = _vision_ocr(state.image_path)
    state.ocr_blocks = blocks
    state.raw_ocr_text = raw
    log.info(
        "[VisionOCR] ✓ Extracted %d line(s). Total chars: %d",
        len(blocks),
        len(raw),
    )
    return True


def get_docling_converter():
    """Singleton DocLing converter — only used when AEGIS_OCR=docling."""
    global _docling_converter
    if _docling_converter is not None:
        return _docling_converter

    _ensure_hf_hub_online()
    if os.environ.get("AEGIS_PREFETCH_DOCLING", "0").strip().lower() in ("1", "true", "yes"):
        _prefetch_docling_assets()

    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.datamodel.accelerator_options import AcceleratorOptions, AcceleratorDevice

    num_threads = max(1, int(os.environ.get("DOCLING_NUM_THREADS", "4")))
    cpu_accelerator = AcceleratorOptions(
        num_threads=num_threads,
        device=AcceleratorDevice.CPU,
    )
    pipeline_options = PdfPipelineOptions(
        accelerator_options=cpu_accelerator,
        do_table_structure=False,
        do_picture_classification=False,
        do_picture_description=False,
        do_code_enrichment=False,
        do_formula_enrichment=False,
    )
    try:
        pipeline_options.generate_picture_images = True
        pipeline_options.images_scale = 2.0
    except Exception:
        pass

    _docling_converter = DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options),
            InputFormat.IMAGE: PdfFormatOption(pipeline_options=pipeline_options),
        }
    )
    log.info("[DocLing] Converter ready (threads=%d)", num_threads)
    return _docling_converter


def docling_ocr_node(state: AegisState) -> AegisState:
    """
    Extract text from a screenshot.

    Default on macOS: Vision OCR (~1s). DocLing is opt-in via AEGIS_OCR=docling.
    """
    if state.errors:
        return state  # abort if upstream failed

    ocr_mode = _aegis_ocr_mode()
    log.info("[OCR] Running %s on: %s", ocr_mode, state.image_path)

    if ocr_mode == "vision":
        try:
            _apply_vision_ocr(state)
            return state
        except Exception as exc:
            err = f"VISION_OCR: {type(exc).__name__}: {exc}"
            state.errors.append(err)
            state.ocr_error = str(exc)
            log.error("[VisionOCR] ✗ %s", err)
            return state

    # Force PyTorch fallback environment variable inside the node execution context
    os.environ["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"

    try:
        result = get_docling_converter().convert(state.image_path)
        doc = result.document

        # ── Extract structural blocks ──────────────────────────────
        blocks: List[Dict[str, Any]] = []
        raw_lines: List[str] = []
        block_idx = 0

        # Iterate through document items in reading order
        for item, level in doc.iterate_items():
            item_type = type(item).__name__

            text = ""
            if hasattr(item, "text") and item.text:
                text = item.text.strip()
            elif hasattr(item, "caption_text"):
                # docling_core >=2.x: caption_text(doc) -> str
                text = item.caption_text(doc).strip()

            # If we still don't have text, skip processing this block
            if not text or not text.strip():
                continue

            # Map DocLing item types to our block types
            block_type_map = {
                "TextItem": "message",
                "SectionHeaderItem": "header",
                "ListItem": "message",
                "TableItem": "table",
                "PictureItem": "image_caption",
            }
            block_type = block_type_map.get(item_type, "message")

            block = {
                "block_index": block_idx,
                "block_type": block_type,
                "text": text.strip(),
                "level": level,
                "item_type": item_type,
            }
            blocks.append(block)
            raw_lines.append(text.strip())
            block_idx += 1

        # Fallback: if DocLing produced no blocks, export full markdown from the root doc
        if not blocks:
            md_text = doc.export_to_markdown()
            if md_text.strip():
                blocks = [{
                    "block_index": 0,
                    "block_type": "message",
                    "text": md_text.strip(),
                    "level": 0,
                    "item_type": "FullDocument",
                }]
                raw_lines = [md_text.strip()]

        state.ocr_blocks = blocks
        state.raw_ocr_text = "\n".join(raw_lines)

        # ── Collect embedded picture regions (logos / avatars / QR / etc.) ──
        # Fully guarded: a failure here must never break a working text scan,
        # so we swallow everything and just leave picture_regions empty.
        try:
            import base64 as _b64, io as _io
            page_w = page_h = 0.0
            try:
                pg = next(iter(doc.pages.values()))
                page_w = float(getattr(pg.size, "width", 0) or 0)
                page_h = float(getattr(pg.size, "height", 0) or 0)
            except Exception:
                pass

            regions: List[Dict[str, Any]] = []
            for pic_idx, pic in enumerate(getattr(doc, "pictures", []) or []):
                bbox: List[float] = []
                try:
                    prov = (pic.prov or [None])[0]
                    bb = prov.bbox
                    bbox = [float(bb.l), float(bb.t), float(bb.r), float(bb.b)]
                except Exception:
                    bbox = []

                caption = ""
                try:
                    caption = (pic.caption_text(doc) or "").strip()
                except Exception:
                    pass

                data_uri = ""
                try:
                    pil = pic.get_image(doc)        # None unless images were generated
                    if pil is not None:
                        buf = _io.BytesIO()
                        pil.save(buf, format="PNG")
                        data_uri = "data:image/png;base64," + _b64.b64encode(buf.getvalue()).decode()
                except Exception:
                    pass

                area_frac = 0.0
                if bbox and page_w and page_h:
                    w = abs(bbox[2] - bbox[0]); h = abs(bbox[3] - bbox[1])
                    area_frac = (w * h) / (page_w * page_h) if (page_w * page_h) else 0.0

                regions.append({
                    "index": pic_idx,
                    "bbox": bbox,
                    "caption": caption,
                    "area_frac": round(area_frac, 4),
                    "page_w": page_w,
                    "page_h": page_h,
                    "image_data_uri": data_uri,
                })
            state.picture_regions = regions
            if regions:
                log.info("[DocLingOCR] ✓ Captured %d embedded picture region(s).", len(regions))
        except Exception as e:
            log.debug("[DocLingOCR] picture capture skipped: %s", e)

        log.info("[DocLingOCR] ✓ Extracted %d block(s). Total chars: %d",
                 len(blocks), len(state.raw_ocr_text))

    except Exception as e:
        if sys.platform == "darwin" and ocr_mode != "docling":
            log.warning("[DocLingOCR] DocLing failed (%s) — trying Vision fallback", e)
            try:
                _apply_vision_ocr(state)
                return state
            except Exception as fb_exc:
                log.error("[DocLingOCR] Vision fallback also failed: %s", fb_exc)
        err = f"DOCLING_OCR: {type(e).__name__}: {e}"
        state.errors.append(err)
        state.ocr_error = str(e)
        log.error("[DocLingOCR] ✗ %s", err)

    return state

# ══════════════════════════════════════════════════════════════════════════════
# Node 3 — Data Processor
# ══════════════════════════════════════════════════════════════════════════════

# Patterns that suggest a line is a speaker label / timestamp rather than content
_TIMESTAMP_RE  = re.compile(r"^\d{1,2}[:/]\d{2}(\s*[AaPp][Mm])?$|^\w{3},?\s+\d{1,2}\s+\w{3}")
_SPEAKER_RE    = re.compile(r"^([A-Za-z0-9 _\-]{1,40}):$")   # "John Doe:"
_SYSTEM_UI_RE  = re.compile(r"^(delivered|read|seen|typing\.\.\.|online|last seen)", re.I)


def _classify_block(text: str) -> str:
    """Heuristically classify a text block as message/timestamp/speaker/ui."""
    if _TIMESTAMP_RE.match(text.strip()):
        return "timestamp"
    if _SPEAKER_RE.match(text.strip()):
        return "speaker_label"
    if _SYSTEM_UI_RE.match(text.strip()):
        return "ui_element"
    return "message"


def data_processor_node(state: AegisState) -> AegisState:
    """
    Structures raw OCR blocks into a clean JSON list of message objects.
    Associates each message with a speaker label (if detectable),
    strips UI chrome, and builds a single conversation string for the LLM.
    """
    if state.errors:
        return state

    log.info("[DataProcessor] Structuring %d OCR block(s)…", len(state.ocr_blocks))

    message_list: List[Dict[str, Any]] = []
    current_speaker = "unknown"
    msg_idx = 0

    for block in state.ocr_blocks:
        text       = block.get("text", "").strip()
        block_type = block.get("block_type", "message")

        if not text:
            continue

        classified = _classify_block(text)

        if classified == "speaker_label":
            current_speaker = text.rstrip(":").strip()
            continue

        if classified in ("timestamp", "ui_element"):
            continue

        # It's a message — wrap in our schema
        msg = {
            "index":   msg_idx,
            "speaker": current_speaker,
            "text":    text,
            "type":    block_type,
        }
        message_list.append(msg)
        msg_idx += 1

    # If no messages were extracted but we have raw OCR, treat as single blob
    if not message_list and state.raw_ocr_text.strip():
        message_list = [{
            "index":   0,
            "speaker": "unknown",
            "text":    state.raw_ocr_text.strip(),
            "type":    "message",
        }]

    # Build a readable conversation string for the LLM
    conv_lines = []
    for msg in message_list:
        speaker = msg["speaker"] if msg["speaker"] != "unknown" else "Sender"
        conv_lines.append(f"{speaker}: {msg['text']}")

    state.message_list       = message_list
    state.full_conversation  = "\n".join(conv_lines)

    log.info("[DataProcessor] ✓ %d message(s) structured.", len(message_list))
    log.debug("[DataProcessor] Conversation:\n%s", state.full_conversation[:500])

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 3.5 — Image Relevance
# ══════════════════════════════════════════════════════════════════════════════

# Caption keywords that hard-pin a picture to a label regardless of geometry.
_LABEL_KEYWORDS = [
    ("BRAND_LOGO",      ("logo", "brandmark", "wordmark")),
    ("PROFILE_PICTURE", ("avatar", "profile", "headshot", "selfie", "display picture")),
    ("QR_CODE",         ("qr", "qr code", "scan to pay", "paynow")),
]

# Which labels are worth keeping ("relevant") vs background chrome.
_RELEVANT_LABELS = {"BRAND_LOGO", "PROFILE_PICTURE", "QR_CODE", "SCREENSHOT_CONTENT"}


def _classify_picture(region: Dict[str, Any]) -> RelevantImage:
    """
    Decide what an embedded picture is and whether it matters to scam analysis.

    Vision models are out of scope here (Groq llama is text-only), so this is a
    geometry + caption heuristic: brand logos sit small near the top, profile
    pictures are small and square near a sender, QR codes are mid-size squares,
    big pictures are shared content, and tiny slivers are decoration. Caption
    keywords, when DocLing supplies them, override the geometry guess.
    """
    caption = (region.get("caption") or "").lower()
    bbox    = region.get("bbox") or []
    area    = float(region.get("area_frac") or 0.0)
    page_w  = float(region.get("page_w") or 0.0)
    page_h  = float(region.get("page_h") or 0.0)

    label = ""
    reason = ""

    # 1) Caption keyword override
    for lbl, words in _LABEL_KEYWORDS:
        if any(w in caption for w in words):
            label, reason = lbl, f"caption mentions '{caption[:40]}'"
            break

    # 2) Geometry heuristic
    if not label and bbox and page_w and page_h:
        w = abs(bbox[2] - bbox[0]); h = abs(bbox[3] - bbox[1])
        aspect = (w / h) if h else 1.0
        cx = ((bbox[0] + bbox[2]) / 2) / page_w
        cy = ((bbox[1] + bbox[3]) / 2) / page_h
        squarish = 0.7 <= aspect <= 1.4

        if area < 0.004:
            label, reason = "OTHER", "too small to carry meaning (decoration / icon sliver)"
        elif squarish and 0.02 <= area <= 0.22:
            label, reason = "QR_CODE", "mid-size square block — typical QR / PayNow code"
        elif squarish and area < 0.03 and (cx < 0.25 or cy < 0.22):
            label, reason = "PROFILE_PICTURE", "small square near a sender — looks like an avatar"
        elif cy < 0.18 and area < 0.08:
            label, reason = "BRAND_LOGO", "small picture in the header band — looks like a logo"
        elif area >= 0.08:
            label, reason = "SCREENSHOT_CONTENT", "large embedded image — shared/forwarded content"
        else:
            label, reason = "OTHER", "no logo/avatar/QR signature matched"

    # 3) Caption-only fallback (no geometry available)
    if not label:
        label = "OTHER"
        reason = "no bounding box available; caption gave no strong signal"

    return RelevantImage(
        index=int(region.get("index", 0)),
        label=label,
        relevant=label in _RELEVANT_LABELS,
        reason=reason,
        caption=region.get("caption", ""),
        bbox=bbox,
        area_frac=area,
        image_data_uri=region.get("image_data_uri", ""),
    )


def image_relevance_node(state: AegisState) -> AegisState:
    """
    Classifies every embedded picture DocLing pulled out of the screenshot into
    a label (brand logo, profile picture, QR code, shared content, or other),
    keeps the relevant ones, and 'calls' them into the conversation context so
    the scam LLM weighs them — e.g. an impersonated brand logo or a PayNow QR.
    """
    if state.errors:
        return state

    regions = state.picture_regions or []
    if not regions:
        log.info("[ImageRelevance] No embedded pictures to classify.")
        return state

    classified = [_classify_picture(r) for r in regions]
    relevant = [c for c in classified if c.relevant]
    state.relevant_images = relevant

    log.info("[ImageRelevance] ✓ %d picture(s) → %d relevant (%s)",
             len(classified), len(relevant),
             ", ".join(c.label for c in relevant) or "none")

    # Fold the relevant images into the LLM's view of the message.
    if relevant:
        notes = []
        for c in relevant:
            human = c.label.replace("_", " ").lower()
            cap = f" — '{c.caption}'" if c.caption else ""
            notes.append(f"[embedded image: {human}{cap}]")
        addendum = (
            "\n\n[VISUAL CONTEXT — images detected in the screenshot]\n"
            + "\n".join(notes)
            + "\nWeigh impersonated brand logos, unexpected QR / PayNow codes, and "
              "mismatched profile pictures as scam signals where appropriate."
        )
        state.full_conversation = (state.full_conversation or "").rstrip() + addendum

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 4 — LLM Node  (llama-3.3-70b via Groq)
# ══════════════════════════════════════════════════════════════════════════════

SCAM_DETECTION_SYSTEM = textwrap.dedent("""
    You are Aegis, an expert scam detection engine trained on Singapore ACRA,
    SPF, and MAS fraud intelligence. Your job is to analyse message conversation
    transcripts and determine whether they represent a scam attempt.

    You must respond with a single valid JSON object — NO markdown, NO
    explanation outside the JSON, NO code fences.

    JSON schema (follow exactly):
    {
      "is_scam": <true|false>,
      "confidence": <float 0.0-1.0>,
      "scam_type": "<one of: PHISHING|JOB_SCAM|INVESTMENT_SCAM|LOVE_SCAM|IMPERSONATION_SCAM|LOTTERY_SCAM|LOAN_SCAM|DELIVERY_SCAM|MALWARE|NOT_SCAM|UNKNOWN>",
      "indicators": {
        "urls": ["<url>"],
        "phone_numbers": ["<phone>"],
        "bank_accounts": ["<account>"],
        "email_addresses": ["<email>"],
        "crypto_addresses": ["<address>"],
        "monetary_amounts": ["<amount>"],
        "keywords": ["<keyword>"]
      },
      "summary_reasoning": "<2-4 sentence plain English explanation>",
      "urgency_tactics": <true|false>,
      "impersonation": <true|false>,
      "red_flags": ["<flag 1>", "<flag 2>"]
    }

    Scam classification guide:
    - PHISHING           : fake login pages, credential harvesting links
    - JOB_SCAM           : too-good-to-be-true job offers, mule recruitment
    - INVESTMENT_SCAM    : fake returns, crypto pump-and-dump, Ponzi
    - LOVE_SCAM          : romance-based manipulation, overseas partner
    - IMPERSONATION_SCAM : pretends to be bank, police, government, courier
    - LOTTERY_SCAM       : fake prize winnings, advanced fee fraud
    - LOAN_SCAM          : unlicensed moneylenders, upfront fee loans
    - DELIVERY_SCAM      : fake parcel/customs fee notifications
    - MALWARE            : links leading to malicious app/APK installation
    - NOT_SCAM           : legitimate conversation — no scam indicators
    - UNKNOWN            : insufficient information to classify

    Red flag patterns to look for:
    - Urgency language: "act now", "limited time", "account suspended"
    - Requests for OTP, passwords, personal data
    - Suspicious shortened URLs (bit.ly, tinyurl, etc.)
    - Requests to install third-party APKs
    - Offers that seem too good to be true
    - Pressure to keep secret from family / bank
    - Requests to transfer money to unfamiliar accounts
    - Poor grammar inconsistent with claimed identity
    - Singapore-specific: impersonating SPF, IRAS, CPF, MOH, banks (DBS, OCBC, UOB)
""").strip()


def llm_node(state: AegisState) -> AegisState:
    """
    Sends the structured conversation to llama-3.3-70b via Groq.
    Instructs the model to output a strict JSON scam analysis object.
    """
    if state.errors:
        return state

    log.info("[LLMNode] Analysing conversation (%d chars)…", len(state.full_conversation))

    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key:
        state.errors.append("LLM_NODE: GROQ_API_KEY not set.")
        return state

    if not state.full_conversation.strip():
        state.errors.append("LLM_NODE: No conversation text to analyse.")
        return state

    from agent_runtime import get_groq_client

    client = get_groq_client()

    user_message = textwrap.dedent(f"""
        Analyse the following message conversation transcript for scam indicators.
        Return ONLY a JSON object matching the schema — no other text.

        CONVERSATION TRANSCRIPT:
        ---
        {state.full_conversation}
        ---

        METADATA:
        - Scan ID: {state.scan_id}
        - Message count: {len(state.message_list)}
        - Source: Screenshot OCR
    """).strip()

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": SCAM_DETECTION_SYSTEM},
                {"role": "user",   "content": user_message},
            ],
            temperature=0.0,
            max_tokens=1500,
            response_format={"type": "json_object"},
        )
        state.llm_raw_response = response.choices[0].message.content
        log.info("[LLMNode] ✓ LLM response received (%d chars).",
                 len(state.llm_raw_response))
    except Exception as e:
        state.errors.append(f"LLM_NODE: {type(e).__name__}: {e}")
        log.error("[LLMNode] ✗ %s", e)

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 5 — Output Parser  (Pydantic validation)
# ══════════════════════════════════════════════════════════════════════════════

def output_parser_node(state: AegisState) -> AegisState:
    """
    Parses the LLM JSON response and validates it against the ScamAnalysis
    Pydantic model. Coerces recoverable errors; flags unrecoverable ones.
    """
    if state.errors:
        return state

    log.info("[OutputParser] Validating scam analysis JSON…")

    raw = state.llm_raw_response.strip()

    # Strip accidental markdown fences if present despite json_object mode
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$",           "", raw)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        state.errors.append(f"OUTPUT_PARSER: JSON decode failed — {e}")
        log.error("[OutputParser] ✗ JSON decode error: %s", e)
        return state

    # ── Coerce common LLM quirks before Pydantic sees them ────────
    # Ensure indicators sub-dict exists
    if "indicators" not in data:
        data["indicators"] = {}

    # Normalise scam_type to uppercase
    if "scam_type" in data:
        data["scam_type"] = str(data["scam_type"]).upper().replace(" ", "_")

    valid_scam_types = {
        "PHISHING", "JOB_SCAM", "INVESTMENT_SCAM", "LOVE_SCAM",
        "IMPERSONATION_SCAM", "LOTTERY_SCAM", "LOAN_SCAM",
        "DELIVERY_SCAM", "MALWARE", "NOT_SCAM", "UNKNOWN",
    }
    if data.get("scam_type") not in valid_scam_types:
        data["scam_type"] = "UNKNOWN"

    # Clamp confidence
    try:
        data["confidence"] = max(0.0, min(1.0, float(data.get("confidence", 0.5))))
    except (TypeError, ValueError):
        data["confidence"] = 0.5

    try:
        analysis = ScamAnalysis(**data)
        state.scam_analysis = analysis
        log.info("[OutputParser] ✓ is_scam=%s | type=%s | confidence=%.2f | flags=%d",
                 analysis.is_scam, analysis.scam_type,
                 analysis.confidence, len(analysis.red_flags))
    except ValidationError as ve:
        state.errors.append(f"OUTPUT_PARSER: Pydantic validation failed — {ve}")
        log.error("[OutputParser] ✗ Pydantic error: %s", ve)

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 6 — Vector Conversion
# ══════════════════════════════════════════════════════════════════════════════

def _build_embed_texts(analysis: ScamAnalysis, scan_id: str,
                       conversation: str) -> List[str]:
    """
    Constructs the list of text strings to embed.  We embed:
      1. A rich summary string combining scam type + red flags + indicators
      2. The full conversation text (truncated)
      3. Each extracted indicator on its own (for precise similarity lookup)
    """
    texts: List[str] = []

    # 1. Summary embedding — captures the semantic scam fingerprint
    indicator_parts = []
    ind = analysis.indicators
    if ind.urls:             indicator_parts.append("URLs: " + " ".join(ind.urls))
    if ind.phone_numbers:    indicator_parts.append("phones: " + " ".join(ind.phone_numbers))
    if ind.bank_accounts:    indicator_parts.append("accounts: " + " ".join(ind.bank_accounts))
    if ind.email_addresses:  indicator_parts.append("emails: " + " ".join(ind.email_addresses))
    if ind.crypto_addresses: indicator_parts.append("crypto: " + " ".join(ind.crypto_addresses))
    if ind.monetary_amounts: indicator_parts.append("amounts: " + " ".join(ind.monetary_amounts))
    if ind.keywords:         indicator_parts.append("keywords: " + " ".join(ind.keywords))

    summary = (
        f"[{analysis.scam_type}] is_scam={analysis.is_scam} "
        f"confidence={analysis.confidence:.2f}. "
        f"{analysis.summary_reasoning} "
        f"Red flags: {'; '.join(analysis.red_flags)}. "
        + " | ".join(indicator_parts)
    )
    texts.append(summary)

    # 2. Conversation text (truncated to 1000 chars for embedding window)
    if conversation.strip():
        texts.append(conversation[:1000])

    # 3. Individual indicators as atomic lookups
    all_indicators = (
        ind.urls + ind.phone_numbers + ind.bank_accounts +
        ind.email_addresses + ind.crypto_addresses + ind.keywords
    )
    for item in all_indicators:
        if item.strip():
            texts.append(item.strip())

    return texts


def vector_conversion_node(state: AegisState) -> AegisState:
    """
    Converts scam indicators + conversation context into dense vector
    embeddings using SentenceTransformers (all-MiniLM-L6-v2, 384 dims).
    Skipped when the scan is not classified as a scam.
    """
    if state.errors or state.scam_analysis is None:
        return state

    if not state.scam_analysis.is_scam:
        log.info("[VectorConversion] Skipping — not classified as scam.")
        return state

    log.info("[VectorConversion] Generating embeddings…")

    try:
        texts      = _build_embed_texts(
            state.scam_analysis, state.scan_id, state.full_conversation
        )
        embeddings = embed_texts(texts, normalize=True)

        state.embed_texts  = texts
        state.embeddings   = embeddings

        log.info("[VectorConversion] ✓ %d embedding(s) generated (dim=%d).",
                 len(embeddings), len(embeddings[0]) if embeddings else 0)

    except Exception as e:
        state.errors.append(f"VECTOR_CONVERSION: {type(e).__name__}: {e}")
        log.error("[VectorConversion] ✗ %s", e)

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 7 — Pinecone Writer
# ══════════════════════════════════════════════════════════════════════════════

def pinecone_writer_node(state: AegisState) -> AegisState:
    """
    Upserts scam embeddings + rich metadata into Pinecone when is_scam is true.

    Each vector ID is:  <scan_id>-<embed_index>
    Metadata stored per vector:
      - scan_id, image_hash, is_scam, scam_type, confidence
      - summary_reasoning, red_flags (serialised)
      - all extracted indicators
      - timestamp
    """
    if state.errors or state.scam_analysis is None:
        return state

    if not state.scam_analysis.is_scam:
        log.info("[PineconeWriter] Skipping — not classified as scam.")
        return state

    if not state.embeddings:
        log.info("[PineconeWriter] Skipping — no embeddings to write.")
        return state

    log.info("[PineconeWriter] Upserting %d vector(s) to Pinecone…", len(state.embeddings))

    try:
        index    = get_pinecone_index()
        analysis = state.scam_analysis
        now_iso  = datetime.now(timezone.utc).isoformat()

        # Build base metadata dict (shared across all vectors for this scan)
        base_meta = {
            "scan_id":          state.scan_id,
            "image_hash":       state.image_hash,
            "is_scam":          analysis.is_scam,
            "scam_type":        analysis.scam_type,
            "confidence":       float(analysis.confidence),
            "urgency_tactics":  analysis.urgency_tactics,
            "impersonation":    analysis.impersonation,
            "summary_reasoning": analysis.summary_reasoning[:500],
            "red_flags":        json.dumps(analysis.red_flags),
            "urls":             json.dumps(analysis.indicators.urls),
            "phone_numbers":    json.dumps(analysis.indicators.phone_numbers),
            "bank_accounts":    json.dumps(analysis.indicators.bank_accounts),
            "email_addresses":  json.dumps(analysis.indicators.email_addresses),
            "monetary_amounts": json.dumps(analysis.indicators.monetary_amounts),
            "keywords":         json.dumps(analysis.indicators.keywords),
            "scanned_at":       now_iso,
        }

        # Build upsert vectors
        vectors = []
        for i, (embedding, text) in enumerate(
            zip(state.embeddings, state.embed_texts)
        ):
            vector_id = f"{state.scan_id}-{i}"
            meta = {
                **base_meta,
                "embed_index":  i,
                "embed_text":   text[:300],   # Pinecone metadata value limit
            }
            vectors.append({
                "id":       vector_id,
                "values":   embedding,
                "metadata": meta,
            })

        # Upsert in batches of 100
        batch_size = 100
        upserted   = 0
        for batch_start in range(0, len(vectors), batch_size):
            batch = vectors[batch_start : batch_start + batch_size]
            index.upsert(vectors=batch, namespace=PINECONE_NAMESPACE)
            upserted += len(batch)

        state.pinecone_upserted = upserted
        log.info("[PineconeWriter] ✓ %d vector(s) upserted to namespace '%s'.",
                 upserted, PINECONE_NAMESPACE)

    except Exception as e:
        state.errors.append(f"PINECONE_WRITER: {type(e).__name__}: {e}")
        log.error("[PineconeWriter] ✗ %s", e)

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Node 8 — Image Deletion
# ══════════════════════════════════════════════════════════════════════════════

def image_deletion_node(state: AegisState) -> AegisState:
    """
    Deletes the uploaded image file after all processing is complete.
    Mirrors the behaviour of calling DELETE /delete-image in an API context.
    Always attempts deletion regardless of upstream errors, to avoid
    leaving sensitive screenshots on disk.
    """
    log.info("[ImageDeletion] Deleting image: %s", state.image_path)
    state.completed_at = datetime.now(timezone.utc).isoformat()

    image_path = Path(state.image_path)
    if image_path.exists():
        try:
            image_path.unlink()
            state.image_deleted = True
            log.info("[ImageDeletion] ✓ Image deleted: %s", state.image_path)
        except Exception as e:
            state.errors.append(f"IMAGE_DELETION: {type(e).__name__}: {e}")
            log.error("[ImageDeletion] ✗ Could not delete image: %s", e)
    else:
        log.warning("[ImageDeletion] Image not found at path — may already be deleted.")
        state.image_deleted = True   # treat as deleted

    return state


# ══════════════════════════════════════════════════════════════════════════════
# Build the LangGraph
# ══════════════════════════════════════════════════════════════════════════════

_aegis_graph = None


def build_aegis_graph() -> Any:
    """
    Compiles the full Aegis scam detection graph.

    All nodes use the FactCheckState Pydantic model natively —
    no dict-wrapping needed since StateGraph(AegisState) handles it.
    """
    global _aegis_graph
    if _aegis_graph is not None:
        return _aegis_graph

    from agent_runtime import should_print_graph

    builder = StateGraph(AegisState)

    builder.add_node("api_gateway",       api_gateway_node)
    builder.add_node("docling_ocr",       docling_ocr_node)
    builder.add_node("data_processor",    data_processor_node)
    builder.add_node("image_relevance",   image_relevance_node)
    builder.add_node("llm_node",          llm_node)
    builder.add_node("output_parser",     output_parser_node)
    builder.add_node("vector_conversion", vector_conversion_node)
    builder.add_node("pinecone_writer",   pinecone_writer_node)
    builder.add_node("image_deletion",    image_deletion_node)

    builder.add_edge(START,               "api_gateway")
    builder.add_edge("api_gateway",       "docling_ocr")
    builder.add_edge("docling_ocr",       "data_processor")
    builder.add_edge("data_processor",    "image_relevance")
    builder.add_edge("image_relevance",   "llm_node")
    builder.add_edge("llm_node",          "output_parser")
    builder.add_edge("output_parser",     "vector_conversion")
    builder.add_edge("vector_conversion", "pinecone_writer")
    builder.add_edge("pinecone_writer",   "image_deletion")
    builder.add_edge("image_deletion",    END)

    graph = builder.compile()

    if should_print_graph():
        try:
            print("\n" + "="*20 + " AEGIS GRAPH " + "="*22)
            print(graph.get_graph().draw_mermaid())
            print("="*55 + "\n")
        except Exception:
            pass

    _aegis_graph = graph
    return _aegis_graph


def get_aegis_graph() -> Any:
    return build_aegis_graph()


# ══════════════════════════════════════════════════════════════════════════════
# ⑫ Public API
# ══════════════════════════════════════════════════════════════════════════════

def _pack_scan_result(state: AegisState) -> Dict[str, Any]:
    """Serialise final AegisState into the public scan result dict."""
    analysis = state.scam_analysis
    return {
        "scan_id":           state.scan_id,
        "image_hash":        state.image_hash,
        "image_deleted":     state.image_deleted,
        "completed_at":      state.completed_at,
        "pinecone_upserted": state.pinecone_upserted,
        "message_count":     len(state.message_list),
        "errors":            list(state.errors),
        "scam_analysis":     analysis.model_dump() if analysis else None,
    }


def _finalise_scan(state: AegisState) -> Dict[str, Any]:
    if not state.completed_at:
        state.completed_at = datetime.now(timezone.utc).isoformat()
    result = _pack_scan_result(state)
    if result["errors"]:
        log.warning("[Aegis] Pipeline completed with %d error(s): %s",
                    len(result["errors"]), result["errors"])
    return result


def scan_image(image_path: str) -> Dict[str, Any]:
    """
    Main entry point.  Pass the path to a screenshot image.
    Returns the full scan result as a dict.
    """
    graph         = build_aegis_graph()
    initial_state = AegisState(image_path=image_path)
    final_state   = graph.invoke(initial_state)

    if isinstance(final_state, dict):
        analysis = final_state.get("scam_analysis")
        errors   = final_state.get("errors", [])
        rel_imgs = final_state.get("relevant_images", []) or []
        result   = {
            "scan_id":           final_state.get("scan_id"),
            "image_hash":        final_state.get("image_hash"),
            "image_deleted":     final_state.get("image_deleted"),
            "completed_at":      final_state.get("completed_at"),
            "pinecone_upserted": final_state.get("pinecone_upserted"),
            "message_count":    len(final_state.get("message_list", [])),
            "errors":           errors,
            "scam_analysis":    analysis.model_dump() if analysis else None,
            "relevant_images":  [r.model_dump() if hasattr(r, "model_dump") else r for r in rel_imgs],
        }
    else:
        analysis = final_state.scam_analysis
        result = {
            "scan_id":          final_state.scan_id,
            "image_hash":       final_state.image_hash,
            "image_deleted":    final_state.image_deleted,
            "completed_at":     final_state.completed_at,
            "pinecone_upserted": final_state.pinecone_upserted,
            "message_count":    len(final_state.message_list),
            "errors":           final_state.errors,
            "scam_analysis":    analysis.model_dump() if analysis else None,
            "relevant_images":  [r.model_dump() for r in (final_state.relevant_images or [])],
        }

    if result["errors"]:
        log.warning("[Aegis] Pipeline completed with %d error(s): %s",
                    len(result["errors"]), result["errors"])
    return result


def scan_text(text: str, *, input_type: str = "message") -> Dict[str, Any]:
    """
    Analyse pasted URL or message text without OCR.
    Runs LLM classification and Pinecone upsert for confirmed scams.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return {
            "scan_id": None,
            "image_hash": "",
            "image_deleted": False,
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "pinecone_upserted": 0,
            "message_count": 0,
            "errors": ["No text provided for analysis."],
            "scam_analysis": None,
        }

    if input_type == "url":
        conversation = f"Suspicious link submitted for analysis:\n{cleaned}"
    else:
        conversation = cleaned

    state = AegisState(
        scan_id=f"aegis-{uuid.uuid4().hex[:12]}",
        full_conversation=conversation,
        message_list=[{"speaker": "user", "text": cleaned}],
    )

    for node in (llm_node, output_parser_node, vector_conversion_node, pinecone_writer_node):
        state = node(state)

    return _finalise_scan(state)


# ══════════════════════════════════════════════════════════════════════════════
# CLI entry point
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    for key in ["GROQ_API_KEY", "PINECONE_API_KEY"]:
        if not os.environ.get(key):
            print(f"[!] Missing environment variable: {key}")
            sys.exit(1)

    if len(sys.argv) < 2:
        print("Usage: python aegis_agent.py <path/to/screenshot.png>")
        sys.exit(1)

    image_file = sys.argv[1]
    print(f"\n{'━'*65}")
    print(f"  Aegis Scam Detection — scanning: {image_file}")
    print(f"{'━'*65}")

    result = scan_image(image_file)

    print(f"\n{'─'*65}")
    print("  SCAN RESULT")
    print(f"{'─'*65}")
    print(f"  Scan ID:          {result['scan_id']}")
    print(f"  Image Hash:       {result['image_hash'][:24]}…")
    print(f"  Messages Found:   {result['message_count']}")
    print(f"  Image Deleted:    {result['image_deleted']}")
    print(f"  Vectors Stored:   {result['pinecone_upserted']}")
    print(f"  Completed At:     {result['completed_at']}")

    analysis = result.get("scam_analysis")
    if analysis:
        print(f"\n  {'─'*40}")
        print(f"  ⚠  IS SCAM:        {analysis['is_scam']}")
        print(f"  🔍 SCAM TYPE:      {analysis['scam_type']}")
        print(f"  📊 CONFIDENCE:     {analysis['confidence']:.2f}")
        print(f"  🚨 URGENCY:        {analysis['urgency_tactics']}")
        print(f"  🎭 IMPERSONATION:  {analysis['impersonation']}")
        print(f"\n  Reasoning:")
        print(f"    {analysis['summary_reasoning']}")
        print(f"\n  Red Flags:")
        for flag in analysis.get("red_flags", []):
            print(f"    • {flag}")
        ind = analysis.get("indicators", {})
        if ind.get("urls"):
            print(f"\n  URLs:             {ind['urls']}")
        if ind.get("phone_numbers"):
            print(f"  Phone Numbers:    {ind['phone_numbers']}")
        if ind.get("bank_accounts"):
            print(f"  Bank Accounts:    {ind['bank_accounts']}")
        if ind.get("keywords"):
            print(f"  Keywords:         {ind['keywords']}")
    else:
        print("\n  ✗ No scam analysis produced.")

    rel_imgs = result.get("relevant_images") or []
    if rel_imgs:
        print(f"\n  Relevant Images:  {len(rel_imgs)}")
        for ri in rel_imgs:
            crop = " [crop saved]" if ri.get("image_data_uri") else ""
            print(f"    • {ri['label']:<18} {ri.get('reason','')}{crop}")

    if result.get("errors"):
        print(f"\n  ⚠  Errors: {result['errors']}")

    print(f"{'━'*65}\n")