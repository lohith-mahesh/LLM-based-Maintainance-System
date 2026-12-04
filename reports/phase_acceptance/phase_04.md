# Phase 4 application and final POC — acceptance report

## Executive summary and acceptance assessment

A local FastAPI and React/TypeScript workstation has been implemented and exercised against the generated operational fleet. It provides the central fleet → aircraft → engine → event → evidence → investigation workflow, genuine Hugging Face inference, a bounded read-only tool protocol, citation resolution, locally stored investigations and workflow state. The application starts on loopback without Docker. Live inference is not required for the local dashboard or for a compatible previously cached result.

**Acceptance is partial, not an assertion that every Phase 4 requirement is complete.** In particular, some requested analytical-tool variants and broader charting features are absent; only one distinct case has a compatible genuine cache; automatic citation checks cannot establish semantic entailment; and a genuine model response initially made unsupported numerical and maintenance claims. Those test assessments were invalidated, and the implementation now withholds model-authored numerical and maintenance prose and filters some unsupported references. The remaining qualitative interpretation still requires engineer review. The exact deviations and unverified platform features appear below.

This is an internally coherent, NASA-informed synthetic engineering demonstration, not an independently validated aircraft engine digital twin. All rules, manuals, intervals and maintenance interpretations are fictional and unsuitable for actual aircraft maintenance, airworthiness or operational authorization. A diagnostic alert establishes its observable condition, not its mechanical cause; no active condition does not establish engine health.

## Data and architecture

The existing generated artifacts were present: 50 aircraft, 100 engines, 7,872 paired-aircraft flights, 377,856 historical five-minute telemetry observations, 343 maintenance records, 32,251 historical events and 14,430 incidents. Fleet counts at each aircraft's latest represented observation were 328 active advisories and 39 active alerts across 77 engines, with 23 engines having no active diagnostic conditions. The previously reported unresolved historical episodes remain distinct from current active events. The operational scenario windows are independent counterfactual simulations and are not included in historical diagnostic evidence.

The backend is in `application/`: `main.py` uses `FleetAccess`, `DiagnosticsAccess`, `diagnostics.evidence.assemble`, `DocumentationIndex`, the existing interval assessment and citation resolver; `state.py` stores workflow, investigations, messages and computational evidence in SQLite; `provider.py` implements Hugging Face chat completions; `tools.py` exposes bounded, engine-scoped, read-only tools; and `investigation.py` provides prompt versioning, structured output, citation checks, cache keys, bounded tool iterations and conservative presentation filters. The React frontend and ECharts/Markdown viewer are in `web/`. `scripts/prepare_application.py` verifies or generates missing artifacts without overwriting existing directories; `scripts/start_application.py` serves the built frontend and API at 127.0.0.1:8000. The existing fleet and diagnostic generators now tolerate the absence of Python's `resource` module on Windows, reporting an unavailable peak-memory measurement there.

Data readiness checks inventory, schema versions, all engine telemetry/event/incident files and the documentation index's source hash. Inference configuration is reported separately and never includes the token. Data and inference failures remain distinguishable. The system uses bounded per-engine event reads and telemetry projection; a fleet summary is cached after its initial computation. Ordinary requests do not load the entire telemetry fleet.

## API route inventory

All routes below are under `/api`; `/docs` exposes FastAPI's interactive route documentation. Request models validate investigation, citation, workflow and conversation inputs. Operational response shapes are JSON objects rather than a complete separately versioned response-model catalogue.

