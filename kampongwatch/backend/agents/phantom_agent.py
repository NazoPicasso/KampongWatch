"""
Phantom Deepfake / AI-Image Detection Agent
============================================
Architecture:
  Main Agent Node  →  Worker Node 1 (ensemble: deepfake detector + AI detector)
                   →  Worker Node 2 (JSON response construction)

Models:
  • prithivMLmods/deepfake-detector-model-v1 — deepfake vs authentic
    https://huggingface.co/prithivMLmods/deepfake-detector-model-v1
  • umm-maybe/AI-image-detector — AI-generated art vs human (ViT binary)
    https://huggingface.co/umm-maybe/AI-image-detector

Dependencies:
    pip install langgraph pillow requests torch transformers python-dotenv
"""

from __future__ import annotations

import base64
import io
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, TypedDict

import requests
from langgraph.graph import END, START, StateGraph
from dotenv import load_dotenv

load_dotenv()
from hf_env import apply_hf_token

apply_hf_token()

from agent_runtime import pick_torch_device, resolve_local_model

SIGLIP_HUB_ID = "prithivMLmods/deepfake-detector-model-v1"
AI_DETECTOR_HUB_ID = "umm-maybe/AI-image-detector"

SIGLIP_MODEL_ID = resolve_local_model(
    ("PHANTOM_SIGLIP_MODEL_ID", "PHANTOM_MODEL_ID"),
    SIGLIP_HUB_ID,
    "phantom-deepfake",
)
AI_DETECTOR_MODEL_ID = resolve_local_model(
    ("PHANTOM_AI_MODEL_ID", "PHANTOM_ITSNOTAI_MODEL_ID"),
    AI_DETECTOR_HUB_ID,
    "phantom-ai-detector",
)

_MIN_WEIGHT_BYTES = 1_000_000
# Some HF repos have safetensors on a side commit, not merged to main yet.
_SAFETENSORS_REVISIONS: dict[str, str] = {
    AI_DETECTOR_HUB_ID: "2d342e5ebb6296e1a1d5ef574e5fb252c933c042",
}


def _is_usable_safetensors(path: Path) -> bool:
    return path.is_file() and path.stat().st_size >= _MIN_WEIGHT_BYTES


def _ensure_safetensors_weights(model_ref: str, hub_id: str) -> None:
    """
    Ensure model.safetensors is present for local clones.

    torch<2.6 cannot load pytorch_model.bin (CVE-2025-32434); safetensors avoids torch.load.
    """
    model_dir = Path(model_ref)
    if not model_dir.is_dir():
        return

    safetensors_path = model_dir / "model.safetensors"
    if _is_usable_safetensors(safetensors_path):
        return

    from huggingface_hub import hf_hub_download

    revisions: list[Optional[str]] = ["main"]
    pinned = _SAFETENSORS_REVISIONS.get(hub_id)
    if pinned and pinned not in revisions:
        revisions.append(pinned)

    last_error: Optional[Exception] = None
    for revision in revisions:
        try:
            print(f"[Phantom] Fetching model.safetensors for {hub_id}@{revision} → {model_dir}")
            hf_hub_download(
                repo_id=hub_id,
                filename="model.safetensors",
                revision=revision,
                local_dir=str(model_dir),
            )
            if _is_usable_safetensors(safetensors_path):
                return
        except Exception as exc:
            last_error = exc

    raise RuntimeError(
        f"Missing model.safetensors in {model_dir} and download failed ({last_error}). "
        "Run: python prefetch_models.py — or upgrade torch to >=2.6."
    )


def _hf_pretrained_kwargs(model_ref: str) -> dict[str, Any]:
    local = Path(model_ref).is_dir()
    return {"local_files_only": local, "use_safetensors": True}

_siglip_bundle: Optional[tuple[Any, Any, str]] = None
_ai_detector_bundle: Optional[tuple[Any, Any, str]] = None


