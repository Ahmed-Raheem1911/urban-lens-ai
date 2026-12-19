"""One explicit, stateless Gemini request. No retries or fallback."""
from __future__ import annotations

import base64
import json
import os
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .core import ReportError, schema

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
FREE_TIER_FLASH_LITE_MODELS = {"gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite"}


class GeminiUnavailable(ReportError):
    pass


def server_key(secrets: Any = None) -> str:
    try:
        value = secrets.get("GEMINI_API_KEY", "") if secrets is not None else ""
    except (KeyError, FileNotFoundError, AttributeError):
        value = ""
    return value or os.environ.get("GEMINI_API_KEY", "")


def classify_error(status: int) -> str:
    if status == 429:
        return "Gemini Free Tier quota is exhausted. Stop here; check the project's quota later. No retry was made."
    if status in (400, 404):
        return "The configured Gemini Flash-Lite model is unavailable or rejected this request. Check the model ID and Free Tier eligibility. No fallback was used."
    if status in (401, 403):
        return "Gemini access was denied. Check the server-side key and that this unbilled project is eligible for Free Tier."
    return f"Gemini request failed (HTTP {status}). No retry was made."


def _post(payload: dict[str, Any], key: str) -> dict[str, Any]:
    request = Request(
        ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key,
                 "Api-Revision": "2026-05-20"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=90) as response:
            return json.load(response)
    except HTTPError as error:
        raise GeminiUnavailable(classify_error(error.code)) from None
    except (URLError, TimeoutError):
        raise GeminiUnavailable("Gemini could not be reached. No retry was made.") from None


def analyze(prompt: str, images: dict[str, dict[str, Any]], key: str,
            model: str = DEFAULT_MODEL,
            transport: Callable[[dict[str, Any], str], dict[str, Any]] = _post,
            selected: list[str] | None = None) -> dict[str, Any]:
    if not key:
        raise GeminiUnavailable("GEMINI_API_KEY is missing from Streamlit Secrets or the local environment.")
    if model not in FREE_TIER_FLASH_LITE_MODELS:
        raise GeminiUnavailable("Configure one supported image-capable Gemini Flash-Lite model ID with confirmed Free Tier quota.")
    parts: list[dict[str, str]] = [{"type": "text", "text": prompt}]
    for image_id, image in images.items():
        parts += [{"type": "text", "text": f"Image ID: {image_id}"},
                  {"type": "image", "data": base64.b64encode(image["bytes"]).decode("ascii"),
                   "mime_type": image["mime_type"]}]
    payload = {"model": model, "input": parts, "store": False,
               "response_format": {"type": "text", "mime_type": "application/json",
                                   "schema": schema(set(images), selected)}}
    try:
        response = transport(payload, key)
        output = response.get("output_text")
        if not output:
            output = "".join(block.get("text", "") for step in response.get("steps", [])
                             for block in step.get("content", []) if block.get("type") == "text")
        if not output:
            raise ValueError("empty output")
        result = json.loads(output)
        if not isinstance(result, dict):
            raise ValueError("not an object")
        return result
    except GeminiUnavailable:
        raise
    except (ValueError, TypeError, KeyError):
        raise GeminiUnavailable("Gemini returned an unreadable structured report. No retry was made.") from None
