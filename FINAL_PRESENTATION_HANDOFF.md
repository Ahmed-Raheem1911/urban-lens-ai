# URBAN LENS · presentation handoff

## Launch

From `C:\Users\ahmed\Documents\GitHub\urban-lens-ai`:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

No new dependency or external provider was added in this pass. `.streamlit/config.toml` sets a supported light theme with stone, white, charcoal and emerald colours. Existing Gemini model/secrets and image request safeguards are preserved. No live Gemini requests, public extractions, commit, push, merge or deployment were performed.

## What changed

- Five functional destinations: Site Workspace, Analysis Maps, AI Agent, Analysis Board and Image Analysis. Dataset and result state survive navigation. A persistent site card shows coordinates, radius, actual extraction date/source and provisional/previous/saved/sample status.
- Site selection retains map clicking, coordinates and explicit extraction. Missing geocoder configuration is explained beside search. Failed extraction retains the prior site; a return action restores its name/coordinates/radius. Metric cards show unavailable states and definitions. Detailed methods and coverage diagnostics stay expandable.
- The map gallery labels the five actual geometry views, explains each, and downloads PNG/SVG. Map extent/orientation remain consistent; empty-layer states do not assert physical absence.
- Landscape A3 board: Urban Lens identity, site/question, four metric cards, prominent figure-ground, three supporting maps, evidence excerpts and verification limits. Preview and PDF/PNG downloads work without AI. PNG is 200 dpi (approximately 3307 × 2338 pixels); PDF retains vector geometry/text. Synthetic data is labelled prominently on the board.
- Agent uses a structured batch protocol (`tools`, `findings`, `evidence_needed`). Each tool entry has an allowlisted tool/view and short purpose. Entire batches are validated before execution. Stable order: inspection → calculations → maps → evidence request → board. Duplicate tool/view requests return cached results and are labelled cached.
- At most two planning calls, then a reserved synthesis call with `tools.maxItems=0` and explicit synthesis instructions. Maximum three model requests and six total tool actions, including cache hits. A two-call budget permits one planning turn and synthesis; one-call permits synthesis only and therefore normally requests missing evidence. No retries or fallback. Budget exhaustion never permits additional tools in synthesis. Existing image analysis keeps one request per Analyze click.
- Sanitized error categories remain visible. Initial failure stops immediately. Later failures retain valid partial results and artifacts; prior successful findings may be retained for the same dataset with an explicit note that their original question applies. Reference existence establishes provenance, not claim truth.
- Activity shows actual tool names, purposes, completion/cache/failure and compact deterministic summaries. Findings show evidence, confidence, limits and verification. Feature-located review uses real source geometry. Written/unlocated evidence stays in the review list.
- Sidebar Project journey explains V1, V2, V4.1 and V4.2 and identifies deterministic stages versus Gemini selection/interpretation. OSM extraction remains user-triggered.

## Saved session format and presentation mode

**Save analysis session** downloads UTF-8 JSON with `format: urban-lens-session/1`, `dataset` and `analysis`. Maximum import/export size is 20 MB. Imports validate format, required layers, feature counts (30,000 layer memberships), WGS84 bounds, geometry validity, supported study coordinates/radius, timestamp, metadata types, tool trace and finding references. JSON is data only; no pickle, arbitrary code, paths or URL fetching.

Bundle export uses an allowlist of site metadata, geographic geometry, source IDs and relevant OSM tags. Raw HTTP payloads, headers, prompts, authentication fields and unknown metadata are omitted. Recognizable credential strings and the current server key are redacted. Original valid geometries are retained separately when available. Raw Overpass source remains available through the existing spatial ZIP export rather than the presentation bundle. Geometry requiring manual repair can prevent bundle export; the UI reports this instead of silently accepting it.

Metrics/maps/board are regenerated deterministically from restored geometry through existing caches, without an extraction or model request. This keeps bundles small; rendered binary images and raw prompts are not stored. Rendering may take a moment on first restore, and a future renderer change may alter appearance. Preserve downloaded PDF/PNG alongside the JSON for the final presentation record.

