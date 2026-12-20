"""Reusable OSM source and clipped analysis datasets. No Gemini dependency."""

import csv
import io
import json
import math
import os
import threading
import time
import zipfile
from datetime import UTC, datetime

import osm2geojson
import requests
from pyproj import CRS, Transformer
from shapely import make_valid
from shapely import transform as shapely_transform
from shapely.geometry import Point, mapping, shape


def transform(function, geometry):
    return shapely_transform(geometry, function, interleaved=False)


ATTRIBUTION = (
    "© OpenStreetMap contributors, ODbL: https://www.openstreetmap.org/copyright"
)
RADII = [100, 250, 500, 750, 1000]
COLORS = {
    "Buildings": "#55565a",
    "Primary roads": "#b65f50",
    "Secondary roads": "#cc8b51",
    "Local roads": "#91918c",
    "Pedestrian": "#8a70a5",
    "Green": "#7f9875",
    "Water": "#649bb8",
    "Education": "#d6b94d",
    "Healthcare": "#d98c80",
    "Commercial": "#9875ac",
    "Transportation": "#425e84",
    "Parking": "#bfc0bd",
    "Other services": "#a48c75",
    "Land use": "#c5baa2",
}
_lock = threading.Lock()
_last = {}
_cache = {}


class SpatialError(ValueError):
    pass


def study_area(lat, lon, radius):
    if (
        not math.isfinite(lat)
        or not math.isfinite(lon)
        or not -80 <= lat <= 84
        or not -180 <= lon <= 180
        or radius not in RADII
    ):
        raise SpatialError(
            "Use latitude -80 to 84, longitude -180 to 180, and a supported radius."
        )
    zone = min(60, int((lon + 180) / 6) + 1)
    crs = CRS.from_epsg((32600 if lat >= 0 else 32700) + zone)
    project = Transformer.from_crs(4326, crs, always_xy=True).transform
    unproject = Transformer.from_crs(crs, 4326, always_xy=True).transform
    boundary = transform(project, Point(lon, lat)).buffer(radius, quad_segs=64)
    return boundary, project, unproject, crs.to_string()


def classify(tags):
    layers = []
    if tags.get("building") and tags["building"] != "no":
        layers.append("Buildings")
    h = tags.get("highway", "")
    if h in {
        "motorway",
        "trunk",
        "primary",
        "motorway_link",
        "trunk_link",
        "primary_link",
    }:
        layers.append("Primary roads")
    elif h in {"secondary", "tertiary", "secondary_link", "tertiary_link"}:
        layers.append("Secondary roads")
    elif h in {"residential", "service", "living_street", "unclassified"}:
        layers.append("Local roads")
    if h in {"footway", "pedestrian", "path", "steps", "crossing"} or any(
        k.startswith("sidewalk") and v != "no" for k, v in tags.items()
    ):
        layers.append("Pedestrian")
    if (
        tags.get("leisure") in {"park", "garden", "nature_reserve"}
        or tags.get("landuse")
        in {
            "grass",
            "forest",
            "meadow",
            "orchard",
            "recreation_ground",
            "village_green",
        }
        or tags.get("natural") in {"tree", "tree_row", "wood", "scrub", "grassland"}
    ):
        layers.append("Green")
    if "waterway" in tags or tags.get("natural") == "water" or "water" in tags:
        layers.append("Water")
    if "landuse" in tags:
        layers.append("Land use")
    a = tags.get("amenity", "")
    if a in {"school", "college", "university", "kindergarten"}:
        layers.append("Education")
    elif (
        a in {"hospital", "clinic", "doctors", "dentist", "pharmacy"}
        or "healthcare" in tags
    ):
        layers.append("Healthcare")
    elif (
        a in {"restaurant", "cafe", "fast_food", "bank"}
        or "shop" in tags
        or "office" in tags
    ):
        layers.append("Commercial")
    elif a == "parking":
        layers.append("Parking")
    elif a:
        layers.append("Other services")
    if (
        "public_transport" in tags
        or h == "bus_stop"
        or tags.get("railway") in {"station", "halt", "tram_stop", "subway_entrance"}
    ):
        layers.append("Transportation")
    return layers


def request_json(endpoint, params, method="GET", interval=1.1):
    user_agent = os.environ.get(
        "URBANLENS_OSM_USER_AGENT", "UrbanLensAI/4.1 (student GIS desktop application)"
    )
    with _lock:
        delay = interval - (time.monotonic() - _last.get(endpoint, 0))
        if delay > 0:
            time.sleep(delay)
        _last[endpoint] = time.monotonic()
        try:
            with requests.request(
                method,
                endpoint,
                params=params if method == "GET" else None,
                data=params if method == "POST" else None,
                headers={"User-Agent": user_agent},
                timeout=(10, 90),
                stream=True,
            ) as response:
                if response.status_code != 200:
                    raise SpatialError(
                        f"Service returned HTTP {response.status_code}. Previous data retained; no retry performed."
                    )
                content = bytearray()
                for chunk in response.iter_content(65536):
                    content.extend(chunk)
                    if len(content) > 30_000_000:
                        raise SpatialError(
                            "Response exceeds 30 MB; use a smaller study radius."
                        )
                return json.loads(content)
        except (requests.RequestException, json.JSONDecodeError):
            raise SpatialError(
                "Service timeout or unreadable response; previous data retained. Try later."
            ) from None


