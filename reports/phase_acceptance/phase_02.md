# Phase 2 acceptance report

The technical-documentation corpus and its verification utilities are implemented for the synthetic proof of concept. The user conditionally accepted the Phase 1 foundation. The remaining simulation, provenance and validation limitations are listed below. All manuals, thresholds, task concepts and intervals are synthetic and unsuitable for actual aircraft maintenance, airworthiness or operational authorization.

## Implemented corpus

The repository contains 15 documents and 148 retrievable section revisions representing 146 unique section identifiers. The Markdown sections contain 37,867 words by the validation script's token count. The 148 individual Markdown files occupy 302,661 bytes. The documentation directory, including records, manifest, interval definitions, source register and citation guide, occupies about 816 KB.

| Family | Section revisions | Coverage |
| --- | ---: | --- |
| System Description Manual | 14 | All 14 canonical subsystems and 43 components |
| Engine Maintenance Manual | 43 | All 43 canonical maintenance tasks |
| Instrumentation and Sensor Reference | 37 | All 37 operational channel definitions, including four operating inputs |
| Fault Isolation Manual | 31 | 28 modeled-signal pathways and three additional missing, held-sensor and cascade pathways |
| Engine Performance Reference | 4 | Operating conditions, residuals, support and comparison |
| Operating Limits Reference | 4 | Bounds and three conditional synthetic intervals |
| Diagnostic Engineering Reference | 6 | Five topics, including one revised section |
| Service Bulletins | 9 | Eight distinct synthetic bulletins, including one revised bulletin |

The fault-isolation records cover all 50 executable phenomenological fault mechanisms. Automated checks traced all 131 recorded direct fault-to-observation links to the matching symptom section and checked the stated effect direction against the canonical catalogue. The two delayed oil-supply relationships are covered in the cross-system pathway. This establishes consistency with the implemented model, not independent physical validation.

Each section is a tracked Markdown file with stable document and section identifiers, revision, applicability, synthetic notice, engineering links and a content hash. `documentation/sections.jsonl` contains the retrieval records, and `documentation/manifest.json` records the complete revision inventory and hashes. Four structured sources identify the NASA Glenn public turbofan description, the N-CMAPSS publication, the PHM Society repository mirror and this project's canonical simulator. The source materials are used for general context and provenance, not to validate the numerical simulation coefficients.

## Targeted Phase 1 corrections and regression

The Phase 1 report contains the complete correction record. The existing fleet was regenerated with 50 aircraft, 100 engines, 7,872 aircraft flights and 377,856 five-minute engine samples. Maintenance enrichment produces 343 records: 100 routine inspections, 81 intervention entries awaiting verification, and 162 separately timestamped follow-ups. Notes cite flight measurements available by the record time and do not assert simulated visual findings or leak the original modeled intervention outcome into the operational record. Original intervention outcomes are retained in evaluation-only data.

`FleetAccess.engine_context_at` distinguishes baseline age and cycles from represented completed cycles at a selected cutoff. It rejects cutoffs before the initial synthetic baseline. The fixed 115-minute flight duration and two-day inter-flight cadence were retained to avoid changing the accepted Phase 1 temporal model and remain a limitation.

The added window generator produced 100 independently simulated, 20-minute windows with 121 samples each at ten-second intervals. It recomputes measurements through the existing reference and fault models using interpolated operating inputs and the fixed cycle-level simulation state. It uses independent synthetic noise and keeps the oil-path taps at 0, 5 and 10 minutes. Its assumed active dropout pattern is 30 seconds in every 240 seconds. The windows are counterfactual synthetic scenarios and are not evidence that a historical sub-five-minute event occurred. Evaluation-only selection checks found active modeled fault states in 82 windows. Window metadata contains no fault labels.

The original publication's bibliographic metadata and PHM Society's NASA repository mirror were inspected. The mirror's linked dataset archive returned HTTP 403. Native units, original sampling semantics, equivalence of the acquired Hugging Face mirror to NASA's original file, and redistribution terms remain unverified. No unsupported unit conversion was made.

## Conditional intervals and operating-limit interpretation

Three machine-readable intervals are defined in `documentation/maintenance_intervals.json` and their OLR sections:

- `INT-79-001` applies a synthetic two-represented-cycle oil-pump inspection interval only when two completed comparable flights meet the oil-pressure and oil-supply residual conditions and no listed exclusion applies.
- `INT-77-001` applies a synthetic one-represented-cycle temperature-sensor inspection interval only when the documented T30 missing-fraction, sample-count and timestamp requirements are met for two completed flights.
- `INT-76-001` applies a synthetic two-represented-cycle actuator inspection interval only when the documented command-feedback discrepancy and reference-support requirements are met for two completed comparable flights.

`documentation_tools.intervals.assess` returns applicable, not applicable, or insufficient evidence from explicit flight summaries available by cutoff. These intervals are fictional documentation-defined inspection instructions, not RUL predictions, actual safety limits, or permissions to continue flight. The OLR explicitly separates simulator measurement bounds, reference ranges, future diagnostic thresholds and any synthetic engineering limits.

## Revisions, retrieval and citation contracts

Two revision scenarios are represented. `SB-77-001` revision A is effective 2022-01-15 and revision B is effective 2022-09-01. `DER-77-003` revision A is effective 2021-12-31 and revision B is effective 2022-07-01. Retrieval selects a version effective at the requested cutoff and suppresses the future supersession marker before the successor is effective. An explicitly requested superseded revision can be retrieved after its successor exists. Tests also verify that metadata filtering cannot revive an old revision after a newer one becomes effective.

The local SQLite FTS5 index supports lexical search and exact sensor, component, subsystem, task, family, revision, engine-model and historical-cutoff filtering. It is generated under ignored `data/processed/`. The index checks its source hash and refuses stale section records. Exact sections can be retrieved with `DocumentationIndex.get`, and `related` follows section-level references subject to cutoff and applicability. Validation resolved all 146 section identifiers at a 2023 cutoff and checked every section file, hash, manifest entry and cross-reference.

Representative inspected searches included:

| Search | Relevant returned sections |
| --- | --- |
| oil pressure | FIM-77-024, ISR-77-019, FIM-77-028 |
| gas path temperature | EPR-72-001, FIM-77-012 |
| compressor deterioration | FIM-77-009, FIM-77-007 |
| turbine deterioration | FIM-77-006, FIM-77-011 |
| mechanical vibration | FIM-77-019, FIM-77-018 |
| instrumentation drift | FIM-77-007, ISR-77-013 |
| sensor dropout | FIM-77-101, FIM-77-009 |
| concurrent abnormalities | FIM-72-103 |
| recurring maintenance | SB-79-003 |
| ambiguous symptom | FIM-72-103 |

The oil-pressure and vibration pathways list competing modeled explanations and related tasks rather than a single engine diagnosis. Search relevance checks cover these examples rather than a comprehensive retrieval benchmark.

`engineering/schemas/evidence_citation.schema.json` defines exact manual, maintenance and telemetry citation shapes plus future diagnostic-rule, diagnostic-event and computational-result shapes. `documentation_tools.citations.resolve` resolves available manual revisions, timestamped maintenance records and bounded flight telemetry. A telemetry citation may identify an independent synthetic window with its exact window ID. Rule, event and computational-result references return unavailable until those phases implement the underlying evidence. `documentation/evidence_citations.md` contains examples and interval-evidence semantics.

## Engineering review and isolation

An evaluation-only script selected and inspected ten cases: healthy, gas-path, lubrication, mechanical, instrumentation, concurrent, cascade, successful intervention, unsuccessful intervention and recurrence. It retrieved actual flight observations, cutoff-filtered maintenance history and applicable manual sections. For example, the lubrication case had a mean oil-pressure standardized residual of -4.84 and retrieved the oil-pressure isolation pathway; the post-intervention and later recurrence observations used separate maintenance timestamps. The review records limitations and competing explanations rather than claiming a confirmed cause. Full selected case data are in ignored `evaluation/ground_truth/phase_02_engineering_review.json`.

Validation checked section and manifest schemas, unique section-revision pairs, effective dates, applicability, component and task references, sensor units and provenance against the canonical catalogues, file hashes, reference targets, FIM effect directions, interval sources and cutoff behavior. It checked that section content contains no individual fleet engine identifiers and that operational maintenance narratives contain no hidden fault identifiers. Synthetic limitations and source-unit uncertainty remain explicit. Directory separation and API restrictions are workflow controls, not a security boundary.