Enable **Presentation Mode** to review the saved dataset. Spatial extraction controls and live AI runs are disabled; Image Analysis Analyze is also disabled. No new OSM extraction or Gemini requests occur on navigation, map switching or downloads. Opening geographic review maps may still fetch ordinary browser basemap tiles. Restored real analyses are labelled saved; samples retain a persistent SYNTHETIC DEMO label, including exports. Sample data is never substituted after a service failure. No genuine saved real-world dataset was available in this repository; the bundled example is explicitly fictional.

## Five-minute demonstration

1. **0:00–0:40:** Open Project journey. Explain Site → Spatial Data → Calculations → Maps → AI Tools → Board and which stages are deterministic.
2. **0:40–1:20:** Show Site Workspace selection/radius. For reliable presentation use an already saved real extraction; explain that Extract Urban Data is an explicit action. If none exists, load Synthetic Demo and clearly identify it as fictional.
3. **1:20–2:20:** Open Analysis Maps. Explain study area, polygon-union coverage and centreline length. Switch Figure–Ground, Streets, Green & Water and Services. Show unavailable values honestly.
4. **2:20–3:30:** Open AI Agent. Review a previously saved successful trace and evidence-linked finding. Explain batch selection, returned evidence and reserved synthesis. Do not rely on a live call during the talk. This repository does not ship a fake live agent run; development browser testing used a separate temporary mock-only harness.
5. **3:30–4:30:** Open Analysis Board; explain prominent figure-ground, supporting maps, limitations and evidence references. Download PDF/PNG or open previously downloaded copies.
6. **4:30–5:00:** Show Save analysis session, restore the JSON, and Presentation Mode. Explain that restored findings and trace retain their original provenance.

## Before the presentation

Run one approved extraction manually at the chosen site. Inspect coverage and maps. If the owner confirms disabled billing/current free quota, optionally run one live AI analysis outside this development task, review the findings, then save the session JSON **after the run**. Also download the PDF, PNG and important map SVGs. Restore the saved JSON and confirm findings/trace before the event. Keep Presentation Mode enabled during the talk. Do not describe a live model integration as verified merely because mocked tests passed.

## Verification performed

- Full regression suite: **88 passed** after batch/navigation/bundle changes.
- Following final summary/layout and UI refresh changes: focused presentation, agent-error and V4.2 tests **49 passed**.
- Following stricter imported metadata/tag validation: presentation tests **14 passed**.
- Following final card styling: presentation and image UI tests **19 passed**.
- Type checks passed for spatial agent, renderer, analysis UI, presentation helpers and bundle module.
- Local browser smoke: Site Workspace rendered; explicitly loaded synthetic dataset; map gallery switching and metric cards; mock-only agent planning/batch execution/cached actions/final evidence finding; A3 board preview; completed PDF and session JSON downloads; uploaded that downloaded JSON and restored findings/trace; Presentation Mode disabled Run AI Analysis.
- No live Gemini or new Overpass extraction test, Cloud test or deployment was performed in this pass. The browser's AI call was replaced only in a temporary local harness outside the repository; production code retains real gated Gemini integration.

## Files and Git status

Branch remains `feature/v4-spatial-engine`. All existing uncommitted V4.1/V4.2 work was preserved. New presentation files: `.streamlit/config.toml`, `urbanlens/presentation.py`, `urbanlens/session_bundle.py`, `tests/test_presentation.py`, this handoff. Modified for this pass: `app.py`, `urbanlens/spatial_ui.py`, `urbanlens/spatial_analysis_ui.py`, `urbanlens/spatial_agent.py`, `urbanlens/spatial_render.py`, README and agent tests adjusted for reserved synthesis semantics. Pre-existing `.agents/` and `.claude/` content was left untouched. Everything remains uncommitted.

## Remaining limitations

OSM inventory completeness remains provisional; the acquisition margin cannot prove boundary completeness. Distinct OSM IDs can represent the same facility. No physical safety/walkability conclusions follow from missing tags. References do not verify semantic claim truth. Original invalid geometry requires review before portable saving. Live configured-model/schema compatibility and project eligibility remain unverified. Dense locations may exceed endpoint/Cloud memory limits. The board uses concise excerpts; full findings stay in the app/bundle. Actual print/PDF viewer typography at the university's printer should be reviewed by a teammate before printing.
