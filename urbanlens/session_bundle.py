"""Versioned portable JSON session. No executable serialization or stored credentials."""

import json
import re
import math
from shapely.geometry import shape
from .spatial import COLORS, study_area
from .spatial_metrics import calculate_metrics

LIMIT = 20_000_000
VERSION = "urban-lens-session/1"
TAGS = {
    "name",
    "building",
    "building:levels",
    "height",
    "highway",
    "sidewalk",
    "sidewalk:left",
    "sidewalk:right",
    "amenity",
    "shop",
    "office",
    "healthcare",
    "public_transport",
    "railway",
    "leisure",
    "landuse",
    "natural",
    "water",
    "waterway",
    "type",
    "religion",
}
META = {
    "site_name",
    "coordinates",
    "radius_m",
    "extracted_at",
    "analysis_crs",
    "area_m2",
    "area_ha",
    "coverage_status",
    "coverage_note",
    "warnings",
    "limitation",
    "attribution",
    "sample",
}


def safe_text(value):
    text = str(value)[:4000]
    text = re.sub(
        r"(?i)(?:bearer\s+\S+|AIza[\w-]+|(?:api[_-]?key|authorization|password|token|secret)\s*[:=]\s*\S+)",
        "[redacted]",
        text,
    )
    return text


def clean_feature(f):
    p = f["properties"]
    if not isinstance(p.get("tags", {}), dict) or any(
        not isinstance(v, (str, int, float)) for v in p.get("tags", {}).values()
    ):
        raise ValueError("Invalid feature tags")
    identity = p.get("osm_id") or f"{p.get('type')}/{p.get('id')}"
    if not re.fullmatch(r"(node|way|relation)/[\w-]+", identity):
        raise ValueError("Invalid feature ID")
    g = shape(f["geometry"])
    if g.is_empty or not g.is_valid:
        raise ValueError("Invalid or empty geometry")
    bounds = g.bounds
    if (
        not all(math.isfinite(v) for v in bounds)
        or bounds[0] < -180
        or bounds[2] > 180
        or bounds[1] < -90
        or bounds[3] > 90
    ):
        raise ValueError("Invalid WGS84 coordinates")
    from shapely.geometry import mapping

    return {
        "type": "Feature",
        "geometry": mapping(g),
        "properties": {
            "osm_id": identity,
            "osm_type": identity.split("/")[0],
            "tags": {
                k: safe_text(v) for k, v in p.get("tags", {}).items() if k in TAGS
            },
            "geometry_type": g.geom_type,
            "area_m2": p.get("area_m2")
            if isinstance(p.get("area_m2"), (int, float))
            and math.isfinite(p["area_m2"])
            else None,
        },
    }


def clean_result(result, data):
    from .spatial_agent import TOOLS

    valid = {
        r["Metric_ID"] for r in calculate_metrics(data) if r["status"] != "unavailable"
    }
    valid.update(
        f["properties"]["osm_id"] for fs in data["layers"].values() for f in fs
    )
    findings = []
    for f in result.get("findings", [])[:5]:
        fields = [
            "Finding_ID",
            "claim",
            "classification",
            "references",
            "confidence",
            "limitations",
            "verification",
        ]
        if (
            not isinstance(f, dict)
            or any(k not in f for k in fields)
            or not isinstance(f["references"], list)
            or not f["references"]
            or not all(isinstance(r, str) and r in valid for r in f["references"])
        ):
            raise ValueError("Invalid finding evidence")
        if any(not isinstance(f[k], str) for k in fields if k != "references"):
            raise ValueError("Invalid finding text")
        findings.append(
            {k: f[k] if k == "references" else safe_text(f[k]) for k in fields}
        )
    trace = []
    for row in result.get("trace", [])[:8]:
        if (
            not isinstance(row, dict)
            or row.get("tool") not in TOOLS | {"agent"}
            or row.get("status") not in {"completed", "cached", "failed"}
        ):
            raise ValueError("Invalid trace")
        trace.append(
            {
                k: safe_text(row.get(k, ""))
                for k in ["tool", "purpose", "status", "summary", "error_category"]
            }
        )
    return dict(
        question=safe_text(result.get("question", "")),
        findings=findings,
        trace=trace,
        withheld=[safe_text(s) for s in result.get("withheld", [])[:10]],
        limit_reached=bool(result.get("limit_reached", False)),
        evidence_needed=safe_text(result.get("evidence_needed", "")),
    )