| Method | Route | Purpose |
|---|---|---|
| GET | `/health`, `/readiness` | Service and data/index/inference-configuration checks |
| GET | `/fleet` | Actual fleet summaries, aircraft search, status filter and sort |
| GET | `/aircraft/{aircraft_id}` | Aircraft, two engines, current summaries and flight history |
| GET | `/engines/{engine_id}`, `/engines/{engine_id}/flights`, `/sensors` | Engine context, baseline and cutoff-adjusted age/cycles, completed flights and canonical sensors |
| GET | `/engines/{engine_id}/events`, `/engines/{engine_id}/events/{event_id}` | Paginated events, category/tier/subsystem/status/rule/time/workflow filters and exact event/rule/evidence context |
| GET | `/engines/{engine_id}/incidents`, `/engines/{engine_id}/incidents/{incident_id}`, `/rules/{rule_id}` | Correlated incident members and exact rule version |
| GET | `/engines/{engine_id}/telemetry`, `/engines/{engine_id}/flight-trend` | Projected bounded historical signals and completed-flight averages |
| GET | `/engines/{engine_id}/maintenance` | Cutoff-filtered operational maintenance records |
| GET | `/manuals`, `/manuals/{section_id}` | Metadata/lexical search and exact historical manual revision |
| GET | `/engines/{engine_id}/events/{event_id}/evidence` | Bounded Phase 3 evidence package and deterministic interval assessments |
| POST | `/citations/resolve` | Exact source, local computation and interval-assessment citation resolution |
| GET/PUT | `/engines/{engine_id}/workflow/{target_id}` | Acknowledgment, progress, closure or reopening without changing physical diagnostic state |
| POST/GET | `/investigations` | Genuine generation/regeneration and local engine investigation history |
| GET | `/investigations/cache`, `/investigations/{inv_id}` | Exact evidence/model/prompt/tool-compatible cache and stored record |
| POST/GET | `/investigations/{inv_id}/messages` | Scoped hosted follow-up and persisted messages |

## Frontend and workflow

The rendered UI contains a 50-row fleet table, category/tier breakdown, aircraft search/filter/sort, two-engine aircraft view, engine dashboard with baseline and cutoff-adjusted cycles/age, active/historical event, subsystem, rule, workflow and date filters, exact rule and trigger evidence, a paginated incident list and member context, workflow state, maintenance timeline, searchable revision-aware Markdown manuals, evidence drawer, investigation history, ranked model hypotheses and persistent follow-up chat. Category and tier remain separate; historical unresolved episodes are labeled as historical rather than current. Manual Markdown is rendered without executing embedded HTML. Citations open actual source content or a structured source/evidence drawer. Interval assessments are clickable and their numerical inspection values are shown only when the deterministic assessment returns applicable.

The telemetry UI renders actual selected-flight measured and expected values, raw residual, relative residual and standardized residual, with hover and zoom, and a completed-flight mean residual trend. The selected event view shows its neighboring historical normalized observations, event onset/trigger markers and absolute threshold overlays when applicable. Missing observations remain gaps. Channel units come from the canonical catalogue; unresolved native units are labeled as native scale. Reference-support flags are counted, and five-minute sampling is displayed. The frontend can display two selected sensors on separate labeled, linked time axes, with synchronized zoom and optional maintenance markers when recorded maintenance falls inside the selected window. Arbitrary long-range downsampling and a distinct counterfactual-window view are not implemented. The optional counterfactual view is not required for the historical workflow.

## Inference, tools, cache and actual hosted verification

`HF_TOKEN` was available to the running backend without printing its value. The configured model was `Qwen/Qwen3-Next-80B-A3B-Instruct`; the Hugging Face Inference Providers router was requested with `HF_PROVIDER=fastest`. A minimal genuine hosted request returned `READY` with HTTP 200. Automatic routing does not identify the underlying provider in the application metadata, so no specific underlying provider is claimed. Model and provider routing are configurable through `.env`; the adapter restricts the token-bearing endpoint to the official Hugging Face router and handles timeouts, provider status, bounded retries and malformed output. It never returns a fabricated offline model result.

The restricted structured tool-request protocol supports engine context, exact selected event and rule, related events, bounded event-neighbor telemetry, scoped signal statistics including optional threshold fraction, trend, same-unit/canonical signal comparison, demand-bounded fleet comparison, maintenance, manual search and exact sections, interval assessment and evidence resolution. Fleet comparison uses observable demand conditions, includes potentially degraded engines and is not labeled a healthy baseline. Tool arguments do not permit arbitrary engine switching, code, SQL, shell, filesystem or general network access. Each numerical calculation is stored with its input range, parameters, source identifiers, result, cutoff and limitations under a content-derived citation. Mean, median, extrema, sample standard deviation and quantiles are implemented; the tool does not provide a general arbitrary multi-flight trend/before-after framework or all possible cross-sensor consistency checks.