class AgentState(TypedDict):
    image_source: str
    image_base64: Optional[str]
    image_format: Optional[str]

    raw_analysis: Optional[str]
    is_deepfake: Optional[bool]
    is_ai_generated: Optional[bool]
    is_suspicious: Optional[bool]
    confidence_score: Optional[float]
    detection_signals: Optional[list[str]]
    model_reasoning: Optional[str]
    class_probabilities: Optional[dict[str, float]]
    model_breakdown: Optional[dict[str, Any]]

    json_response: Optional[dict]
    error: Optional[str]
    processing_steps: list[str]


def _load_image_as_base64(source: str) -> tuple[str, str]:
    ext_to_mime = {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "webp": "image/webp",
        "gif": "image/gif",
    }

    if source.startswith("http://") or source.startswith("https://"):
        resp = requests.get(
            source,
            timeout=15,
            headers={"User-Agent": "Mozilla/5.0 (compatible; KampongWatch-Phantom/1.0)"},
        )
        resp.raise_for_status()
        raw = resp.content
        content_type = resp.headers.get("Content-Type", "image/jpeg").split(";")[0]
    else:
        path = Path(source)
        raw = path.read_bytes()
        suffix = path.suffix.lstrip(".").lower()
        content_type = ext_to_mime.get(suffix, "image/jpeg")

    return base64.b64encode(raw).decode("utf-8"), content_type


def _pil_from_b64(image_b64: str):
    from PIL import Image

    return Image.open(io.BytesIO(base64.b64decode(image_b64))).convert("RGB")


_mtcnn = None
_MIN_FACE_PX = int(os.environ.get("PHANTOM_MIN_FACE_PX", "48"))
_MIN_IMAGE_PX = int(os.environ.get("PHANTOM_MIN_IMAGE_PX", "64"))
_MTCNN_MIN_PROB = float(os.environ.get("PHANTOM_FACE_MIN_PROB", "0.82"))


def _get_mtcnn():
    global _mtcnn
    if _mtcnn is not None:
        return _mtcnn
    from facenet_pytorch import MTCNN

    device = pick_torch_device()
    detector = MTCNN(keep_all=True, device=device, min_face_size=_MIN_FACE_PX)
    _mtcnn = detector
    return _mtcnn


def _detect_faces_opencv(img) -> dict[str, Any]:
    import cv2
    import numpy as np

    arr = np.array(img.convert("RGB"))
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    cascade = cv2.CascadeClassifier(cascade_path)
    faces = cascade.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=4,
        minSize=(_MIN_FACE_PX, _MIN_FACE_PX),
    )
    count = int(len(faces)) if faces is not None else 0
    if count == 0:
        return {"has_face": False, "face_count": 0, "reason": "no_face_detected", "method": "opencv"}
    return {"has_face": True, "face_count": count, "reason": None, "method": "opencv"}


def detect_faces_in_b64(image_b64: str) -> dict[str, Any]:
    """Return whether a usable human face is present in the image."""
    img = _pil_from_b64(image_b64)
    w, h = img.size
    if min(w, h) < _MIN_IMAGE_PX:
        return {
            "has_face": False,
            "face_count": 0,
            "reason": "image_too_small",
            "method": "size_gate",
            "width": w,
            "height": h,
        }

    try:
        mtcnn = _get_mtcnn()
        boxes, probs = mtcnn.detect(img)
        if boxes is None or len(boxes) == 0:
            return _detect_faces_opencv(img)
        valid = [
            (box, prob)
            for box, prob in zip(boxes, probs)
            if prob is not None and float(prob) >= _MTCNN_MIN_PROB
        ]
        if not valid:
            return _detect_faces_opencv(img)
        return {
            "has_face": True,
            "face_count": len(valid),
            "reason": None,
            "method": "mtcnn",
            "width": w,
            "height": h,
        }
    except Exception:
        return _detect_faces_opencv(img)


