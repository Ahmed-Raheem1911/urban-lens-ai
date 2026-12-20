"""URBAN LENS AI — a one-screen student urban-analysis MVP."""
from __future__ import annotations

import io
import json
import os
from copy import deepcopy
from pathlib import Path

import streamlit as st
from PIL import Image, ImageOps, UnidentifiedImageError

from urbanlens.core import (MODULES, ReportError, available_modules, build_prompt, fingerprint,
                            load_modules, markdown_report, merge_sections, missing_inputs, process_report,
                            safe_debug_json, validate_report, verify_on_site)
from urbanlens.gemini import DEFAULT_MODEL, GeminiUnavailable, analyze, server_key

st.set_page_config(page_title="URBAN LENS AI", page_icon="🏙️", layout="wide")
st.html("<style>div[class*='st-key-metric-card-'] {background: white;}</style>")
st.title("URBAN LENS")
st.caption("Spatial Intelligence for Architectural Decisions")
workspace = st.sidebar.radio("Workspace", ["Site Workspace", "Analysis Maps", "AI Agent", "Analysis Board", "Image Analysis"], index=0)
from urbanlens.presentation import saved_controls, context, journey
presentation_mode = saved_controls()
journey()
if workspace != "Image Analysis":
    context()
    if workspace == 'Site Workspace' and not presentation_mode:
        from urbanlens.spatial_ui import render
        render()
    else:
        data=st.session_state.get('spatial_data')
        if data:
            from urbanlens.spatial_analysis_ui import render
            render(data,section='Analysis Maps' if workspace=='Site Workspace' else workspace,presentation=presentation_mode)
        else:
            st.info('No dataset yet. Extract urban data in Site Workspace, restore a saved analysis, or load the explicitly labelled Synthetic Demo.')
    st.stop()
st.header("Image Analysis")
st.caption("Evidence-led urban analysis · student review required · conceptual diagrams are not to scale")


def uploaded_image(upload, image_id: str, attribution: str) -> dict:
    raw = upload.getvalue()
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError(f"{image_id}: image is over 8 MB. Resize it before upload.")
    try:
        with Image.open(io.BytesIO(raw)) as opened:
            if opened.format not in {"PNG", "JPEG", "WEBP"}:
                raise ValueError("Use PNG, JPEG, or WebP.")
            image = ImageOps.exif_transpose(opened).convert("RGB")
            image.thumbnail((1600, 1600))
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=82, optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError(f"{image_id}: cannot read image.") from error
    return {"name": upload.name, "attribution": attribution.strip() or "Not supplied",
            "bytes": output.getvalue(), "mime_type": "image/jpeg", "preview": raw}


def render_section(section: dict, reviewed: dict[str, dict], images: dict[str, dict]) -> None:
    module_id = section["module_id"]
    with st.expander(f"{module_id} · {MODULES[module_id]}",
                     expanded=module_id in {"01", "07"} or bool(section.get("_review_issues"))):
        if section.get("_review_issues"):
            st.warning("Incomplete module; valid findings and cards are shown below.")
            for issue in section["_review_issues"]:
                st.caption(issue)
        if section["summary"]:
            st.write(section["summary"])
        st.caption(f"Rating: {section['rating']} — {section['rating_reason']}")
        for finding in section["findings"]:
            st.markdown(f"**{finding['id']} · {finding['evidence_tag']} · {finding['image_id']}**")
            st.write(f"Location cue: {finding['location_cue']}")
            st.write(f"Visible evidence: {finding['evidence']}")
            st.write(f"What it suggests: {finding['interpretation']}")
            st.caption("Supporting images: " + ", ".join(finding["supporting_image_ids"]))
            if len(finding["supporting_image_ids"]) == 1:
                st.caption("Single-image support; verify from another view or on site.")
            st.caption(f"Cross-check: {finding['support_note']}")
            st.caption(f"Unknown / limitations: {finding['limitations']}")
            if finding["reference_ids"]:
                st.caption("Earlier findings: " + ", ".join(finding["reference_ids"]))
        if section["table"]:
            st.table(section["table"], alt=f"Evidence table for {MODULES[module_id]}")
        if section["diagram_note"]:
            st.info("Conceptual diagram / review note (not to scale): " + section["diagram_note"])
        diagram_key = {"01": "Figure-ground", "03": "Movement diagram", "06": "Problems map"}.get(module_id)
        if diagram_key and diagram_key in reviewed:
            st.image(reviewed[diagram_key]["bytes"], caption=f"Reviewed {diagram_key}, conceptual and not to scale: {reviewed[diagram_key]['note']}",
                     alt=f"Reviewed conceptual {diagram_key} for this site")
        if section["manual_review_needed"]:
            st.warning("Manual review needed: " + section["manual_review_needed"])
        if section["flow_prompt"]:
            st.text_area("Copy-ready Flow prompt", section["flow_prompt"], height=150,
                         key=f"flow_{module_id}")