A genuine initial investigation of `ENG-001`, `EVT-E9822B381F835CAD33B6`, cutoff `2022-06-08T00:20:00Z` completed with a real `compute_signal_statistics` request. A subsequent forced regeneration produced a separate genuine record; a genuine follow-up requested `compute_signal_trend` and explained that the observed trend did not prove a mechanical fault. Its citations resolved to the actual rule, manual and computation. The final implementation's matching local cache contains **two completed genuine records for one distinct event/cutoff**: initial `INV-B14E90A77ADB4FF3` and regeneration `INV-242CB5A033084EA5`. The cache includes the evidence fingerprint, requested model/provider, prompt version and hashes of the relevant tool, evidence and investigation implementations. A cache lookup was exercised successfully. The records and their messages are stored in ignored local SQLite and are not committed; they will not automatically appear on another machine. Five to eight distinct cases were not precomputed because review identified material model claim errors; additional paid calls would not establish reliability.

During genuine response review, earlier outputs mislabeled an advisory as an alert, reported a sample below the threshold as above it, and attributed an inlet-inspection measurement to oil temperature. Earlier results were retained as invalidated audit records, not presented as valid caches. The prompt and validators were adjusted: category mismatches and unsupported operational/life/cycle claims are rejected; citations must resolve from supplied evidence; numerical prose is replaced sentence by sentence with an explicit omission notice; model maintenance summaries are withheld in favor of actual records; unsupported task prose and unrelated maintenance citations are filtered. The response schema requires qualitative competing hypotheses and uncertainty. These checks are conservative and incomplete: a real citation can still fail to support a qualitative inference, and task-identifier presence does not prove a recommended interpretation is correct. The frontend displays those limitations and the actual source records. Output may fail validation rather than being silently repaired into a fabricated result. Some numerical findings may therefore be omitted from the AI prose; the exact values are visible in the rule, telemetry and computation evidence.

Hosted generation is synchronous from the requester's perspective, with a visible loading state and SQLite `running`, `completed` and `failed` records. Regeneration does not overwrite an existing completed result. Native provider tool calls and streaming are not implemented; the bounded structured protocol is used. A request interrupted by process termination can leave a `running` row and needs manual review. The browser cannot cancel a running provider call.

## Intervals, temporal integrity and isolation

`INT-79-001`, `INT-77-001` and `INT-76-001` are assessed by the existing deterministic evaluator using completed-flight evidence at the selected cutoff. `ENG-054` / `EVT-D61ACB8EE55A2268AC52` provides an actual not-applicable at 2022-04-23T01:55Z and applicable at 2022-04-25T01:55Z example for INT-77-001. Independent oil and actuator sensor validity is not established by the simulator; those assessments conservatively report insufficient evidence. No remaining-life model, safe-flight duration or operational authorization is provided.

The existing as-of projection hides later recovery and incident associations. Evidence assembly excludes later telemetry, maintenance and manual revisions. The completed-flight trend excludes the flight that has not completed at the chosen cutoff. Tests cover those cases and cache selection at a changed cutoff. Operational API and tool output tests check for evaluation-only keys and reject unapproved tools, signals and cross-engine arguments; the application has no endpoint exposing evaluation files or arbitrary filesystem paths. Synthetic manuals may describe general modeled fault mechanisms, but operational records do not disclose individual hidden assignments. These are local application boundaries and tests, not a formal security audit or an enterprise authorization system.

## Browser, regression and performance verification