def detect_faces_from_source(image_source: str) -> dict[str, Any]:
    """Face-detect on a local path or http(s) URL."""
    b64, _mime = _load_image_as_base64(image_source)
    out = detect_faces_in_b64(b64)
    out["image_source"] = image_source
    return out


def run_phantom_scan(image_source: str) -> dict[str, Any]:
    """
    Face-gated Phantom scan for extension page photos.
    Skips images with no detectable face; otherwise runs the deepfake ensemble.
    """
    try:
        face = detect_faces_from_source(image_source)
    except Exception as exc:
        return {
            "status": "error",
            "image_source": image_source,
            "has_face": False,
            "face_count": 0,
            "skip_reason": None,
            "error": str(exc),
            "result": None,
        }

    if not face.get("has_face"):
        return {
            "status": "skipped",
            "image_source": image_source,
            "has_face": False,
            "face_count": int(face.get("face_count") or 0),
            "skip_reason": face.get("reason") or "no_face_detected",
            "face_method": face.get("method"),
            "result": None,
        }

    detection = run_deepfake_detection(image_source)
    payload = detection if isinstance(detection, dict) else {}
    payload["has_face"] = True
    payload["face_count"] = int(face.get("face_count") or 1)
    payload["face_method"] = face.get("method")
    if payload.get("status") == "success" and payload.get("result"):
        payload["status"] = "success"
    elif payload.get("status") == "error":
        payload["skip_reason"] = None
    return payload


# ── SigLIP2 (deepfake) ───────────────────────────────────────────────────────

def _get_siglip_bundle() -> tuple[Any, Any, str]:
    global _siglip_bundle
    if _siglip_bundle is not None:
        return _siglip_bundle

    import torch
    from transformers import AutoImageProcessor, SiglipForImageClassification

    _ensure_safetensors_weights(SIGLIP_MODEL_ID, SIGLIP_HUB_ID)
    load_kw = _hf_pretrained_kwargs(SIGLIP_MODEL_ID)
    processor = AutoImageProcessor.from_pretrained(SIGLIP_MODEL_ID, **load_kw)
    model = SiglipForImageClassification.from_pretrained(SIGLIP_MODEL_ID, **load_kw)
    device = pick_torch_device()
    model.to(device)
    model.eval()
    _siglip_bundle = (model, processor, device)
    return _siglip_bundle


def _canonical_label(raw: Any) -> str:
    text = str(raw).strip()
    low = text.lower()
    if low in ("0", "fake", "label_0") or "fake" in low:
        return "Fake"
    if low in ("1", "real", "label_1") or "real" in low:
        return "Real"
    return text


def _class_probabilities(model: Any, probs: list[float]) -> dict[str, float]:
    id2label = model.config.id2label or {}
    out: dict[str, float] = {}
    for i, p in enumerate(probs):
        if isinstance(id2label, dict):
            raw = id2label.get(i, id2label.get(str(i), i))
        else:
            raw = id2label[i]
        key = _canonical_label(raw)
        out[key] = round(float(p), 4)
    if "Fake" not in out and "Real" not in out and len(probs) >= 2:
        out = {"Fake": round(float(probs[0]), 4), "Real": round(float(probs[1]), 4)}
    return out


