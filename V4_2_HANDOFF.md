# Urban Lens AI V4.2 handoff

## Spatial agent failure correction

The previous handler hid API, parsing, schema and local execution failures behind one generic message. Both workflows now use `gemini.parse_response`: the documented REST location is `steps[type=model_output].content[type=text].text`; unrelated user/tool/thought steps are excluded. The documented SDK `output_text` convenience shape remains supported for adapter/test transports when no steps exist. Empty, malformed, noncompleted and non-JSON responses have distinct controlled errors. Image reports still require a JSON object and keep their one-request workflow.

The existing `response_format` object (`type: text`, `mime_type: application/json`, `schema`) matches the current [official structured output example](https://aistudio.google.com/docs/structured-output); no request format incompatibility was confirmed. The [official REST reference](https://aistudio.google.com/api-reference/interactions-api#Resource:Interaction) documents model-output steps. No guessed `outputs`/candidate fallback paths were added. Configured model, endpoint, revision header, secrets, budgets and no-retry behavior are unchanged.

Transport errors now carry safe categories and numeric HTTP status. UI trace and error callouts distinguish HTTP, network, empty output, JSON parsing, response envelope/status, action schema, tool arguments and local execution failures. Error messages never interpolate exception text, server bodies, headers or credentials. Failures stop the loop while retaining valid findings/artifacts and do not trigger the budget-exhausted warning. Existing spatial datasets and deterministic exports remain available.

The original observed live failure cannot be identified from its generic trace. Model/project eligibility, server acceptance of this exact request/schema/revision and real response behavior remain unverified without a live request. No live Gemini calls were made for this correction.

Correction verification: full suite **71 passed**. After adding HTTP/network trace and UI callout/export checks, focused `tests/test_agent_errors.py` suite **26 passed**. Type checks passed for Gemini transport, spatial agent and analysis UI; `git diff --check` passed. Tests cover documented model-output steps, SDK-adapter text, ignored non-output steps, HTTP 400/401/403/404/429/500, network failures, invalid HTTP JSON, empty responses, malformed actions, local failures, partial artifact retention and image parser reuse. Files changed for this correction: `urbanlens/gemini.py`, `urbanlens/spatial_agent.py`, `urbanlens/spatial_analysis_ui.py`, this handoff, plus new `tests/test_agent_errors.py`.

## Run

From the repository: `python -m pip install -r requirements.txt`, then `python -m streamlit run app.py`. Use Spatial Analysis, select a site, explicitly extract data, explore maps/metrics, and optionally run AI. Existing server-side Gemini Secrets and `URBANLENS_MODEL` are reused. No model, paid provider or key has been changed. Image Analysis retains all seven modules and its one-call gate.

## Implementation

- `urbanlens/spatial_metrics.py`: deterministic projected metrics and dataset inspection.
- `urbanlens/spatial_render.py`: geometry-driven white-background overview, figure-ground, roads/pedestrian, green/water and services views; PNG/SVG maps and landscape A3 PDF/PNG sheet. All use identical bounds and grid-north orientation, radius, scale bar, attribution and date. Polygon holes and service polygons remain intact.
- `urbanlens/spatial_agent.py`: bounded structured-action agent using the existing Gemini REST transport, current configured Flash-Lite model and JSON schema. This is a client-side tool loop, not native server-executed function calling. Model-selected actions execute locally and compact results are supplied to the next model turn. No shell, arbitrary code, paths or URLs are accepted.
- `urbanlens/spatial_analysis_ui.py`: cached metrics/maps/sheets, questions, explicit AI gate, trace, partial findings, feature-located review map and downloads.
- Updated `spatial.py` acquisition margin/query metadata, `spatial_ui.py` integration, requirements (Matplotlib only addition), README and `tests/test_spatial_v42.py`.

## Metrics

Every metric carries its ID, value/unit, definition, source layers, extraction timestamp, status and limitations. Study area uses the existing local UTM boundary. Building coverage is the union of clipped polygons / study area, expressed as percent. Green coverage similarly unions eligible polygons; eligibility: leisure park/garden/nature_reserve, landuse grass/forest/meadow/orchard/recreation_ground/village_green, natural wood/scrub/grassland. Tree points/rows contribute no polygon coverage. Empty polygon layers produce unavailable coverage, not a claim of zero physical coverage.

Road length sums clipped unique source lines in primary/secondary/local layers: motorway/trunk/primary/secondary/tertiary and their mapped links, residential/service/living_street/unclassified. Separate carriageways remain separate. Pedestrian length includes footway/pedestrian/path/steps line geometry, excluding roads tagged only with sidewalks. Neither measures surface area. Building source count and clipped footprint min/median/max are separate from original footprint area statistics. Service categories count OSM IDs, not verified facilities. Same-name intersecting cross-type services are flagged for review and retained.

An acquisition margin of 2 km reduces missed crossing features; query/bounds and repair warnings are retained. It cannot prove acquisition completeness or capture every enclosing feature. Inventory metrics remain provisional. Unsupported extraction near poles or antimeridian is rejected. Old cached V4.1 datasets remain usable with unresolved coverage flags; refresh explicitly to use the new acquisition query.

## Agent

Owner confirmation of disabled billing and current free quota is required. Only Run AI Analysis calls Gemini. Maximum calls is selectable 1–3, hard capped at 3; maximum tool executions is 6 (one action per model turn means this implementation currently executes at most 3). No retries or model fallback. Tool choices: inspect_dataset, calculate_metrics, render_analysis_map, request_additional_evidence, build_analysis_sheet. Results are cached within a run; UI deterministic artifacts are cached across reruns. Every run receives previous tool results, enabling adaptation to missing layers. A short budget may end with partial results before a finish turn.

Findings require unique IDs, classification, references, confidence explanation, limitations and verification. Only evidence IDs issued by executed tools are accepted; unavailable metrics cannot support findings. Invalid findings are withheld individually. This validates provenance references, not the truth of every natural-language claim: human review is still essential. Trace contains actions/status/compact summaries only. Only actual feature references create review markers; unlocated findings remain in the list. Optional image finding reuse is not enabled; no unlocated photographs are placed automatically.

The implementation retains structured output through the existing integration after inspecting [Interactions API structured-format documentation](https://docs.cloud.google.com/gemini/platform/models/capabilities/interactions/developer-guide). Live compatibility and project-specific quota were not tested; no free-availability promise is made.

## Verification

Initial full regression run: 46 passed. After adding original-area definitions, explicit green eligibility and additional geometry/UI tests, focused V4.2 suite: 9 passed. Existing 39 regression tests passed in the full run. Type checks passed for four new modules before the final small UI additions. Fixtures cover overlapping footprints, duplicate IDs, known 200 m road length, holes, clipping, empty green layers, provisional status, PNG/SVG/PDF signatures, invalid tool names/arguments, evidence rejection, missing-layer feedback, request limits and reruns without model calls.

Browser smoke used a temporary synthetic fixture harness: metric table, map image, AI controls and download controls rendered. Map switching was checked through Streamlit AppTest. Browser download completion, mocked agent button execution, site selection and extracted interactive layers were not rechecked in this V4.2 browser pass. No live Gemini or public OSM requests were made for V4.2. No Cloud deployment performed.

## Limitations and Git state

Public data remains incomplete. Large acquisition margins can hit Overpass size/time limits in dense cities; smaller study areas or manual retry may be necessary. Potential service duplicates detect intersecting same-name cross-type features only. Maps show source categories, with generic building types retained in source popups rather than inferred. Grid north is labelled; true-north convergence is not corrected. Long findings/questions are shortened on the sheet to keep the page bounded; full findings remain in session. Caches are process-local. Very large datasets still need performance review on Community Cloud.

Branch: `feature/v4-spatial-engine`. V4.1 modifications were preserved. All V4.2 changes remain uncommitted. Pre-existing untracked `.agents/` and `.claude/` directories were left untouched. No commit, push, merge or deployment.