mode = st.radio("Mode", ["Demo", "Live"], horizontal=True,
                help="Demo loads a saved synthetic example and makes zero API calls.")
if mode == "Demo":
    st.info("Demo uses saved synthetic sample input and results. Uploads below are not analyzed in Demo mode. No API request is made.")
    with st.expander("Saved synthetic demo input"):
        preview_case = json.loads((Path(__file__).parent / "sample_case" / "synthetic_case.json").read_text(encoding="utf-8"))
        for item in preview_case["inputs"]:
            st.write(f"{item['image_id']} · {item['name']} · {item['attribution']}")

site_name = st.text_input("Site name", value="", placeholder="e.g. Studio block A")
map_url = st.text_input("Google Maps URL (optional reference only; never fetched)")
col1, col2, col3 = st.columns(3)
with col1:
    sat_upload = st.file_uploader("Satellite image · SAT", type=["png", "jpg", "jpeg", "webp"], key="sat")
    sat_attr = st.text_input("SAT source / attribution")
with col2:
    map_upload = st.file_uploader("Street-map image · MAP", type=["png", "jpg", "jpeg", "webp"], key="map")
    map_attr = st.text_input("MAP source / attribution")
with col3:
    poi_upload = st.file_uploader("Services / POI screenshot · POI (optional)", type=["png", "jpg", "jpeg", "webp"], key="poi")
    poi_attr = st.text_input("POI source / attribution")
street_uploads = st.file_uploader("Street photos · STREET-01 to STREET-05 (up to five)",
                                  type=["png", "jpg", "jpeg", "webp"], accept_multiple_files=True)
street_attrs = [st.text_input(f"STREET-{i:02d} source / attribution", key=f"street_attr_{i}")
                for i in range(1, min(len(street_uploads), 5) + 1)]
if len(street_uploads) > 5:
    st.error("Upload at most five street photos.")

images: dict[str, dict] = {}
upload_error = ""
try:
    for image_id, upload, attribution in (("SAT", sat_upload, sat_attr), ("MAP", map_upload, map_attr),
                                          ("POI", poi_upload, poi_attr)):
        if upload is not None:
            images[image_id] = uploaded_image(upload, image_id, attribution)
    for i, upload in enumerate(street_uploads[:5], 1):
        image_id = f"STREET-{i:02d}"
        images[image_id] = uploaded_image(upload, image_id, street_attrs[i - 1])
except ValueError as error:
    upload_error = str(error)
    st.error(upload_error)

if images:
    with st.expander("Uploaded image manifest and previews"):
        for image_id, image in images.items():
            st.image(image["preview"], caption=f"{image_id} · {image['name']} · {image['attribution']}", width=320,
                     alt=f"Uploaded {image_id} evidence for the current site")
flow_street_ids = [image_id for image_id in images if image_id.startswith("STREET-")]
flow_street_id = st.selectbox("Street image for the Flow prompt", flow_street_ids) if flow_street_ids else ""

missing = missing_inputs(images)
if mode == "Live":
    if missing:
        st.warning("Missing recommended inputs: " + ", ".join(missing) + ". Partial results are possible.")
    if not images:
        st.warning("Upload at least one image to analyze.")
    else:
        st.caption("Evidence available for modules: " + ", ".join(available_modules(images)) +
                   ". Other sections will state insufficient evidence.")

selection = st.selectbox("Analysis", ["Full Report"] + [f"{k} {v}" for k, v in MODULES.items()])
selected = list(MODULES) if selection == "Full Report" else [selection[:2]]
model = os.environ.get("URBANLENS_MODEL", DEFAULT_MODEL)
if mode == "Live":
    st.caption(f"One configured model: {model}. One request per Analyze click; no retries or fallback.")
    owner_confirmed = st.checkbox("Owner confirms this Google project has billing disabled and this model has Free Tier quota")
