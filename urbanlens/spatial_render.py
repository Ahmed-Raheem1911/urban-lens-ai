"""Geometry-driven maps and a landscape A3 sheet; no network access."""

import io

import textwrap

import threading

import matplotlib


matplotlib.use("Agg")

from matplotlib.figure import Figure

from matplotlib.path import Path

from matplotlib.patches import PathPatch, Patch

from shapely.geometry import shape

from .spatial import study_area, transform, COLORS

from .spatial_metrics import calculate_metrics


LOCK = threading.RLock()

VIEWS = {
    "Site overview": list(COLORS),
    "Figure-ground": ["Buildings"],
    "Road hierarchy": ["Primary roads", "Secondary roads", "Local roads", "Pedestrian"],
    "Green and water": ["Green", "Water"],
    "Services": [
        "Education",
        "Healthcare",
        "Commercial",
        "Transportation",
        "Parking",
        "Other services",
    ],
}


def draw_geometry(ax, g, color):

    if g.geom_type == "Polygon":
        rings = [g.exterior, *g.interiors]

        from shapely.geometry.polygon import orient

        g = orient(g, sign=1)

        rings = [g.exterior, *g.interiors]

        vertices = []

        codes = []

        for ring in rings:
            points = list(ring.coords)

            vertices.extend(points)

            codes.extend(
                [Path.MOVETO] + [Path.LINETO] * (len(points) - 2) + [Path.CLOSEPOLY]
            )

        ax.add_patch(
            PathPatch(Path(vertices, codes), facecolor=color, edgecolor=color, lw=0.35)
        )

    elif g.geom_type in {
        "MultiPolygon",
        "MultiLineString",
        "MultiPoint",
        "GeometryCollection",
    }:
        for part in g.geoms:
            draw_geometry(ax, part, color)

    elif g.geom_type in {"LineString", "LinearRing"}:
        x, y = g.xy

        ax.plot(x, y, color=color, lw=1)

    elif g.geom_type == "Point":
        ax.scatter([g.x], [g.y], c=color, s=12)


def draw_map(ax, data, view):

    meta = data["metadata"]

    boundary, project, _, _ = study_area(*meta["coordinates"], meta["radius_m"])

    layers = VIEWS[view]

    handles = []

    for layer in layers:
        fs = data["layers"].get(layer, [])

        if fs:
            handles.append(
                Patch(
                    color="#333333" if view == "Figure-ground" else COLORS[layer],
                    label=layer,
                )
            )

        for f in fs:
            draw_geometry(
                ax,
                transform(project, shape(f["geometry"])),
                "#333333" if view == "Figure-ground" else COLORS[layer],
            )

    x, y = boundary.exterior.xy

    ax.plot(x, y, color="#444444", lw=0.6)

    xmin, ymin, xmax, ymax = boundary.bounds

    pad = meta["radius_m"] * 0.12

    ax.set(
        xlim=(xmin - pad, xmax + pad),
        ylim=(ymin - pad, ymax + pad),
        aspect="equal",
        title=view,
    )

    ax.set_axis_off()

    ax.set_facecolor("white")

    length = meta["radius_m"] / 2

    ax.plot([xmin, xmin + length], [ymin, ymin], color="black", lw=2)

    ax.text(xmin, ymin + pad * 0.25, f"{length:g} m", fontsize=7)

    ax.annotate(
        "N (grid)",
        xy=(0.94, 0.95),
        xytext=(0.94, 0.8),
        xycoords="axes fraction",
        ha="center",
        fontsize=7,
        arrowprops={"arrowstyle": "->"},
    )

    if handles:
        ax.legend(handles=handles, loc="upper left", fontsize=7, framealpha=0.85)

    else:
        ax.text(
            0.5,
            0.5,
            "No mapped features in these layers",
            transform=ax.transAxes,
            ha="center",
            fontsize=8,
        )

    ax.text(
        0,
        -0.04,
        f"Radius {meta['radius_m']} m | OSM contributors, ODbL | {meta['extracted_at'][:10]}",
        transform=ax.transAxes,
        fontsize=6,
    )

    if view == "Figure-ground":
        ax.text(
            0,
            -0.08,
            "Unbuilt includes roads, courtyards and water; access is unknown.",
            transform=ax.transAxes,
            fontsize=6,
        )


def save(fig, fmt):

    out = io.BytesIO()

    fig.savefig(out, format=fmt, dpi=200, facecolor="white", bbox_inches=None)

    return out.getvalue()