def _run_siglip_inference(image_b64: str) -> dict[str, Any]:
    import torch

    model, processor, device = _get_siglip_bundle()
    image = _pil_from_b64(image_b64)

    inputs = processor(images=image, return_tensors="pt")
    inputs = {k: v.to(device) for k, v in inputs.items()}

    with torch.no_grad():
        logits = model(**inputs).logits
        probs = torch.nn.functional.softmax(logits, dim=1).squeeze().tolist()

    if isinstance(probs, float):
        probs = [1.0 - probs, probs]

    class_probs = _class_probabilities(model, probs)
    fake_p = class_probs.get("Fake", 0.0)
    real_p = class_probs.get("Real", 0.0)
    is_deepfake = fake_p >= real_p
    confidence = fake_p if is_deepfake else real_p

    verdict = "deepfake (Fake)" if is_deepfake else "authentic (Real)"
    reasoning = (
        f"Deepfake detector ({SIGLIP_MODEL_ID}): Fake={fake_p:.1%}, Real={real_p:.1%}. "
        f"Verdict: {verdict}."
    )
    signals = [
        f"[Deepfake] Predicted: {'Fake' if is_deepfake else 'Real'}",
        f"[Deepfake] Fake={fake_p:.1%}, Real={real_p:.1%}",
    ]

    return {
        "model": SIGLIP_MODEL_ID,
        "is_deepfake": is_deepfake,
        "confidence_score": round(confidence, 4),
        "class_probabilities": class_probs,
        "detection_signals": signals,
        "model_reasoning": reasoning,
    }


# ── AI image detector (ViT binary) ───────────────────────────────────────────

def _ai_label_bucket(raw: Any) -> str:
    """Map model label to Human vs AI (umm-maybe uses human / artificial)."""
    low = str(raw).strip().lower()
    if any(k in low for k in ("artificial", "ai", "fake", "generated", "synthetic")):
        return "AI"
    if any(k in low for k in ("human", "real", "authentic", "natural")):
        return "Human"
    return str(raw)


def _ai_class_probabilities(model: Any, probs: list[float]) -> dict[str, float]:
    id2label = model.config.id2label or {}
    bucket_scores: dict[str, float] = {"AI": 0.0, "Human": 0.0}
    raw_labels: dict[str, float] = {}

    for i, p in enumerate(probs):
        if isinstance(id2label, dict):
            raw = id2label.get(i, id2label.get(str(i), i))
        else:
            raw = id2label[i]
        label = str(raw)
        raw_labels[label] = round(float(p), 4)
        bucket = _ai_label_bucket(raw)
        if bucket in bucket_scores:
            bucket_scores[bucket] += float(p)
        else:
            bucket_scores[bucket] = float(p)

    if bucket_scores["AI"] == 0.0 and bucket_scores["Human"] == 0.0 and len(probs) >= 2:
        # umm-maybe/AI-image-detector: class 0 = human, class 1 = artificial
        bucket_scores = {"Human": float(probs[0]), "AI": float(probs[1])}

    return {
        "AI": round(bucket_scores.get("AI", 0.0), 4),
        "Human": round(bucket_scores.get("Human", 0.0), 4),
        "labels": raw_labels,
    }


def _get_ai_detector_bundle() -> tuple[Any, Any, str]:
    global _ai_detector_bundle
    if _ai_detector_bundle is not None:
        return _ai_detector_bundle

    import torch
    from transformers import AutoImageProcessor, AutoModelForImageClassification

    _ensure_safetensors_weights(AI_DETECTOR_MODEL_ID, AI_DETECTOR_HUB_ID)
    load_kw = _hf_pretrained_kwargs(AI_DETECTOR_MODEL_ID)
    processor = AutoImageProcessor.from_pretrained(AI_DETECTOR_MODEL_ID, **load_kw)
    model = AutoModelForImageClassification.from_pretrained(AI_DETECTOR_MODEL_ID, **load_kw)
    device = pick_torch_device()
    model.to(device)
    model.eval()
    _ai_detector_bundle = (model, processor, device)
    return _ai_detector_bundle


