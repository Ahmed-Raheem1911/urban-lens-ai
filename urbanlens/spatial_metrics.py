"""Deterministic projected metrics; source IDs remain auditable."""

from statistics import median
from shapely.geometry import shape
from shapely.ops import unary_union
from .spatial import study_area, transform

ROAD_LAYERS = ["Primary roads", "Secondary roads", "Local roads"]
SERVICE_LAYERS = [
    "Education",
    "Healthcare",
    "Commercial",
    "Transportation",
    "Parking",
    "Other services",
]
GREEN_TAGS = "leisure=park/garden/nature_reserve; landuse=grass/forest/meadow/orchard/recreation_ground/village_green; natural=wood/scrub/grassland"


def features(data, layers):
    return list(
        {
            f["properties"]["osm_id"]: f
            for layer in layers
            for f in data["layers"].get(layer, [])
        }.values()
    )


def calculate_metrics(data):
    meta = data["metadata"]
    boundary, project, _, _ = study_area(*meta["coordinates"], meta["radius_m"])

    def geometries(layers, kind):
        return [
            transform(project, shape(f["geometry"])).intersection(boundary)
            for f in features(data, layers)
            if shape(f["geometry"]).geom_type in kind
        ]

    polygons = {"Polygon", "MultiPolygon"}
    buildings = geometries(["Buildings"], polygons)
    greens = [
        transform(project, shape(f["geometry"])).intersection(boundary)
        for f in features(data, ["Green"])
        if shape(f["geometry"]).geom_type in polygons
        and (
            f["properties"]["tags"].get("leisure")
            in {"park", "garden", "nature_reserve"}
            or f["properties"]["tags"].get("landuse")
            in {
                "grass",
                "forest",
                "meadow",
                "orchard",
                "recreation_ground",
                "village_green",
            }
            or f["properties"]["tags"].get("natural") in {"wood", "scrub", "grassland"}
        )
    ]
    metrics = []

    def add(mid, value, unit, definition, layers, empty=False):
        metrics.append(
            dict(
                Metric_ID=mid,
                value=value,
                unit=unit,
                definition=definition,
                source_layers=layers,
                timestamp=meta["extracted_at"],
                status="unavailable"
                if empty
                else ("available" if mid.startswith("M-AREA") else "provisional"),
                limitations="OSM feature inventory only; boundary acquisition completeness unresolved. Missing data does not establish physical absence. "
                + "; ".join(meta.get("warnings", [])),
            )
        )

    add("M-AREA", boundary.area, "m²", "Projected study boundary area", [])
    add("M-AREA-HA", boundary.area / 10000, "ha", "Study area / 10000", [])
    for mid, geoms, layer, definition in [
        (
            "M-BUILDING-COVER",
            buildings,
            "Buildings",
            "Union of clipped building polygons / study area",
        ),
        (
            "M-GREEN-COVER",
            greens,
            "Green",
            "Union of eligible clipped green polygons / study area; excludes point trees. "
            + GREEN_TAGS,
        ),
    ]:
        add(
            mid,
            100 * unary_union(geoms).area / boundary.area if geoms else None,
            "%",
            definition,
            [layer],
            not geoms,
        )
    for mid, layers in [
        ("M-ROAD-LENGTH", ROAD_LAYERS),
        ("M-PEDESTRIAN-LENGTH", ["Pedestrian"]),
    ]:
        lines = geometries(layers, {"LineString", "MultiLineString"})
        if mid == "M-PEDESTRIAN-LENGTH":
            lines = [
                transform(project, shape(f["geometry"])).intersection(boundary)
                for f in features(data, layers)
                if f["properties"]["tags"].get("highway")
                in {"footway", "pedestrian", "path", "steps"}
                and shape(f["geometry"]).geom_type in {"LineString", "MultiLineString"}
            ]
        add(
            mid,
            sum(g.length for g in lines) if lines else None,
            "m",
            "Sum of clipped unique source line lengths. Road classes: motorway/trunk/primary/secondary/tertiary/residential/service/living_street/unclassified and mapped links. Pedestrian excludes roads with sidewalk tags alone. Divided carriageways remain separate; not surface area.",
            layers,
            not lines,
        )
    areas = [g.area for g in buildings]
    ids = {f["properties"]["osm_id"] for f in features(data, ["Buildings"])}
    original_areas = []
    for f in data.get("original_features", []):
        p = f.get("properties", {})
        if f"{p.get('type')}/{p.get('id')}" in ids:
            geom = shape(f["geometry"])
            if geom.is_valid and geom.geom_type in polygons:
                original_areas.append(transform(project, geom).area)
    add(
        "M-BUILDING-ORIGINAL-AREAS",
        dict(
            min=min(original_areas),
            median=median(original_areas),
            max=max(original_areas),
        )
        if original_areas
        else None,
        "m²",
        "Unclipped original footprint area distribution for matched source IDs; invalid originals excluded",
        ["Buildings"],
        not original_areas,
    )
    add(
        "M-BUILDING-COUNT",
        len(features(data, ["Buildings"])),
        "OSM features",
        "Unique source building IDs intersecting study area",
        ["Buildings"],
    )
    add(
        "M-BUILDING-AREAS",
        dict(min=min(areas), median=median(areas), max=max(areas)) if areas else None,
        "m²",
        "Clipped footprint area distribution; original footprints retained separately, not substituted",
        ["Buildings"],
        not areas,
    )
    for layer in SERVICE_LAYERS:
        add(
            "M-SERVICE-" + layer.upper().replace(" ", "-"),
            len(features(data, [layer])),
            "OSM features",
            "Unique source IDs, not confirmed facility counts",
            [layer],
        )
    return metrics


def inspect_dataset(data):
    fs = features(data, SERVICE_LAYERS)
    duplicates = []
    for i, a in enumerate(fs):
        name = a["properties"]["tags"].get("name")
        for b in fs[i + 1 :]:
            if (
                name
                and name == b["properties"]["tags"].get("name")
                and a["properties"]["osm_type"] != b["properties"]["osm_type"]
                and shape(a["geometry"]).intersects(shape(b["geometry"]))
            ):
                duplicates.append(
                    [a["properties"]["osm_id"], b["properties"]["osm_id"]]
                )
    return dict(
        layers={k: len(v) for k, v in data["layers"].items()},
        potential_cross_type_duplicates=duplicates,
        coverage=data["metadata"].get("coverage_note", "Coverage unresolved"),
        missing_layers=[k for k, v in data["layers"].items() if not v],
    )