else:
    owner_confirmed = False

current_fingerprint = fingerprint(site_name + "|" + flow_street_id, map_url, images) if mode == "Live" else "synthetic-demo-v1"
old_report = st.session_state.get("report")
v1_report = old_report and any("location_cue" not in f for s in old_report.get("sections", []) for f in s.get("findings", []))
if st.session_state.get("site_fingerprint") != current_fingerprint or st.session_state.get("report_mode") != mode or v1_report:
    st.session_state.site_fingerprint = current_fingerprint
    st.session_state.report_mode = mode
    st.session_state.report = None
    st.session_state.corrections = []
    st.session_state.raw_model_response = None

if st.button("Analyze", type="primary", disabled=presentation_mode or bool(upload_error) or len(street_uploads) > 5):
    if mode == "Demo":
        case = json.loads((Path(__file__).parent / "sample_case" / "synthetic_case.json").read_text(encoding="utf-8"))
        demo_images = {item["image_id"]: item for item in case["inputs"]}
        try:
            validate_report(case["report"], list(MODULES), set(demo_images))
            prior = None if selection == "Full Report" else st.session_state.report
            if selected[0] in {"06", "07"} and not prior:
                st.error("Run Full Report for this synthetic case before Module 06 or 07 alone.")
            else:
                incoming = {"overview": case["report"]["overview"],
                            "sections": [s for s in case["report"]["sections"] if s["module_id"] in selected]}
                prior_ids = {f["id"] for s in (prior or {}).get("sections", []) for f in s["findings"]}
                needed = {ref for s in incoming["sections"] for item in s["findings"] + s["table"]
                          for ref in item["reference_ids"]}
                if selected[0] in {"06", "07"} and not needed <= prior_ids:
                    st.error("Run Full Report for this synthetic case before Module 06 or 07 alone.")
                else:
                    validate_report(incoming, selected, set(demo_images), prior)
                    st.session_state.report = merge_sections(prior, incoming)
                    st.session_state.demo_images = demo_images
        except ReportError as error:
            st.error(f"Saved demo is invalid: {error}")
    elif not site_name.strip():
        st.error("Enter a site name.")
    elif not images:
        st.error("Upload at least one image. A URL alone is not analyzed.")
    elif not owner_confirmed:
        st.error("Live analysis requires the owner to confirm disabled billing and Free Tier quota first.")
    elif selected[0] in {"06", "07"} and not st.session_state.report:
        st.error("Run Full Report for this site before running Module 06 or 07 alone.")
    elif selected[0] in {"06", "07"} and not any(
            section["module_id"] in {"01", "02", "03", "04", "05"}
            for section in st.session_state.report["sections"]):
        st.error("Run Full Report for this site before running Module 06 or 07 alone.")
    elif selected[0] == "07" and not any(section["module_id"] == "06" for section in st.session_state.report["sections"]):
        st.error("Run Full Report or Module 06 for this site before Module 07 alone.")
    else:
        try:
            load_modules()
            key = server_key(st.secrets)
            prior = None if selection == "Full Report" else st.session_state.report
            prompt = build_prompt(site_name, map_url, images, selected, prior, flow_street_id)
            with st.spinner("Analyzing supplied images once…"):
                incoming = analyze(prompt, images, key, model, selected=selected)
            st.session_state.raw_model_response = deepcopy(incoming)
            processed = process_report(incoming, selected, set(images), prior)
            st.session_state.report = merge_sections(prior, processed)
            if processed["_review_issues"] or any(s["_review_issues"] for s in processed["sections"]):
                st.warning("Partial analysis: unsupported output was withheld. Review the flags in each module.")
            else:
                st.success("Analysis complete. Review each finding before use.")
        except (ReportError, GeminiUnavailable) as error:
            st.error(str(error))