def _run_ai_detector_inference(image_b64: str) -> dict[str, Any]:
    import torch

    model, processor, device = _get_ai_detector_bundle()
    image = _pil_from_b64(image_b64)

    inputs = processor(images=image, return_tensors="pt")
    inputs = {k: v.to(device) for k, v in inputs.items()}

    with torch.no_grad():
        logits = model(**inputs).logits
        probs = torch.nn.functional.softmax(logits, dim=1).squeeze().tolist()

    if isinstance(probs, float):
        probs = [1.0 - probs, probs]

    class_probs = _ai_class_probabilities(model, probs)
    ai_p = class_probs["AI"]
    human_p = class_probs["Human"]
    is_ai_generated = ai_p >= human_p

    raw_labels = class_probs.get("labels") or {}
    if raw_labels:
        predicted_label = max(raw_labels, key=raw_labels.get)
        label_confidence = raw_labels[predicted_label]
    else:
        predicted_label = "artificial" if is_ai_generated else "human"
        label_confidence = ai_p if is_ai_generated else human_p

    reasoning = (
        f"AI image detector ({AI_DETECTOR_MODEL_ID}): "
        f"AI={ai_p:.1%}, Human={human_p:.1%}. "
        f"Verdict: {'AI-generated' if is_ai_generated else 'human-made'}."
    )
    signals = [
        f"[AI detector] Predicted: {'AI-generated' if is_ai_generated else 'Human'}",
        f"[AI detector] AI={ai_p:.1%}, Human={human_p:.1%}",
        f"[AI detector] Top label: {predicted_label} ({label_confidence:.1%})",
    ]

    return {
        "model": AI_DETECTOR_MODEL_ID,
        "is_ai_generated": is_ai_generated,
        "is_real": not is_ai_generated,
        "ai_probability": ai_p,
        "human_probability": human_p,
        "predicted_label": predicted_label,
        "label_confidence": label_confidence,
        "class_probabilities": class_probs,
        "confidence_score": round(ai_p if is_ai_generated else human_p, 4),
        "detection_signals": signals,
        "model_reasoning": reasoning,
    }


# ── Ensemble fusion ───────────────────────────────────────────────────────────

def _fuse_ensemble(
    siglip: Optional[dict[str, Any]],
    ai_detector: Optional[dict[str, Any]],
    partial_errors: list[str],
) -> dict[str, Any]:
    if not siglip and not ai_detector:
        raise RuntimeError("; ".join(partial_errors) or "All models failed.")

    is_deepfake = bool(siglip["is_deepfake"]) if siglip else False
    is_ai_generated = bool(ai_detector["is_ai_generated"]) if ai_detector else False
    is_suspicious = is_deepfake or is_ai_generated

    conf_scores: list[float] = []
    if is_deepfake and siglip:
        conf_scores.append(siglip["confidence_score"])
    if is_ai_generated and ai_detector:
        conf_scores.append(ai_detector["ai_probability"])

    if is_suspicious and conf_scores:
        confidence = max(conf_scores)
    elif siglip and ai_detector:
        confidence = max(
            siglip["class_probabilities"].get("Real", 0.0),
            ai_detector["human_probability"],
        )
    elif siglip:
        confidence = siglip["class_probabilities"].get("Real", siglip["confidence_score"])
    else:
        confidence = ai_detector["human_probability"]  # type: ignore[index]

    signals: list[str] = []
    reasoning_parts: list[str] = []
    breakdown: dict[str, Any] = {}

    if siglip:
        signals.extend(siglip["detection_signals"])
        reasoning_parts.append(siglip["model_reasoning"])
        breakdown["deepfake_detector"] = {
            "model": siglip["model"],
            "is_deepfake": siglip["is_deepfake"],
            "class_probabilities": siglip["class_probabilities"],
            "confidence_score": siglip["confidence_score"],
        }
    if ai_detector:
        signals.extend(ai_detector["detection_signals"])
        reasoning_parts.append(ai_detector["model_reasoning"])
        breakdown["ai_detector"] = {
            "model": ai_detector["model"],
            "is_ai_generated": ai_detector["is_ai_generated"],
            "ai_probability": ai_detector["ai_probability"],
            "human_probability": ai_detector["human_probability"],
            "predicted_label": ai_detector["predicted_label"],
            "label_confidence": ai_detector["label_confidence"],
            "class_probabilities": ai_detector["class_probabilities"],
        }

    for err in partial_errors:
        signals.append(f"[Warning] {err}")

    if is_suspicious:
        flags = []
        if is_deepfake:
            flags.append("deepfake")
        if is_ai_generated:
            flags.append("AI-generated")
        signals.append(f"[Ensemble] Suspicious: {', '.join(flags)}")
    else:
        signals.append("[Ensemble] Likely authentic (both models)")

    class_probs: dict[str, float] = {}
    if siglip:
        class_probs.update(siglip["class_probabilities"])
    if ai_detector:
        class_probs["AI"] = ai_detector["ai_probability"]
        class_probs["Human"] = ai_detector["human_probability"]

    return {
        "is_deepfake": is_deepfake,
        "is_ai_generated": is_ai_generated,
        "is_suspicious": is_suspicious,
        "confidence_score": round(confidence, 4),
        "class_probabilities": class_probs,
        "detection_signals": signals,
        "model_reasoning": " | ".join(reasoning_parts),
        "raw_analysis": " | ".join(reasoning_parts),
        "model_breakdown": breakdown,
    }


