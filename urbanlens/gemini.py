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
FREE_TIER_FLASH_LITE_MODELS = {
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
}


class GeminiUnavailable(ReportError):
    def __init__(self, message, category="configuration", status=None):
        super().__init__(message)
        self.category = category
        self.status = status


def parse_response(response):
    """Parse REST model_output steps; output_text supports SDK-adapter transports.

    Never combine user_input, tool results or thought content with final text.
    """
    if not isinstance(response, dict):
        raise GeminiUnavailable(
            "Gemini response envelope is invalid. Check the API integration.",
            "response_schema",
        )
    if response.get("status") in {
        "failed",
        "cancelled",
        "in_progress",
        "requires_action",
    }:
        raise GeminiUnavailable(
            "Gemini did not complete this structured response. Check model availability and request settings.",
            "response_status",
        )
    blocks = []
    steps = response.get("steps", [])
    if not isinstance(steps, list):
        raise GeminiUnavailable(
            "Gemini response steps are invalid. Check the API integration.",
            "response_schema",
        )
    for step in steps:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        content = step.get("content", [])
        if not isinstance(content, list):
            raise GeminiUnavailable(
                "Gemini model output content is invalid. Check the API integration.",
                "response_schema",
            )
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                if not isinstance(block.get("text"), str):
                    raise GeminiUnavailable(
                        "Gemini returned a non-text output block. Check the API integration.",
                        "response_schema",
                    )
                blocks.append(block["text"])
    output = "".join(blocks)
    if not output and not steps:
        output = response.get("output_text", "")  # documented SDK convenience property
    if not isinstance(output, str):
        raise GeminiUnavailable(
            "Gemini response text is invalid. Check the API integration.",
            "response_schema",
        )
    if not output.strip():
        raise GeminiUnavailable(
            "Gemini returned no model text. Check completion status and model support for structured output.",
            "empty_output",
        )
    try:
        return json.loads(output)
    except json.JSONDecodeError:
        raise GeminiUnavailable(
            "Gemini model text is not valid JSON. Check structured-output support and output limits; no retry was made.",
            "json_parse",
        ) from None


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
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": key,
            "Api-Revision": "2026-05-20",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=90) as response:
            return json.load(response)
    except HTTPError as error:
        raise GeminiUnavailable(
            f"HTTP {error.code}: " + classify_error(error.code), "api_http", error.code
        ) from None
    except (URLError, TimeoutError, OSError):
        raise GeminiUnavailable(
            "Gemini network request failed or timed out. Check connectivity and try manually later; no retry was made.",
            "network",
        ) from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise GeminiUnavailable(
            "Gemini HTTP response was not valid JSON. Check the API endpoint; no retry was made.",
            "response_json",
        ) from None


def analyze(
    prompt: str,
    images: dict[str, dict[str, Any]],
    key: str,
    model: str = DEFAULT_MODEL,
    transport: Callable[[dict[str, Any], str], dict[str, Any]] = _post,
    selected: list[str] | None = None,
) -> dict[str, Any]:
    if not key:
        raise GeminiUnavailable(
            "GEMINI_API_KEY is missing from Streamlit Secrets or the local environment."
        )
    if model not in FREE_TIER_FLASH_LITE_MODELS:
        raise GeminiUnavailable(
            "Configure one supported image-capable Gemini Flash-Lite model ID with confirmed Free Tier quota."
        )
    parts: list[dict[str, str]] = [{"type": "text", "text": prompt}]
    for image_id, image in images.items():
        parts += [
            {"type": "text", "text": f"Image ID: {image_id}"},
            {
                "type": "image",
                "data": base64.b64encode(image["bytes"]).decode("ascii"),
                "mime_type": image["mime_type"],
            },
        ]
    payload = {
        "model": model,
        "input": parts,
        "store": False,
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": schema(set(images), selected),
        },
    }
    result = parse_response(transport(payload, key))
    if not isinstance(result, dict):
        raise GeminiUnavailable(
            "Gemini structured report must be a JSON object. Check the report schema.",
            "response_schema",
        )
    return result