def validate(payload):
    if (
        not isinstance(payload, dict)
        or set(payload) != {"format", "dataset", "analysis"}
        or payload["format"] != VERSION
    ):
        raise ValueError("Unsupported session format")
    d = payload["dataset"]
    if (
        not isinstance(d, dict)
        or not isinstance(d.get("layers"), dict)
        or set(d["layers"]) != set(COLORS)
    ):
        raise ValueError("Invalid spatial layers")
    m = d["metadata"]
    text_fields = META - {
        "coordinates",
        "radius_m",
        "area_m2",
        "area_ha",
        "warnings",
        "sample",
    }
    if any(k in m and not isinstance(m[k], str) for k in text_fields):
        raise ValueError("Invalid metadata field types")
    lat, lon = m["coordinates"]
    boundary, _, unproject, crs = study_area(lat, lon, m["radius_m"])
    if abs(lon) > 179 or not -79 <= lat <= 83:
        raise ValueError("Unsupported study location")
    if (
        not isinstance(m.get("site_name", ""), str)
        or not isinstance(m.get("sample", False), bool)
        or not isinstance(m.get("warnings", []), list)
    ):
        raise ValueError("Invalid site metadata")
    if any(not isinstance(fs, list) for fs in d["layers"].values()):
        raise ValueError("Invalid feature collections")
    if not isinstance(payload["analysis"], dict):
        raise ValueError("Invalid saved analysis")
    if not isinstance(m.get("extracted_at"), str):
        raise ValueError("Missing extraction timestamp")
    from datetime import datetime

    datetime.fromisoformat(m["extracted_at"])
    if sum(len(fs) for fs in d["layers"].values()) > 30000:
        raise ValueError("Too many features")
    from .spatial import transform
    from shapely.geometry import mapping

    clean = {
        "layers": {k: [clean_feature(f) for f in fs] for k, fs in d["layers"].items()},
        "original_features": [],
        "source": {"elements": []},
        "metadata": {
            k: (
                [safe_text(v) for v in m[k][:100]]
                if k == "warnings"
                else safe_text(m[k])
                if isinstance(m[k], str)
                else m[k]
            )
            for k in META
            if k in m
        },
    }
    clean["metadata"].update(
        area_m2=boundary.area,
        area_ha=boundary.area / 10000,
        analysis_crs=crs,
        boundary=mapping(transform(unproject, boundary)),
    )
    # Preserve original geometry when it is valid; no raw request/body/headers.
    for f in d.get("original_features", [])[:30000]:
        c = clean_feature(f)
        typ, num = c["properties"]["osm_id"].split("/")
        c["properties"].update(type=typ, id=num)
        clean["original_features"].append(c)
    return clean, clean_result(payload["analysis"], clean)


def dumps(data, result=None, secret=""):
    clean, analysis = validate(
        {"format": VERSION, "dataset": data, "analysis": result or {}}
    )
    text = json.dumps(
        {"format": VERSION, "dataset": clean, "analysis": analysis}, ensure_ascii=False
    )
    if secret:
        text = text.replace(secret, "[redacted]")
    encoded = text.encode()
    if len(encoded) > LIMIT:
        raise ValueError("Session exceeds 20 MB; use a smaller dataset")
    return encoded


def loads(blob):
    if len(blob) > LIMIT:
        raise ValueError("Session exceeds 20 MB")
    try:
        return validate(json.loads(blob))
    except Exception:  # untrusted JSON/geometry boundary; never expose raw input
        raise ValueError(
            "Invalid session: check format, size, feature geometry and evidence references"
        ) from None