# ── LangGraph nodes ───────────────────────────────────────────────────────────

def main_agent_node(state: AgentState) -> AgentState:
    steps = state.get("processing_steps", [])
    steps.append("main_agent: ingesting image from scraper output")

    source = state["image_source"]
    if not source:
        return {**state, "error": "No image source provided.", "processing_steps": steps}

    try:
        b64, mime = _load_image_as_base64(source)
        fmt = mime.split("/")[-1]
        steps.append(f"main_agent: image loaded successfully ({mime})")
        return {
            **state,
            "image_base64": b64,
            "image_format": fmt,
            "processing_steps": steps,
            "error": None,
        }
    except Exception as exc:
        steps.append(f"main_agent: ERROR loading image – {exc}")
        return {**state, "error": str(exc), "processing_steps": steps}


def worker_node_1_deepfake_analysis(state: AgentState) -> AgentState:
    """Run deepfake-detector-v1 + AI-image-detector and fuse results."""
    steps = state.get("processing_steps", [])
    steps.append("worker_1: running deepfake-detector-v1 + AI-image-detector ensemble")

    if state.get("error"):
        steps.append("worker_1: skipping – upstream error detected")
        return {**state, "processing_steps": steps}

    if not state.get("image_base64"):
        err = "No image data available for classification."
        return {**state, "error": err, "processing_steps": steps}

    image_b64 = state["image_base64"]
    siglip_result: Optional[dict[str, Any]] = None
    ai_result: Optional[dict[str, Any]] = None
    partial_errors: list[str] = []

    try:
        siglip_result = _run_siglip_inference(image_b64)
        steps.append(
            f"worker_1: deepfake-detector done – deepfake={siglip_result['is_deepfake']}, "
            f"conf={siglip_result['confidence_score']:.0%}"
        )
    except Exception as exc:
        partial_errors.append(f"Deepfake detector failed: {exc}")
        steps.append(f"worker_1: deepfake-detector ERROR – {exc}")

    try:
        ai_result = _run_ai_detector_inference(image_b64)
        steps.append(
            f"worker_1: AI-image-detector done – ai_generated={ai_result['is_ai_generated']}, "
            f"ai_prob={ai_result['ai_probability']:.0%}, "
            f"label={ai_result['predicted_label']}"
        )
    except Exception as exc:
        partial_errors.append(f"AI image detector failed: {exc}")
        steps.append(f"worker_1: AI-image-detector ERROR – {exc}")

    try:
        fused = _fuse_ensemble(siglip_result, ai_result, partial_errors)
        steps.append(
            "worker_1: ensemble complete – "
            f"suspicious={fused['is_suspicious']}, "
            f"deepfake={fused['is_deepfake']}, "
            f"ai_generated={fused['is_ai_generated']}, "
            f"confidence={fused['confidence_score']:.0%}"
        )
        return {
            **state,
            "raw_analysis": fused["raw_analysis"],
            "is_deepfake": fused["is_deepfake"],
            "is_ai_generated": fused["is_ai_generated"],
            "is_suspicious": fused["is_suspicious"],
            "confidence_score": fused["confidence_score"],
            "detection_signals": fused["detection_signals"],
            "model_reasoning": fused["model_reasoning"],
            "class_probabilities": fused["class_probabilities"],
            "model_breakdown": fused["model_breakdown"],
            "processing_steps": steps,
        }
    except Exception as exc:
        steps.append(f"worker_1: ERROR – {exc}")
        return {**state, "error": str(exc), "processing_steps": steps}