report = st.session_state.report
if report:
    if mode == "Demo":
        st.warning("SAVED SYNTHETIC DEMO RESULT — not a live analysis or a real site.")
        display_images = st.session_state.get("demo_images", {})
    else:
        st.caption("Live analysis of uploaded images · review before design use")
        display_images = images
    st.header("Executive summary")
    st.write(report["overview"] or "Incomplete analysis; review valid findings below.")
    for issue in report.get("_review_issues", []):
        st.warning(issue)
    st.header("Results")
    incomplete = [s for s in report["sections"] if s.get("_review_issues")]
    if incomplete:
        st.warning("Incomplete modules: " + ", ".join(
            f"{s['module_id']}" + (f" (missing {', '.join(s['_missing_cards'])})" if s.get("_missing_cards") else "")
            for s in incomplete) + ". Open the marked cards for review flags.")

    reviewed: dict[str, dict] = {}
    with st.expander("Reviewed diagrams and Before / After assets"):
        st.caption("These assets are uploaded by teammates. The app does not generate or verify them.")
        for label in ("Figure-ground", "Movement diagram", "Problems map"):
            upload = st.file_uploader(f"Reviewed {label}", type=["png", "jpg", "jpeg", "webp"], key=f"review_{label}")
            note = st.text_input(f"{label} reviewer, source and review note", key=f"note_{label}")
            approved = st.checkbox(f"Teammate reviewed {label}", key=f"approved_{label}")
            location_checked = (st.checkbox("Problems map locations are known from the current site's images",
                                            key="problem_locations") if label == "Problems map" else True)
            evidence_ok = (mode == "Demo" or
                           (label == "Figure-ground" and "SAT" in images) or
                           (label == "Movement diagram" and "MAP" in images) or
                           (label == "Problems map" and "MAP" in images))
            if upload and note.strip() and approved and location_checked and evidence_ok:
                reviewed[label] = {"name": upload.name, "note": note.strip(), "bytes": upload.getvalue()}
        street_ids = [key for key in images if key.startswith("STREET-")]
        if mode == "Live" and street_ids:
            before_id = st.selectbox("Before street image", street_ids)
            after = st.file_uploader("Reviewed After image", type=["png", "jpg", "jpeg", "webp"], key="after")
            after_note = st.text_input("After image reviewer, source and what changed")
            after_reviewed = st.checkbox("Teammate reviewed the After image")
            if after and after_note.strip() and after_reviewed:
                reviewed["Before/After design proposal"] = {"name": after.name, "note": f"Before {before_id}; {after_note}",
                                             "bytes": after.getvalue()}
                left, right = st.columns(2)
                left.image(images[before_id]["preview"], caption=f"Before · {before_id}",
                           alt=f"Original street evidence {before_id}")
                right.image(after.getvalue(), caption=f"After · design proposal · reviewed asset · {after_note}",
                            alt=f"Reviewed design proposal for {before_id}")

    by_id = {section["module_id"]: section for section in report["sections"]}
    for module_id in MODULES:
        if module_id in by_id:
            render_section(by_id[module_id], reviewed, display_images)
        else:
            with st.expander(f"{module_id} · {MODULES[module_id]}"):
                st.caption("Not run for this site yet. Select this module or Full Report and click Analyze.")
    st.header("Verify on site")
    review_tasks = verify_on_site(report)
    if review_tasks:
        for task in review_tasks:
            st.markdown(f"- {task}")
    else:
        st.caption("No review tasks recorded in these sections.")
    st.header("Correction log")
    ids = [f["id"] for section in report["sections"] for f in section["findings"]]
    if ids:
        with st.form("correction_form", clear_on_submit=True):
            finding_id = st.selectbox("Finding ID", ids)
            correction = st.text_area("Correction and evidence")
            reviewer = st.text_input("Reviewer")
            if st.form_submit_button("Record correction") and correction.strip() and reviewer.strip():
                st.session_state.corrections.append({"finding_id": finding_id,
                                                     "correction": correction.strip(), "reviewer": reviewer.strip()})
        for item in st.session_state.corrections:
            st.caption(f"{item['finding_id']}: {item['correction']} — {item['reviewer']}")
    export_assets = {label: {"name": asset["name"], "note": asset["note"]} for label, asset in reviewed.items()}
    name = site_name or "Synthetic teaching case"
    markdown = markdown_report(name, mode + (" — saved synthetic sample" if mode == "Demo" else ""),
                               display_images, report, st.session_state.corrections, export_assets)
    st.download_button("Download Markdown report", markdown,
                       file_name="urban_lens_report.md", mime="text/markdown")
    if mode == "Live" and st.session_state.get("raw_model_response") is not None:
        raw_json = safe_debug_json(st.session_state.raw_model_response, server_key(st.secrets))
        st.download_button("Download original model response for private review", raw_json,
                           file_name="urban_lens_original_response.json", mime="application/json")