## Test results

The editable installation succeeded. The following checks ran successfully:

```sh
.venv/bin/python scripts/validate_documentation.py
XDG_CACHE_HOME=/tmp/engine-cache MPLCONFIGDIR=/tmp/mpl-engine .venv/bin/python scripts/validate_fleet.py
.venv/bin/python scripts/review_phase2_examples.py
.venv/bin/python -m pytest -q
```

The full suite reported **72 passed**. These include the original Phase 1 checks, 50 isolated phenomenological fault scenarios, ten-second causal-tap timing, cutoff-aware age and maintenance access, revision chronology, cross-reference and coverage validation, FTS retrieval cases, interval evidence and exact citation resolution. The regenerated operational artifacts matched the pre-regeneration copies, and the 101 high-resolution files and manifest matched in a separate repeat. The runtime manifest is excluded from byte-identical comparison.

## Limitations and Phase 3/4 handoff

- This is an internally consistent phenomenological simulation. Most direct effects are additive coefficients and only the oil-to-bearing path has delayed causal propagation. The 50 models and maintenance tasks are not independently calibrated aircraft-engine procedures.
- The ten-second windows are independent model scenarios with fixed cycle-level state. They do not reconstruct actual high-rate recordings, validate subminute physics, or establish sub-five-minute persistence in the five-minute history.
- Fixed flight duration and inter-flight cadence, native unit uncertainty, global/fixed residual scales and featurewise OOD checks remain. The training and simulated calibration-date assumptions are documented in the Phase 1 report.
- Maintenance narratives contain no confirmed physical findings, replacement serials or visual evidence because those observations are not simulated. Follow-up comparisons do not establish root cause or independently prove effectiveness.
- The three intervals and all manual thresholds are demonstration assumptions. No individual RUL or certified safe operating duration is calculated. Whether roughly 15 future diagnostic issues can occur concurrently remains unverified.
- Phase 3 can consume the canonical sensor, fault and causal definitions, section and interval records, existing five-minute telemetry, window IDs and explicit sampling metadata. No diagnostic rules or events have been fabricated here.
- Phase 4 can consume the SQLite index, revision-aware section records, bounded fleet access, conditional interval evaluator and exact citation schema. Diagnostic and computational-result citation resolution requires later implementations. The future rule, event and investigation schemas remain provisional.
- Source and generated telemetry are Git-ignored. Authored Markdown, section records, source register, manifest, schemas and generation code are repository files. A future environment must preserve the data snapshot separately or regenerate it.

## Reproduction

From a clean output directory at the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python scripts/acquire.py
.venv/bin/python scripts/inspect_hdf5.py data/raw/N-CMAPSS_DS02-006.h5 --output evaluation/ground_truth/ncmapss_inspection.json
.venv/bin/python scripts/normalization_experiment.py
.venv/bin/python scripts/build_catalogues.py
.venv/bin/python scripts/generate_fleet.py
.venv/bin/python scripts/generate_windows.py
.venv/bin/python scripts/build_contracts.py
.venv/bin/python scripts/generate_documentation.py
.venv/bin/python scripts/build_document_index.py
.venv/bin/python scripts/validate_documentation.py
XDG_CACHE_HOME=/tmp/engine-cache MPLCONFIGDIR=/tmp/mpl-engine .venv/bin/python scripts/validate_fleet.py
.venv/bin/python scripts/review_phase2_examples.py
.venv/bin/python -m pytest -q
```

The fleet and window generators refuse to overwrite existing generated outputs. Move those outputs aside before a repeat. Documentation generation verifies existing authored files against the generated content and refuses to overwrite a differing file. The raw-source acquisition depends on the independent mirror remaining accessible.


## Phase 3 integration update

The Phase 3 citation resolver now supports exact diagnostic-rule versions and fingerprints, diagnostic events, incidents and deterministic trigger-comparison results. Phase 2 historical manual and maintenance cutoff behavior remains unchanged. The Phase 3 report records the new diagnostic rules, generated events and evidence limitations.