def worker_node_2_construct_response(state: AgentState) -> AgentState:
    steps = state.get("processing_steps", [])
    steps.append("worker_2: constructing JSON response")

    if state.get("error"):
        json_response = {
            "status": "error",
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "image_source": state.get("image_source"),
            "error": state["error"],
            "result": None,
        }
    else:
        suspicious = state.get("is_suspicious", False)
        is_deepfake = state.get("is_deepfake", False)
        is_ai = state.get("is_ai_generated", False)
        conf = state.get("confidence_score", 0) or 0

        if conf >= 0.75 and suspicious:
            risk_level = "HIGH"
        elif suspicious:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"

        json_response = {
            "status": "success",
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "image_source": state.get("image_source"),
            "result": {
                "is_suspicious": suspicious,
                "is_deepfake": is_deepfake,
                "is_ai_generated": is_ai,
                "confidence_score": conf,
                "class_probabilities": state.get("class_probabilities"),
                "risk_level": risk_level,
                "detection_signals": state.get("detection_signals", []),
                "models": state.get("model_breakdown"),
                "ensemble": {
                    "deepfake_detector": SIGLIP_MODEL_ID,
                    "ai_detector": AI_DETECTOR_MODEL_ID,
                },
                "model_reasoning": state.get("model_reasoning"),
            },
            "pipeline": {"steps_completed": steps},
        }

    steps.append("worker_2: JSON response ready")
    return {**state, "json_response": json_response, "processing_steps": steps}


def route_after_main(state: AgentState) -> str:
    return "worker_1" if not state.get("error") else "worker_2"


_phantom_graph = None


def build_phantom_agent():
    global _phantom_graph
    if _phantom_graph is not None:
        return _phantom_graph

    graph = StateGraph(AgentState)

    graph.add_node("main_agent", main_agent_node)
    graph.add_node("worker_1", worker_node_1_deepfake_analysis)
    graph.add_node("worker_2", worker_node_2_construct_response)

    graph.add_edge(START, "main_agent")
    graph.add_conditional_edges(
        "main_agent",
        route_after_main,
        {"worker_1": "worker_1", "worker_2": "worker_2"},
    )
    graph.add_edge("worker_1", "worker_2")
    graph.add_edge("worker_2", END)

    _phantom_graph = graph.compile()
    return _phantom_graph


def prewarm_phantom_models() -> None:
    _get_siglip_bundle()
    _get_ai_detector_bundle()
    try:
        _get_mtcnn()
    except Exception:
        pass


def run_deepfake_detection(image_source: str) -> dict:
    """Run Phantom ensemble on one image (path or URL)."""
    agent = build_phantom_agent()

    initial_state: AgentState = {
        "image_source": image_source,
        "image_base64": None,
        "image_format": None,
        "raw_analysis": None,
        "is_deepfake": None,
        "is_ai_generated": None,
        "is_suspicious": None,
        "confidence_score": None,
        "detection_signals": None,
        "model_reasoning": None,
        "class_probabilities": None,
        "model_breakdown": None,
        "json_response": None,
        "error": None,
        "processing_steps": [],
    }

    final_state = agent.invoke(initial_state)
    return final_state["json_response"]


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python phantom_agent.py <image_path_or_url>")
        sys.exit(1)

    result = run_deepfake_detection(sys.argv[1])
    print(json.dumps(result, indent=2))