def geocode(query):
    endpoint = os.environ.get("URBANLENS_GEOCODER_URL", "")
    if not endpoint:
        raise SpatialError(
            "Owner must configure URBANLENS_GEOCODER_URL after accepting the provider usage policy."
        )
    key = (endpoint, query.strip().casefold())
    if key not in _cache:
        results = request_json(
            endpoint, {"q": query.strip(), "format": "jsonv2", "limit": 5}
        )
        if not isinstance(results, list) or any(
            not isinstance(item, dict)
            or not {"lat", "lon", "display_name"} <= item.keys()
            for item in results
        ):
            raise SpatialError("Geocoder returned an unsupported result format.")
        if len(_cache) >= 200:
            _cache.pop(next(iter(_cache)))
        _cache[key] = results
    return _cache[key]


def convert(raw, lat, lon, radius):
    if not isinstance(raw, dict) or not isinstance(raw.get("elements"), list):
        raise SpatialError(
            "Service response has no OSM elements list; previous data retained."
        )
    boundary, project, unproject, crs = study_area(lat, lon, radius)
    layers = {name: [] for name in COLORS}
    warnings = [raw["remark"]] if raw.get("remark") else []
    originals = []
    seen = set()
    try:
        features = osm2geojson.json2geojson(raw).get("features", [])
    except Exception:  # noqa: BLE001 - isolate third-party OSM conversion failures
        raise SpatialError(
            "OSM geometry conversion failed; source could not be analyzed."
        ) from None
    for feature in features:
        props = feature.get("properties", {})
        identity = f"{props.get('type')}/{props.get('id')}"
        if identity in seen:
            continue
        seen.add(identity)
        tags = props.get("tags", {})
        try:
            original = shape(feature["geometry"])
            originals.append(feature)
            geom = transform(project, original)
            if not geom.is_valid:
                geom = make_valid(geom)
                warnings.append(identity + ": repaired invalid geometry")
            clipped = geom.intersection(boundary)
            if clipped.is_empty:
                continue
            record = {
                "type": "Feature",
                "geometry": mapping(transform(unproject, clipped)),
                "properties": {
                    "osm_id": identity,
                    "osm_type": props.get("type"),
                    "tags": tags,
                    "area_m2": round(clipped.area, 2)
                    if clipped.geom_type in {"Polygon", "MultiPolygon"}
                    else None,
                    "geometry_type": clipped.geom_type,
                },
            }
            for layer in classify(tags):
                layers[layer].append(record)
        except Exception:  # noqa: BLE001 - retain valid partial geometry results
            warnings.append(identity + ": geometry omitted; manual review needed")
    return {
        "layers": layers,
        "source": raw,
        "original_features": originals,
        "metadata": {
            "coordinates": [lat, lon],
            "radius_m": radius,
            "area_m2": boundary.area,
            "area_ha": boundary.area / 10000,
            "analysis_crs": crs,
            "boundary": mapping(transform(unproject, boundary)),
            "source_elements": len(raw.get("elements", [])),
            "extracted_at": datetime.now(UTC).isoformat(),
            "attribution": ATTRIBUTION,
            "warnings": warnings,
            "limitation": "OSM coverage is incomplete. Missing features or tags do not establish physical absence. Counts are OSM features, not unique facilities or streets.",
        },
    }


def extract(lat, lon, radius):
    boundary, _project, unproject, _crs = study_area(lat, lon, radius)
    if abs(lon) > 179 or lat < -79 or lat > 83:
        raise SpatialError('This prototype supports local urban extents away from polar and antimeridian boundaries.')
    west, south, east, north = transform(unproject, boundary.buffer(2000)).bounds
    selectors = [
        "building",
        "highway",
        "landuse",
        "leisure",
        "natural",
        "water",
        "waterway",
        "amenity",
        "shop",
        "office",
        "healthcare",
        "public_transport",
        "railway",
    ]
    query = (
        "[out:json][timeout:60];("
        + "".join(f'nwr["{tag}"]({south},{west},{north},{east});' for tag in selectors)
        + ");out body;>;out skel qt;"
    )
    endpoint = os.environ.get(
        "URBANLENS_OVERPASS_URL", "https://overpass-api.de/api/interpreter"
    )
    raw = request_json(endpoint, {"data": query}, method="POST", interval=5)
    result = convert(raw, lat, lon, radius)
    result["metadata"]["source_url"] = endpoint
    result['metadata'].update(query=query, query_bounds=[west,south,east,north],
        coverage_status='provisional', coverage_note='2 km acquisition margin reduces boundary misses; enclosing or crossing features may still be absent. Completeness is not proven.')
    return result


def geojson(features, metadata):
    return json.dumps(
        {"type": "FeatureCollection", "features": features, "metadata": metadata},
        ensure_ascii=False,
    )


def exports(dataset):
    buffer = io.BytesIO()
    rows = {
        f["properties"]["osm_id"]: f["properties"]
        for fs in dataset["layers"].values()
        for f in fs
    }
    csv_file = io.StringIO()
    writer = csv.DictWriter(
        csv_file, fieldnames=["osm_id", "osm_type", "geometry_type", "area_m2", "tags"]
    )
    writer.writeheader()
    for row in rows.values():
        writer.writerow({**row, "tags": json.dumps(row["tags"], ensure_ascii=False)})
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, features in dataset["layers"].items():
            if features:
                archive.writestr(
                    name + ".geojson", geojson(features, dataset["metadata"])
                )
        archive.writestr(
            "original_geometries.geojson",
            geojson(dataset.get("original_features", []), dataset["metadata"]),
        )
        archive.writestr("attributes.csv", csv_file.getvalue())
        archive.writestr("metadata.json", json.dumps(dataset["metadata"], indent=2))
        archive.writestr("original_osm.json", json.dumps(dataset["source"]))
    return csv_file.getvalue(), buffer.getvalue()