def render_analysis_map(data, view):

    if view not in VIEWS:
        raise ValueError("Unknown map view")

    with LOCK:
        fig = Figure(figsize=(8, 8))

        ax = fig.subplots()

        draw_map(ax, data, view)

        fig.subplots_adjust(bottom=0.12)

        return {fmt: save(fig, fmt) for fmt in ["png", "svg"]}


def build_analysis_sheet(data, question="", findings=None):

    with LOCK:
        fig = Figure(figsize=(16.535, 11.693), facecolor="#F6F5F0")

        m = data["metadata"]

        fig.text(0.04, 0.955, "URBAN LENS", fontsize=23, weight="bold", color="#146452")

        fig.text(
            0.04,
            0.925,
            "Spatial Intelligence for Architectural Decisions",
            fontsize=10,
            color="#444444",
        )

        label = "SYNTHETIC DEMO · " if m.get("sample") else ""

        fig.text(
            0.45,
            0.96,
            label + str(m.get("site_name", "Study site"))[:60],
            fontsize=17,
            weight="bold",
        )

        fig.text(
            0.45,
            0.932,
            f"{m['coordinates'][0]:.5f}, {m['coordinates'][1]:.5f} | {m['radius_m']} m radius | {m['extracted_at'][:10]}",
            fontsize=10,
        )

        fig.text(
            0.04,
            0.886,
            textwrap.fill(
                "QUESTION  /  " + (question or "Spatial analysis only")[:220], 150
            ),
            fontsize=11,
        )

        rows = {r["Metric_ID"]: r for r in calculate_metrics(data)}

        for i, (mid, title) in enumerate(
            [
                ("M-AREA", "Study area"),
                ("M-BUILDING-COVER", "Mapped building coverage"),
                ("M-GREEN-COVER", "Mapped green coverage"),
                ("M-ROAD-LENGTH", "Road centreline length"),
            ]
        ):
            ax = fig.add_axes((0.04 + i * 0.235, 0.775, 0.22, 0.075))
            ax.set_facecolor("white")
            ax.set_xticks([])
            ax.set_yticks([])

            for spine in ax.spines.values():
                spine.set_edgecolor("#DDDED5")

            r = rows[mid]
            value = (
                "Unavailable"
                if r["value"] is None
                else f"{r['value']:,.1f} {r['unit']}"
            )

            ax.text(0.05, 0.75, title, fontsize=10)
            ax.text(0.05, 0.35, value, fontsize=16, weight="bold", color="#146452")
            ax.text(0.05, 0.08, r["status"], fontsize=8)

        draw_map(fig.add_axes((0.03, 0.21, 0.49, 0.51)), data, "Figure-ground")

        for bounds, view in [
            ([0.53, 0.47, 0.22, 0.25], "Road hierarchy"),
            ([0.76, 0.47, 0.22, 0.25], "Green and water"),
            ([0.53, 0.15, 0.22, 0.25], "Services"),
        ]:
            draw_map(
                fig.add_axes((bounds[0], bounds[1], bounds[2], bounds[3])), data, view
            )

        fig.text(
            0.78,
            0.425,
            "EVIDENCE & VERIFICATION",
            fontsize=10,
            weight="bold",
            color="#146452",
        )

        entries = (findings or [])[:5]

        y = 0.397

        if not entries:
            fig.text(
                0.78,
                y,
                "Spatial analysis only.\nAI interpretation not run\nor no supported findings retained.",
                fontsize=10,
                va="top",
            )

        for f in entries:
            excerpt = textwrap.fill(f["Finding_ID"] + " · " + f["claim"][:110], 35)

            refs = textwrap.fill(", ".join(f["references"])[:85], 35)

            fig.text(0.78, y, excerpt + "\n" + refs, fontsize=9, va="top")
            y -= 0.068

        fig.text(
            0.04,
            0.065,
            "DATA & LIMITS  /  "
            + ("SYNTHETIC DEMO. " if m.get("sample") else "")
            + "Provisional mapped inventory; acquisition completeness unresolved.",
            fontsize=10,
            weight="bold",
        )

        fig.text(
            0.04,
            0.04,
            "© OpenStreetMap contributors, ODbL (synthetic fixtures excluded). Verify missing attributes, boundary coverage and on-site conditions.\nUnbuilt space includes roads, courtyards and water; public access is unknown. Evidence references establish provenance, not claim truth.",
            fontsize=9,
        )

        return {fmt: save(fig, fmt) for fmt in ["png", "pdf"]}