Chromium/Playwright was run against the actual loopback server, at 1440×900, 1280×800 and 1366×768 viewports. The rendered fleet showed 50 rows and the correct active totals. Browser interactions navigated aircraft and engine, opened exact event/rule and incident context, changed event and incident workflow state, rendered selected-flight and completed-flight charts, opened maintenance records and a manual section, exercised subsystem, rule and workflow filters and a linked two-sensor chart, incident list and member navigation, opened a specific previously saved compatible investigation, opened a genuine cached assessment and its manual citation drawer, and sent a genuine follow-up that returned a cited answer. No JavaScript page errors were observed in the exercised paths. The optional reproducible non-inference browser smoke script is `python scripts/browser_smoke.py` with Playwright and Chromium installed. It does not replace manual inspection or test every filter, every event or a browser-driven fresh regeneration. A fresh regeneration was verified through the actual orchestration interface.

Actual executed commands:

```sh
.venv/bin/python -m pytest -q
.venv/bin/python scripts/validate_documentation.py
XDG_CACHE_HOME=/tmp/engine-cache MPLCONFIGDIR=/tmp/mpl-engine .venv/bin/python scripts/validate_fleet.py
.venv/bin/python scripts/validate_diagnostics.py
npm_config_cache=/tmp/engine-npm-cache npm --prefix web run build
python scripts/browser_smoke.py
```

The full suite reported **195 passed** with one Starlette/httpx deprecation warning. The Phase 1 fleet, Phase 2 documentation and Phase 3 full diagnostic validators completed successfully; the latter audited all stored events and incidents and took 53.65 seconds on this cloud environment. The frontend TypeScript/Vite production build succeeded; Vite warned that the approximately 1.42 MB uncompressed JavaScript bundle exceeds its default chunk-size warning. The new automated application tests use deterministic mock provider responses only in tests; actual hosted outcomes above are separate and genuine.

Representative warm cloud measurements were approximately 19 ms for the cached fleet view, 255 ms for engine detail, 389 ms for event evidence and 54 ms for a completed-flight trend. The first uncached fleet summary took approximately 5.46 seconds in a separate run. Backend resident memory at the measured point was approximately 180,312 KiB. Hosted model latency varies; one final initial assessment took 7.07 seconds, a regeneration 6.14 seconds and a follow-up 3.74 seconds in this environment. These are not measurements on the target laptop or service-level guarantees.

## Known gaps and deployment

Completed: local start, actual data navigation, core event/telemetry/manual/evidence workflow, cutoff-aware access, basic workflow state, structured hosted inference, restricted tool protocol, genuine cache/regeneration/follow-up and clickable evidence. Partially completed: engineering validation of model claims, API response schemas, tool breadth, broader charting, accessibility testing and automated frontend coverage. Unimplemented: arbitrary long-range server downsampling, more than two synchronized sensor charts, a dedicated incident-scoped AI investigation, general multi-flight/before-after analytical tools, streaming, cancellation and the optional counterfactual-window view. Incident membership and correlation rationale are available both in incident and event views; AI investigations currently start from an individual member event and include its related incident evidence. The renderer and responsiveness were inspected on the listed desktop viewports, not on every device or operating system. Native Windows setup commands are documented but were not executed on a Windows machine.

The phase cannot be presented as a fully validated industrial POC: the genuine model has demonstrated unsupported claims, the automatic filters are deliberately conservative rather than complete semantic verification, and the remaining secondary UI and analytical features and five-to-eight independent cached cases remain outstanding. Provider availability, model routing, cost and latency may change independently of the repository. No real-world diagnostic accuracy is asserted.

For preparation, launch, environment configuration, Windows commands, missing-artifact recovery and optional transfer of locally generated synthetic artifacts and caches, use the root README. The raw source is not committed and its redistribution terms remain unresolved. The concise actual case walkthrough is in `documentation/demo_guide.md`. The main commands on a prepared Unix-like machine are:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
npm --prefix web ci
npm --prefix web run build
cp .env.example .env
# Set HF_TOKEN locally in .env; do not commit it.
.venv/bin/python scripts/prepare_application.py
.venv/bin/python scripts/start_application.py
```
